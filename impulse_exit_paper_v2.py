"""Directional adaptive Impulse Exit v2, PAPER only; no broker or DB access.

Defaults are research hypotheses. Prior disjoint noise windows exclude the
current impulse. Separate LONG/SHORT controls, persistent pause direction,
multi-window attack, severe-shock bypass and observed recovery.
"""
from dataclasses import dataclass
from datetime import datetime,timedelta
from math import isfinite,sqrt
from statistics import median
from bisect import bisect_right
from autotrader_v3_protective_live_v1 import ProtectiveEvidenceV3,utc

@dataclass(frozen=True)
class SideConfig:
    floor_bps:float=9.
    multiplier:float=3.
    ceiling_bps:float=30.
    attack_s:float=2.
    release_s:float=25.
    emergency_ratio:float=1.8
    min_efficiency:float=.55
    def __post_init__(self):
        if not all(isfinite(v) for v in vars(self).values()):
            raise ValueError("finite settings required")
        if not (0<self.floor_bps<=self.ceiling_bps and self.multiplier>=1
                and 0<=self.attack_s<=20 and 1<=self.release_s<=120
                and self.emergency_ratio>=1 and 0<=self.min_efficiency<=1):
            raise ValueError("invalid side settings")

@dataclass(frozen=True)
class ImpulseConfigV2:
    long:SideConfig=SideConfig()
    short:SideConfig=SideConfig()
    history_s:int=240
    max_gap_s:float=4.
    max_stale_s:float=5.
    min_baseline:int=6
    release_ratio:float=.5
    def __post_init__(self):
        if not (isinstance(self.long,SideConfig) and isinstance(self.short,SideConfig)
                and 160<=self.history_s<=600 and 1<=self.max_gap_s<=5
                and 1<=self.max_stale_s<=5 and 4<=self.min_baseline<=10
                and 0<self.release_ratio<1):
            raise ValueError("invalid v2 settings")

@dataclass(frozen=True)
class ImpulseStateV2:
    side:int=0
    paused:bool=False
    attack_since:datetime|None=None
    quiet_since:datetime|None=None
    last_quote:datetime|None=None

@dataclass(frozen=True)
class WindowEvidence:
    seconds:int
    move_bps:float
    threshold_bps:float
    adverse_ratio:float
    efficiency:float
    baseline_count:int

@dataclass(frozen=True)
class ImpulseResultV2:
    evidence:ProtectiveEvidenceV3
    state:ImpulseStateV2
    windows:tuple[WindowEvidence,...]=()
    discarded:int=0

WINDOWS=(5,10,20)
KEY="impulse-exit-v2"

