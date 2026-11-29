"""Research-only comparison of paired IC14 signals and executions.
No authority, broker requests, settings writes, or activation gates.
A score is the fraction of the larger trade count matched one-to-one on BOTH
legs within a chosen tolerance. Empty histories never pass.
"""
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from statistics import median
from autotrader_ic14_live_comparison_v1 import utc

ENTRY="QUALIFIED_IMPULSE_V14"
EXITS=frozenset(("CONFIRMED_EXIT","URGENT_REVERSAL","QUOTE_GAP_EXIT","GAP_EXIT","QUOTE_GAP_FLAT"))

@dataclass(frozen=True)
class Trade:
    entry:datetime
    exit:datetime
    reason:str=""
    def __post_init__(self):
        if self.exit<self.entry:raise ValueError("exit before entry")

@dataclass(frozen=True)
class Pairing:
    trades:tuple
    boundary:int=0
    invalid:int=0

def signal_trades(events):
    """Events: (timestamp, reason). Never assume an initial position.
    A leading exit/trailing entry is a boundary, not a completed roundtrip.
    Repeated entries or unknown actions are incomplete evidence.
    """
    out=[];entry=None;boundary=invalid=0
    for at,reason in sorted(events,key=lambda x:utc(x[0])):
        at=utc(at)
        if reason==ENTRY:
            if entry is not None:invalid+=1
            entry=at
        elif reason in EXITS:
            if entry is None:
                boundary+=1
            else:
                out.append(Trade(entry,at,reason));entry=None
        else:
            invalid+=1
    return Pairing(tuple(out),boundary+int(entry is not None),invalid)

def broker_trades(events,*,side,key,clock="executed_at"):
    """Pair inventory transitions, not order count. Use only attributable
    selected-variant roundtrips. Unknown/mixed strategy or missing fill time
    is flagged; no silent substitution of reconciliation for fill.
    """
    if side not in ("LONG","SHORT") or clock not in ("executed_at","filled_at"):
        raise ValueError("invalid broker comparison")
    sign=1 if side=="LONG" else -1
    out=[];entry=None;boundary=invalid=0
    for r in sorted(events,key=lambda x:utc(x["executed_at"])):
        tag=r.get("strategy_key")
        if tag!=key:
            if tag is None:invalid+=1
            if entry is not None:invalid+=1;entry=None
            continue
        try:
            before=sign*float(r["inventory_before"]);after=sign*float(r["inventory_after"])
            if not isfinite(before) or not isfinite(after):raise ValueError()
            if abs(before)<1e-9 and after>1e-9:
                if entry is not None:invalid+=1
                entry=utc(r[clock]) if r.get(clock) else None
                if entry is None:invalid+=1
            elif before>1e-9 and abs(after)<1e-9:
                if not r.get(clock):
                    invalid+=1;entry=None
                elif entry is None:boundary+=1
                else:
                    at=utc(r[clock])
                    if at<entry:invalid+=1
                    else:out.append(Trade(entry,at))
                    entry=None
            else:
                # Partial changes/flip are not a one-tranche IC14 roundtrip.
                invalid+=1;entry=None
        except (TypeError,ValueError,KeyError):
            invalid+=1;entry=None
    return Pairing(tuple(out),boundary+int(entry is not None),invalid)

@dataclass(frozen=True)
class Match:
    sim:Trade
    live:Trade
    @property
    def entry_delta(self):return (self.live.entry-self.sim.entry).total_seconds()
    @property
    def exit_delta(self):return (self.live.exit-self.sim.exit).total_seconds()
    @property
    def hold_delta(self):return self.exit_delta-self.entry_delta

@dataclass(frozen=True)
class Coherence:
    sim_count:int
    live_count:int
    matches:tuple
    sim_only:tuple
    live_only:tuple
    @property
    def score(self):
        n=max(self.sim_count,self.live_count)
        return len(self.matches)/n if n else None
    @property
    def count_agreement(self):
        n=max(self.sim_count,self.live_count)
        return min(self.sim_count,self.live_count)/n if n else None
    @property
    def entry_mae(self):return median(abs(m.entry_delta) for m in self.matches) if self.matches else None
    @property
    def exit_mae(self):return median(abs(m.exit_delta) for m in self.matches) if self.matches else None

def compare_trades(sim,live,*,tolerance_s=5.):
    """Ordered, non-overlapping roundtrips. Earliest compatible pair wins.
    Both entry and exit must be within tolerance; no reuse of a trade.
    This preserves maximum ordered match count for monotone endpoints;
    it does not optimize timing residual among ambiguous matches.
    """
    if not isfinite(tolerance_s) or not 0<=tolerance_s<=60:raise ValueError("invalid tolerance")
    a=tuple(sorted(sim,key=lambda t:t.entry));b=tuple(sorted(live,key=lambda t:t.entry))
    for seq in (a,b):
        if any(x.exit>y.entry for x,y in zip(seq,seq[1:])):
            raise ValueError("overlapping roundtrips")
    i=j=0;matched=[];ao=[];bo=[]
    while i<len(a) and j<len(b):
        m=Match(a[i],b[j]);e=m.entry_delta;x=m.exit_delta
        if abs(e)<=tolerance_s and abs(x)<=tolerance_s:
            matched.append(m);i+=1;j+=1
        elif e>tolerance_s or (abs(e)<=tolerance_s and x>tolerance_s):
            ao.append(a[i]);i+=1
        else:
            bo.append(b[j]);j+=1
    return Coherence(len(a),len(b),tuple(matched),tuple(ao)+a[i:],tuple(bo)+b[j:])

def status(report,*,complete=False,minimum=50,threshold=.98):
    """Numerical threshold is NOT historical provenance or activation authority."""
    if report.score is None:return "NO_TRADES"
    if report.score<threshold:return "BELOW_THRESHOLD"
    if not complete:return "INCOMPLETE_EVIDENCE"
    if min(report.sim_count,report.live_count)<minimum:return "SMALL_SAMPLE"
    return "PASS"
