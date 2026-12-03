"""Phase Resonance Gate v0.1 — isolated PAPER control; no order or DB calls.

Input is the ungated strategy's causal, minute-close liquidation NAV, not
a market direction label. A future controller may supply validated settings
and a manual command through the same pure interface.
"""
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from math import isfinite
from collections import deque
from strategy_lab_v2_replay import replay_v3_strategy_v2

@dataclass(frozen=True, slots=True)
class GateConfig:
    window: int = 20
    attack: int = 5
    release: int = 3
    hold: int = 5
    threshold: float = 2.0
    winners: int = 2
    mode: str = "AUTO"
    require_reference_flat: bool = True
    loss_episode_veto: bool = True

    def __post_init__(self):
        for key, low, high in (("window",2,120),("attack",1,60),("release",1,60),
                               ("hold",0,120),("winners",0,10)):
            value=getattr(self,key)
            if type(value) is not int or not low<=value<=high:
                raise ValueError("invalid "+key)
        if not isfinite(self.threshold) or self.threshold<0:
            raise ValueError("invalid threshold")
        if type(self.require_reference_flat) is not bool or type(self.loss_episode_veto) is not bool:
            raise ValueError("invalid evidence policy")
        if self.mode not in ("AUTO","OPEN","CLOSED"):
            raise ValueError("invalid gate mode")

@dataclass(frozen=True, slots=True)
class ReferenceMark:
    at: object
    equity: float
    lots: float
    completed_net: float | None = None
    reset: bool = False

@dataclass(frozen=True, slots=True)
class GateMark:
    at: object
    allowed: bool
    reference_flat: bool
    net_points: float | None
    wins: int
    losses: int
    reason: str

def reference_marks(result,costs):
    """Cost-normalized liquidation equity; count complete flat-to-flat episodes.

    An episode starts at the last flat mark before the first actual PAPER fill.
    Adds/reductions contribute to the same episode. Artificial gap closes
    are never credited; the observation clock restarts on discontinuity.
    """
    scale=costs.point_value_nok*costs.lot_step
    gap_times={e.at for e in result.events if e.kind=="GAP_FLAT"}
    previous=None
    start=None
    for p in result.points:
        reset=(previous is None or p.at-previous.at!=timedelta(minutes=1)
               or previous.at in gap_times)
        completed=None
        if reset:
            start=None
        elif not previous.lots and p.lots:
            start=previous.nav_nok
        elif previous.lots and not p.lots:
            if start is not None:
                completed=(p.nav_nok-start)/scale
            start=None
        close_cost=(abs(p.lots)*p.price*costs.point_value_nok*
                    (costs.spread_bps/20000+costs.variable_fee_bps/10000)
                    +costs.fixed_fee_nok) if p.lots else 0.
        yield ReferenceMark(p.at,(p.nav_nok-close_cost)/scale,p.lots,completed,reset)
        previous=p