def impulse_exit_v2(*,rows,now,actual_amount,state=ImpulseStateV2(),config=ImpulseConfigV2()):
    clock=utc(now)
    if not isfinite(float(actual_amount)):
        raise ValueError("invalid inventory")
    if state.side not in (-1,0,1) or (state.paused and not state.side):
        raise ValueError("invalid pause state")
    actual_side=1 if actual_amount>1e-9 else -1 if actual_amount< -1e-9 else 0
    side=state.side if state.paused else actual_side
    cfg=config.long if side>=0 else config.short
    discarded=0
    def missing(reason):
        return ImpulseResultV2(ProtectiveEvidenceV3(KEY,
            "IMPULSE_PAUSE" if state.paused else "DATA_MISSING",reason,observed_at=clock),
            ImpulseStateV2(side,state.paused,last_quote=state.last_quote),discarded=discarded)
    # Invalid observations split history; no return is calculated across a gap.
    samples=[];segment=0;prev=None
    for r in rows:
        try:
            at,seen=utc(r["quote_at"]),utc(r["received_at"])
            bid,ask=float(r["bid"]),float(r["ask"])
            if prev is not None and at<=prev:
                return missing("unordered or duplicate source time")
            gap=prev is not None and (at-prev).total_seconds()>config.max_gap_s
            prev=at
            valid=(clock-timedelta(seconds=config.history_s)<=at<=clock
                   and seen<=clock and -2<=(seen-at).total_seconds()<=5
                   and isfinite(bid) and isfinite(ask) and 0<bid<=ask)
        except (KeyError,TypeError,ValueError,OverflowError):
            discarded+=1;segment+=1;continue
        if not valid:
            discarded+=1;segment+=1;continue
        if gap:segment+=1
        samples.append((at,(bid+ask)/2,segment))
    if not samples or (clock-samples[-1][0]).total_seconds()>config.max_stale_s:
        return missing("missing or stale BBO")
    if samples[-1][2]!=segment:return missing("latest BBO invalid")
    last,mid,seg=samples[-1]
    if state.last_quote is not None and last<state.last_quote:
        return missing("source clock regressed")
    ts=[x[0] for x in samples]
    def anchor(t,sec,segment_id):
        i=bisect_right(ts,t-timedelta(seconds=sec))-1
        if i<0:return None
        a=samples[i];age=(t-a[0]).total_seconds()
        if a[2]!=segment_id or not sec<=age<=sec+config.max_gap_s:return None
        return i
    def ret(i,j):return 10000*(samples[j][1]/samples[i][1]-1)
    windows=[]
    for seconds in WINDOWS:
        a=anchor(last,seconds,seg)
        if a is None:continue
        ref=[];j=bisect_right(ts,last-timedelta(seconds=max(WINDOWS)))-1
        while j>=0:
            i=anchor(samples[j][0],seconds,samples[j][2])
            if i is None:j-=1;continue
            ref.append(ret(i,j));j=i
        if len(ref)<config.min_baseline:continue
        directional=[-side*x for x in ref if side*x<0]
        scale=median(directional) if len(directional)>=4 else median(abs(x) for x in ref)
        factor=sqrt(seconds/10.)
        threshold=min(cfg.ceiling_bps*factor,max(cfg.floor_bps*factor,cfg.multiplier*scale))
        move=ret(a,len(samples)-1)
        path=sum(abs(samples[k][1]-samples[k-1][1]) for k in range(a+1,len(samples)))
        efficiency=abs(mid-samples[a][1])/path if path else 0.
        windows.append(WindowEvidence(seconds,move,threshold,max(0.,-side*move)/threshold,
                                      efficiency,len(ref)))
    if len(windows)!=len(WINDOWS):
        return missing("insufficient observed impulse or prior noise coverage")
    strongest=max(windows,key=lambda w:w.adverse_ratio)
    continuous=(state.last_quote is not None and
                0<=(last-state.last_quote).total_seconds()<=config.max_gap_s)
    prior_attack=state.attack_since if continuous and state.side==side else None
    prior_quiet=state.quiet_since if continuous else None
    shock=side!=0 and strongest.adverse_ratio>=cfg.emergency_ratio
    votes=sum(w.adverse_ratio>=1 and w.efficiency>=cfg.min_efficiency for w in windows)
    attack=(prior_attack or last) if side and votes>=2 else None
    confirmed=attack is not None and (last-attack).total_seconds()>=cfg.attack_s
    quiet=None;paused=state.paused;reason="normal directional activity"
    if shock or confirmed:
        paused=True;reason="severe adverse impulse" if shock else "confirmed multi-window adverse impulse"
    elif paused:
        calm=all(abs(w.move_bps)<config.release_ratio*w.threshold_bps for w in windows)
        recovery=all(side*w.move_bps>=0 for w in windows) and any(
            side*w.move_bps>=config.release_ratio*w.threshold_bps and
            w.efficiency>=cfg.min_efficiency for w in windows)
        quiet=(prior_quiet or last) if calm or recovery else None
        if quiet is not None and (last-quiet).total_seconds()>=cfg.release_s:
            paused=False;quiet=None;attack=None;reason="observed calm or directional recovery"
        else:reason="awaiting observed recovery"
    elif attack is not None:reason="adverse impulse attack pending"
    next_state=ImpulseStateV2(side if paused or attack is not None else actual_side,
                             paused,attack if not paused else None,quiet,last)
    evidence=ProtectiveEvidenceV3(KEY,"IMPULSE_PAUSE" if paused else "CLEAR",
        reason,strongest.move_bps,strongest.threshold_bps,observed_at=clock)
    return ImpulseResultV2(evidence,next_state,tuple(windows),discarded)
