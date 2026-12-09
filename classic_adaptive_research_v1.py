"""Classic 2.1 directional adaptive research, historical PAPER only.

Independent inventory per profile; a separate adaptive lane selects only
from completed, cost-adjusted virtual evidence and only while flat.
No broker, account, config or database writes.
"""
from dataclasses import dataclass, replace
from datetime import timedelta
from math import isfinite, tanh
from collections import Counter, deque

from autotrader_v3_macd_stoch_v1 import stochastic_kd_v3
from autotrader_v3_macd_stoch_v2 import _atr_price_points
from autotrader_mtf_entry_shadow_v2 import macd_observations_v2
from trading_desk_indicators import calculate_indicators
from strategy_lab_v2_replay import (
    _segments, _complete_candles, utc, replay_v3_strategy_v2,
    MAX_FILTER_EFFECT_BARS, PERIODS,
)
from phase_resonance_gate_v01 import reference_marks, gate_trace, expansion_allowed, GateConfig


@dataclass(frozen=True)
class ClassicProfile:
    timeframe: str = "5m"
    macd_weight: float = .70
    entry: float = .22
    exit: float = .10
    build: float = .02
    confirmations: int = 2
    atr_period: int = 14
    atr_multiplier: float = 2.
    stoch_period: int = 14
    stoch_d: int = 3
    stoch_scale: float = 20.
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9

    def __post_init__(self):
        if self.timeframe not in ("1m","2m","3m","5m","10m","15m"):
            raise ValueError("invalid Classic signal period")
        for value,lo,hi in ((self.macd_weight,0.,1.),(self.entry,.01,.99),
                            (self.exit,0.,.98),(self.build,0.,.5),
                            (self.atr_multiplier,.1,10.),(self.stoch_scale,1.,100.)):
            if not isfinite(value) or not lo<=value<=hi:
                raise ValueError("invalid Classic parameter")
        if self.exit>=self.entry:
            raise ValueError("exit must be below entry")
        for value,lo,hi in ((self.confirmations,1,3),(self.atr_period,5,40),
                            (self.stoch_period,5,40),(self.stoch_d,2,8),
                            (self.macd_fast,3,30),(self.macd_slow,8,60),
                            (self.macd_signal,2,25)):
            if type(value) is not int or not lo<=value<=hi:
                raise ValueError("invalid Classic indicator period")
        if self.macd_fast>=self.macd_slow:
            raise ValueError("MACD fast must be below slow")


@dataclass(frozen=True)
class MarketGate:
    min_efficiency: float = 0.
    max_edge: float = 1.
    min_move_bps: float = 0.

    def __post_init__(self):
        if not (isfinite(self.min_efficiency) and 0<=self.min_efficiency<=1
                and isfinite(self.max_edge) and 0<=self.max_edge<=1
                and isfinite(self.min_move_bps) and 0<=self.min_move_bps<=100):
            raise ValueError("invalid market filter")

    @property
    def active(self):
        return self.min_efficiency>0 or self.max_edge<1 or self.min_move_bps>0


@dataclass(frozen=True)
class AdaptiveConfig:
    window: int = 240
    interval: int = 15
    minimum_episodes: int = 3
    improvement: float = 10.

    def __post_init__(self):
        if not (type(self.window) is int and 30<=self.window<=720
                and type(self.interval) is int and 5<=self.interval<=60
                and type(self.minimum_episodes) is int and 1<=self.minimum_episodes<=20
                and isfinite(self.improvement) and 0<=self.improvement<=1000):
            raise ValueError("invalid adaptive setting")


