"""Momentum Catcher v0.1 and blocked-entry diagnostics: PAPER ONLY.

No broker, order authority, policy writes or production runtime registration.
All market context is from consecutive, already completed 1m closes.
"""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from math import isfinite, log
from statistics import mean

from autotrader_impulse_catcher_v14 import ImpulseCatcherV14, config_v14

MINUTE = timedelta(minutes=1)
KEYS = ("momentum-catcher-long-v0-1", "momentum-catcher-short-v0-1")


def utc(value):
    d = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError("timezone required")
    return d.astimezone(timezone.utc)


def efficiency(closes):
    moves = [log(b/a) for a,b in zip(closes,closes[1:])]
    path = sum(abs(x) for x in moves)
    return sum(moves)/path if path > 1e-12 else 0.


def completed_retraces(closes, side):
    """Adverse close-to-close legs, confirmed by subsequent favorable movement.
    Exclude the left-boundary partial leg and current unfinished leg.
    Flat closes neither confirm nor break a leg.
    """
    if side not in ("LONG", "SHORT"):
        raise ValueError("side")
    sign = 1 if side == "LONG" else -1
    seen_favorable = False
    adverse = 0.
    out = []
    for a,b in zip(closes,closes[1:]):
        d = sign*(b-a)
        if d > 0:
            if seen_favorable and adverse > 0:
                out.append(adverse)
            seen_favorable = True
            adverse = 0.
        elif d < 0 and seen_favorable:
            adverse -= d
    return tuple(out)


@dataclass(frozen=True)
class Context:
    er30: float
    er60: float
    long_retraces: tuple
    short_retraces: tuple

    def state(self, er60=.32, er30=.42):
        def direction(x, threshold):
            return ("BULL" if x > 0 else "BEAR") if abs(x) >= threshold and x else "SIDEWAYS"
        a,b=direction(self.er60,er60),direction(self.er30,er30)
        return "SIDEWAYS" if a!="SIDEWAYS" and b!="SIDEWAYS" and a!=b else a

    def tolerance(self, side, minimum=3):
        values=self.long_retraces if side=="LONG" else self.short_retraces
        return mean(values) if len(values)>=minimum else None


class ClosedContext:
    def __init__(self,bars):
        self.bars=tuple(sorted((utc(b.bar_time),float(b.close)) for b in bars))
        self.times=tuple(t for t,_ in self.bars)
        if len(set(self.times))!=len(self.times):
            raise ValueError("duplicate bars")
        self.cache={}

    def at(self,at):
        boundary=utc(at).replace(second=0,microsecond=0)
        if boundary in self.cache:
            return self.cache[boundary]
        idx=bisect_left(self.times,boundary)
        rows=self.bars[max(0,idx-61):idx]
        c=None
        if (len(rows)==61 and rows[-1][0]==boundary-MINUTE
                and all(b[0]-a[0]==MINUTE for a,b in zip(rows,rows[1:]))
                and all(isfinite(p) and p>0 for _,p in rows)):
            p=[p for _,p in rows]
            c=Context(efficiency(p[-31:]),efficiency(p),
                      completed_retraces(p,"LONG"),completed_retraces(p,"SHORT"))
        self.cache[boundary]=c
        return c