class GateMachine:
    """Shared streaming and historical hysteresis; bounded serializable state."""
    def __init__(self,config,state=None):
        self.config=config
        state=state or {}
        stamp=lambda x: datetime.fromisoformat(x) if x else None
        self.history=deque(ReferenceMark(stamp(m["at"]),m["equity"],m["lots"],
            m.get("completed_net"),m.get("reset",False)) for m in state.get("history",()))
        self.episodes=deque((stamp(t),n) for t,n in state.get("episodes",()))
        self.opened=stamp(state.get("opened"))
        self.positive=stamp(state.get("positive"))
        self.negative=stamp(state.get("negative"))
        self.previous=stamp(state.get("previous"))
        self.allowed=bool(state.get("allowed",False))

    def dump(self):
        def stamp(x):return x.isoformat() if x else None
        return dict(history=[dict(**{**asdict(m),"at":stamp(m.at)}) for m in self.history],
            episodes=[(stamp(t),n) for t,n in self.episodes],
            opened=stamp(self.opened),positive=stamp(self.positive),
            negative=stamp(self.negative),previous=stamp(self.previous),
            allowed=self.allowed)

    def advance(self,m):
        config=self.config
        if self.previous is not None and m.at<=self.previous:
            raise ValueError("reference marks must be strictly increasing")
        reset=m.reset or self.previous is None or m.at-self.previous!=timedelta(minutes=1)
        if reset or not isfinite(m.equity):
            self.history.clear();self.episodes.clear()
            self.opened=self.positive=self.negative=None
            self.allowed=False
        self.previous=m.at
        if not isfinite(m.equity):
            return GateMark(m.at,False,False,None,0,0,"DATA_MISSING")
        self.history.append(m)
        cutoff=m.at-timedelta(minutes=config.window)
        while len(self.history)>1 and self.history[1].at<=cutoff:
            self.history.popleft()
        if m.completed_net is not None and isfinite(m.completed_net) and not reset:
            self.episodes.append((m.at,m.completed_net))
        while self.episodes and self.episodes[0][0]<=cutoff:
            self.episodes.popleft()
        wins=sum(n>0 for _,n in self.episodes)
        losses=sum(n<0 for _,n in self.episodes)
        net=m.equity-self.history[0].equity if self.history[0].at<=cutoff else None
        if config.mode!="AUTO":
            self.allowed=config.mode=="OPEN"
            reason="MANUAL_"+config.mode
        elif net is None:
            self.allowed=False
            reason="WARMUP"
        else:
            adverse=net < -config.threshold or (config.loss_episode_veto and
                sum(n<0 for _,n in list(self.episodes)[-3:])>=2)
            favorable=net>config.threshold and wins>=config.winners and not adverse
            self.positive=(self.positive or m.at) if favorable else None
            self.negative=(self.negative or m.at) if adverse else None
            if not self.allowed and self.positive is not None and m.at-self.positive>=timedelta(minutes=config.attack):
                self.allowed=True
                self.opened=m.at
                self.negative=None
            if self.allowed and self.negative is not None and self.opened is not None and (
                m.at-self.opened>=timedelta(minutes=config.hold) and
                m.at-self.negative>=timedelta(minutes=config.release)):
                self.allowed=False
                self.opened=self.positive=None
            reason="OPEN" if self.allowed else "BLOCKED"
        return GateMark(m.at,self.allowed,not bool(m.lots),net,wins,losses,reason)


def gate_trace(marks,config):
    """Only past/current observations; same state machine as forward PAPER."""
    machine=GateMachine(config)
    return tuple(machine.advance(mark) for mark in marks)

def expansion_allowed(trace,at,position,target,*,require_reference_flat=True):
    """Only fresh own decisions; optionally require a flat virtual reference."""
    if abs(target)<=abs(position)+1e-9 or target*position<0:
        return True
    mark=trace.get(at)
    return bool(mark and mark.allowed and (position or mark.reference_flat or not require_reference_flat))

def compare(*,bars,costs,strategy_key,timeframe,regime_timeframe,exit_timeframe,config,reference=None,decision_cache=None,max_bars=3000):
    args=dict(bars=bars,costs=costs,strategy_key=strategy_key,timeframe=timeframe,
              regime_timeframe=regime_timeframe,exit_timeframe=exit_timeframe,max_bars=max_bars)
    reference=reference if reference is not None else replay_v3_strategy_v2(**args,decision_cache=decision_cache)
    trace=gate_trace(reference_marks(reference,costs),config)
    by_time={m.at:m for m in trace}
    filtered=replay_v3_strategy_v2(**args,decision_cache=decision_cache,
        entry_gate=lambda at,p,t:expansion_allowed(by_time,at,p,t,
            require_reference_flat=(config.mode=="AUTO" and config.require_reference_flat)))
    return reference,filtered,trace

# Predeclared exploration grid, not optimized settings or operator preferences.
EXPLORATORY_CONFIGS=tuple(GateConfig(window=w,attack=a,release=r,hold=h,threshold=t,winners=n)
    for w,a,r,h,t,n in ((10,2,2,0,0.,1),(20,3,2,5,0.,1),(20,5,3,5,2.,2),
                         (30,5,2,10,5.,2),(30,10,5,5,2.,2),(45,5,5,10,5.,2),
                         (45,10,3,0,0.,1),(60,10,5,15,5.,3)))

# Matched causal minute-scale candidates. No selected winner or fitted thresholds.
# Pair each strict no-chase candidate with independent fresh entry permission;
# both run the pure strategy again on their own actual PAPER inventory.
MINUTE_CONFIGS=tuple(GateConfig(window=w,attack=a,release=r,hold=h,
    threshold=t,winners=n,require_reference_flat=flat,loss_episode_veto=bool(n))
    for w,a,r,h,t,n in ((2,2,2,0,0.,0),(5,2,2,0,0.,0),
                         (10,2,2,5,2.,0),(15,5,2,5,2.,0),
                         (20,5,5,10,2.,0),(30,5,5,10,5.,0),
                         (45,10,5,20,5.,0),(60,10,10,30,5.,0),
                         (20,3,2,5,0.,1),(30,5,3,10,2.,2))
    for flat in (True,False))