def _scores(bars, profile):
    out={}
    tf=PERIODS[profile.timeframe]
    for segment in _segments(bars,max_bars=MAX_FILTER_EFFECT_BARS):
        chart=_complete_candles(segment,tf,str(segment[0].market_name))
        if len(chart)<profile.macd_slow+profile.macd_signal-1:
            continue
        if (profile.macd_fast,profile.macd_slow,profile.macd_signal)==(12,26,9):
            hist={utc(o.closed_at):float(o.spread) for o in macd_observations_v2(
                chart,timeframe_minutes=tf)}
        else:
            result=calculate_indicators(chart,macd_fast=profile.macd_fast,
                macd_slow=profile.macd_slow,macd_signal=profile.macd_signal)
            macd={utc(p.bar_time):float(p.value) for p in result.macd}
            signal={utc(p.bar_time):float(p.value) for p in result.macd_signal}
            hist={t+timedelta(minutes=tf):macd[t]-signal[t] for t in macd.keys() & signal.keys()}
        previous=deque(maxlen=3)
        for i,b in enumerate(chart):
            at=utc(b.bar_time)+timedelta(minutes=tf)
            if at not in hist:
                previous.clear()
                continue
            visible=chart[max(0,i-129):i+1]
            atr=_atr_price_points(visible,profile.atr_period)
            kd=stochastic_kd_v3(visible,period=profile.stoch_period,d_period=profile.stoch_d)
            score=None
            if atr is not None and kd is not None and isfinite(hist[at]):
                a=tanh(profile.atr_multiplier*hist[at]/atr)
                b=tanh((kd[2]-kd[3])/profile.stoch_scale)
                score=profile.macd_weight*a+(0.30 if profile.macd_weight==.70 else 1-profile.macd_weight)*b
                if not isfinite(score):
                    score=None
            out[at]=(score,tuple(previous))
            previous.append(score)
    return out


def decide_profile(profile, evidence, position, side, costs):
    """Classic thresholds/flat-first; direction restriction only on expansion."""
    if evidence is None:
        return None
    score,previous=evidence
    if score is None:
        return 0.,"FLAT_WARMUP","missing indicator evidence"
    if position*score<0:
        return 0.,"OPPOSITE_FLAT","opposite composite"
    if abs(score)<=profile.exit:
        return 0.,"WEAK_FLAT","exit threshold"
    if abs(score)<profile.entry:
        return position,"HOLD_WEAK","entry threshold"
    sign=1 if score>0 else -1
    needed=profile.confirmations-1
    prior=previous[-needed:] if needed else ()
    if len(prior)<needed or any(p is None or p*sign<profile.entry for p in prior):
        return position,"WAIT_CONFIRMATION","closed-bar confirmation"
    if side and sign!=side:
        return position,"DIRECTION_VETO","opposite direction prohibited"
    if position and (not previous or previous[-1] is None
                     or abs(score)-abs(previous[-1])<=profile.build):
        return position,"HOLD_BUILD_DECELERATING","build acceleration"
    target=sign*min(costs.max_lots,abs(position)+costs.lot_step)
    target=round(target/costs.lot_step)*costs.lot_step
    action="HOLD_MAX" if abs(target-position)<1e-9 else "BUILD" if position else "OPEN"
    return target,action,f"score={score:+.3f}; {profile.timeframe}; {action}"


def market_evidence(bars):
    evidence={}
    for segment in _segments(bars,max_bars=MAX_FILTER_EFFECT_BARS):
        tail=deque(maxlen=31)
        for b in segment:
            tail.append(float(b.close))
            if len(tail)<31:
                continue
            p=list(tail)
            travel=sum(abs(y-x) for x,y in zip(p,p[1:]))
            span=max(p)-min(p)
            evidence[utc(b.bar_time)+timedelta(minutes=1)]=(
                abs(p[-1]-p[0])/travel if travel else 0.,
                (p[-1]-min(p))/span if span else .5,
                travel/30/p[-1]*10000.)
    return evidence


def market_allows(settings, evidence, side):
    if not settings.active:
        return True
    if evidence is None:
        return False
    efficiency,location,move=evidence
    edge=location if side>0 else 1-location
    return (efficiency>=settings.min_efficiency and edge<=settings.max_edge
            and move>=settings.min_move_bps)


def _replay(bars,costs,callback):
    return replay_v3_strategy_v2(strategy_key="macd-stoch-v2-1",bars=bars,
        timeframe="1m",costs=costs,max_bars=MAX_FILTER_EFFECT_BARS,
        classic_research_decider=callback)


def fixed_replay(bars,costs,profile,side,*,scores=None,market=None,market_marks=None,phase=None):
    scores=_scores(bars,profile) if scores is None else scores
    def decide(at,position):
        proposal=decide_profile(profile,scores.get(at),position,side,costs)
        if proposal is None:
            return None
        target,action,reason=proposal
        if abs(target)>abs(position)+1e-9:
            if market is not None and not market_allows(market,market_marks.get(at),side):
                return position,"MARKET_VETO","30m market evidence"
            if phase is not None and not expansion_allowed(phase,at,position,target,
                    require_reference_flat=False):
                return position,"PHASE_GATE_VETO","virtual reference phase"
        return proposal
    return _replay(bars,costs,decide)