def momentum_preview(quotes,context,*,side,start,end,er60=.32,er30=.42,
                     allow_sideways=False,retrace_multiple=1., cooldown=30):
    """IC14 entry with slower windows (15/30s), own retrace-only normal exit.
    Rolling tolerance updates at new favorable extremes, never widens on an
    active drawdown. Missing context blocks entry; gap exit is independent.
    Signal path is not a fill-aware broker model.
    """
    if side not in ("LONG","SHORT") or not (0<retrace_multiple<=5 and 0<er60<=1 and 0<er30<=1 and cooldown>=0):
        raise ValueError("invalid scenario")
    cfg=replace(config_v14(side),windows_seconds=(15,30),history_seconds=150,
                entry_confirmation_seconds=5,cooldown_seconds=cooldown)
    model=ImpulseCatcherV14(config=cfg)
    sign=1 if side=="LONG" else -1
    target="FLAT";extreme=threshold=last=None;out=[]
    for q in quotes:
        if q.at>end:
            break
        if last is not None and q.at<=last:
            raise ValueError("unordered quotes")
        gap=last is not None and (q.at-last).total_seconds()>cfg.quote_gap_seconds
        last=q.at
        c=context.at(q.at)
        state=c.state(er60,er30) if c else "UNKNOWN"
        allowed=state==("BULL" if sign>0 else "BEAR") or (allow_sideways and state=="SIDEWAYS")
        avg=c.tolerance(side) if c else None
        candidate=avg*retrace_multiple if avg is not None and avg>0 else None
        signal=None
        decision=model.on_quote(q.at,q.bid,q.ask,
                  allow_entry=(target=="FLAT" and start<=q.at and allowed and candidate is not None))
        if target!="FLAT":
            if gap:
                signal="QUOTE_GAP_FLAT"
            elif sign*(q.mid-extreme)>0:
                extreme=q.mid
                if candidate is not None:
                    threshold=candidate
            elif sign*(extreme-q.mid)>threshold:
                signal="MOMENTUM_RETRACE_EXIT"
            if signal:
                target="FLAT";model.last_exit_at=q.at
                extreme=threshold=None
        elif decision is not None and decision.target==side:
            target=side;extreme=q.mid;threshold=candidate
            signal="QUALIFIED_IMPULSE_V14" # shared cost-preview entry contract
            # Keep IC14 only as entry engine; it never manages this position.
            model.target="FLAT"
            model.entry_mid=model.extreme=model.last_extreme_at=model.entered_at=None
            model.candidate_at=model.retrace_at=None
        out.append(dict(at=q.at,mid=q.mid,target=target,decision=signal,regime=state,
                        mean_retrace=avg,exit_threshold=threshold,
                        exit_price=extreme-sign*threshold if extreme is not None else None))
    return out


def blocked_outcomes(events,quotes,context,*,delay_s=5.,horizons=(5,15,30,60),
                     extra_points=0.,max_wait_s=4.):
    """Independent, overlapping fixed-horizon counterfactuals per actual veto.
    Not V3 exit replay, total portfolio return, or historical broker fills.
    Entry and exit use executable BBO sides, no endpoint interpolation.
    """
    if not (0<=delay_s<=30 and extra_points>=0 and max_wait_s>0 and all(h>0 for h in horizons)):
        raise ValueError("invalid scenario")
    ts=[q.at for q in quotes]
    if any(a>=b for a,b in zip(ts,ts[1:])):
        raise ValueError("unordered quotes")
    def first(at):
        i=bisect_right(ts,at)
        return quotes[i] if i<len(ts) and (ts[i]-at).total_seconds()<=max_wait_s else None
    result=[];seen=set()
    for event in events:
        key=tuple(event[k] for k in ("instance_id","strategy_key","decision_key","action","direction"))
        if key in seen:
            continue
        seen.add(key)
        side=event["direction"]
        if side not in ("LONG","SHORT") or event["action"] not in ("OPEN","ADD"):
            continue
        t=utc(event["blocked_at"]);sign=1 if side=="LONG" else -1
        c=context.at(t)
        a=first(t+timedelta(seconds=delay_s))
        for h in horizons:
            b=first(a.at+timedelta(minutes=h)) if a else None
            net=None
            if a and b:
                net=sign*((b.bid if sign>0 else b.ask)-(a.ask if sign>0 else a.bid))-extra_points
            result.append(dict(at=t,side=side,action=event["action"],strategy=event["strategy_key"],
                state=event["state"],horizon_min=h,net_points=net,
                er30=c.er30 if c else None,er60=c.er60 if c else None,
                context_state=c.state() if c else "UNKNOWN",
                candidate_020=c.state(.20,.30) if c else "UNKNOWN",
                candidate_010=c.state(.10,.20) if c else "UNKNOWN",
                entry_fill=a.at if a else None,exit_fill=b.at if b else None))
    return result