def rolling_evidence(result,costs,settings):
    """Timestamp-indexed past/current liquidation NAV, contiguous window only."""
    marks=deque()
    episodes=deque()
    out={}
    for m in reference_marks(result,costs):
        if m.reset:
            marks.clear()
            episodes.clear()
        marks.append(m)
        if m.completed_net is not None:
            episodes.append((m.at,m.completed_net))
        cutoff=m.at-timedelta(minutes=settings.window)
        while len(marks)>1 and marks[1].at<=cutoff:
            marks.popleft()
        while episodes and episodes[0][0]<=cutoff:
            episodes.popleft()
        if marks[0].at<=cutoff:
            out[m.at]=(m.equity-marks[0].equity,len(episodes))
    return out


def select_profile(active, scores, settings):
    """Choose only positive, adequately sampled challengers; otherwise flat."""
    usable={k:v[0] for k,v in scores.items() if v is not None
            and v[1]>=settings.minimum_episodes}
    incumbent=usable.get(active)
    if incumbent is not None and incumbent>0:
        return active,"incumbent positive; retain"
    best=max(usable,key=lambda k:usable[k],default=None)
    if best is None or usable[best]<=0:
        return None,"no positive adequately sampled profile"
    if incumbent is not None and usable[best]-incumbent<settings.improvement:
        return None,"improvement below threshold"
    if incumbent is None and usable[best]<settings.improvement:
        return None,"positive evidence below threshold"
    return best,"positive challenger after loss / flat"


def adaptive_replay(bars,costs,side,profiles,score_maps,lanes,settings,market,market_marks):
    evidence={k:rolling_evidence(v,costs,settings) for k,v in lanes.items()}
    active=None
    last_eval=None
    last_at=None
    journal=[]
    def decide(at,position):
        nonlocal active,last_eval,last_at
        if last_at is not None and at-last_at!=timedelta(minutes=1):
            active=None
            last_eval=None
        last_at=at
        if not position and (last_eval is None or at-last_eval>=timedelta(minutes=settings.interval)):
            values={k:evidence[k].get(at) for k in profiles}
            old=active
            active,reason=select_profile(active,values,settings)
            last_eval=at
            journal.append(dict(at=at,previous=old or "FLAT",selected=active or "FLAT",
                                reason=reason,scores=values))
        if active is None:
            return None
        proposal=decide_profile(profiles[active],score_maps[active].get(at),position,side,costs)
        if proposal is None:
            return None
        if abs(proposal[0])>abs(position)+1e-9 and not market_allows(market,market_marks.get(at),side):
            return position,"MARKET_VETO","30m market evidence"
        return proposal[0],proposal[1],active+": "+proposal[2]
    result=_replay(bars,costs,decide)
    return result,tuple(journal)


def study(bars,costs,long_profile,short_profile,settings,markets,phase_configs):
    """Matched historical profiles; selection is chronological, not hindsight ranking."""
    base=replay_v3_strategy_v2(strategy_key="macd-stoch-v2-1",bars=bars,
        timeframe="5m",costs=costs,max_bars=MAX_FILTER_EFFECT_BARS)
    marks=market_evidence(bars)
    reports={}
    score_cache={}
    for side,manual,market,phase_config,adaptive_settings in zip((1,-1),(long_profile,short_profile),markets,phase_configs,settings,strict=True):
        default=ClassicProfile()
        profiles={"Classic":default,"Egen":manual,
                  "Rask":replace(default,timeframe="2m"),
                  "Selektiv":replace(default,entry=.32,build=.05)}
        for p in profiles.values():
            if p not in score_cache:
                score_cache[p]=_scores(bars,p)
        score_maps={k:score_cache[p] for k,p in profiles.items()}
        lanes={k:fixed_replay(bars,costs,p,side,scores=score_maps[k]) for k,p in profiles.items()}
        phase={m.at:m for m in gate_trace(reference_marks(lanes["Egen"],costs),phase_config)}
        market_lane=fixed_replay(bars,costs,manual,side,scores=score_maps["Egen"],
                                market=market,market_marks=marks)
        phase_lane=fixed_replay(bars,costs,manual,side,scores=score_maps["Egen"],phase=phase)
        adaptive,journal=adaptive_replay(bars,costs,side,profiles,score_maps,lanes,adaptive_settings,market,marks)
        reports[side]=dict(profiles=profiles,lanes={**lanes,"Markedsfilter":market_lane,
            "Fasefilter":phase_lane,"Adaptiv":adaptive},journal=journal)
    return base,reports


@dataclass(frozen=True)
class ClassicParity:
    status: str
    compared_minutes: int
    original_steps: int
    split_steps: int
    long_rounds: int
    short_rounds: int
    unmatched_steps: int
    mismatched_minutes: int
    overlap_minutes: int
    max_inventory_delta: float
    max_equity_delta: float
    max_liquidation_delta: float
    cost_delta: float


def compare_classic_parity(base,long,short,costs,*,start=None,end=None):
    """Compare genuinely independent ledgers, including warmup.

    The date boundary only determines whether BOTH directions completed a
    trade in the selected measurement period. Every observed minute and
    execution step (including synthetic gap exits) must match across the
    entire replay. Equal terminal P/L alone is not evidence of parity.
    """
    def signature(e):
        return (e.at,e.kind,round(e.prior_lots,9),round(e.after_lots,9),
                round(e.price,8),round(e.cost_nok,8))
    a=Counter(signature(e) for e in base.events)
    b=Counter(signature(e) for e in (*long.events,*short.events))
    unmatched=sum((a-b).values())+sum((b-a).values())
    point_maps=[{p.at:p for p in run.points} for run in (base,long,short)]
    liquid_maps=[{m.at:m.equity for m in reference_marks(run,costs)}
                 for run in (base,long,short)]
    times=set.union(*(set(m) for m in point_maps))
    common=set.intersection(*(set(m) for m in point_maps))
    mismatched=len(times-common)
    overlap=0
    inventory_delta=equity_delta=liquidation_delta=0.
    seed=costs.starting_nav_nok
    normalized_scale=costs.point_value_nok*costs.lot_step
    for at in common:
        p,l,s=(m[at] for m in point_maps)
        inv=abs(p.lots-l.lots-s.lots)
        nav=abs(p.nav_nok-l.nav_nok-s.nav_nok+seed)/normalized_scale
        liq=abs(liquid_maps[0][at]-liquid_maps[1][at]-liquid_maps[2][at]
                +seed/normalized_scale)
        invalid_direction=l.lots<0 or s.lots>0
        simultaneous=bool(l.lots and s.lots)
        overlap+=int(simultaneous)
        inventory_delta=max(inventory_delta,inv)
        equity_delta=max(equity_delta,nav)
        liquidation_delta=max(liquidation_delta,liq)
        if (inv>1e-9 or nav>1e-6 or liq>1e-6 or invalid_direction or simultaneous
                or p.price!=l.price or p.price!=s.price):
            mismatched+=1
    cost_delta=base.total_cost_nok-long.total_cost_nok-short.total_cost_nok
    def rounds(run):
        return sum(e.kind=="CLOSE" and (start is None or e.at>=start)
                   and (end is None or e.at<end) for e in run.events)
    lr,sr=rounds(long),rounds(short)
    if unmatched or mismatched or abs(cost_delta)>1e-6:
        status="AVVIK"
    elif not common or not lr or not sr:
        status="UTILSTREKKELIG DATA"
    else:
        status="100 % SAMSVAR"
    return ClassicParity(status,len(common),len(base.events),
        len(long.events)+len(short.events),lr,sr,unmatched,mismatched,overlap,
        inventory_delta,equity_delta,liquidation_delta,cost_delta)


def classic_parity(bars,costs,*,start=None,end=None):
    """Frozen 5m original vs 5m directional Classic, with ALL gates disabled."""
    profile=ClassicProfile()
    base=replay_v3_strategy_v2(strategy_key="macd-stoch-v2-1",bars=bars,
        timeframe=profile.timeframe,costs=costs,max_bars=MAX_FILTER_EFFECT_BARS)
    from autotrader_v3_classic_direction_v1 import LONG_CLASSIC_KEY, SHORT_CLASSIC_KEY
    long=replay_v3_strategy_v2(strategy_key=LONG_CLASSIC_KEY,bars=bars,
        timeframe=profile.timeframe,costs=costs,max_bars=MAX_FILTER_EFFECT_BARS)
    short=replay_v3_strategy_v2(strategy_key=SHORT_CLASSIC_KEY,bars=bars,
        timeframe=profile.timeframe,costs=costs,max_bars=MAX_FILTER_EFFECT_BARS)
    return compare_classic_parity(base,long,short,costs,start=start,end=end),base,long,short
