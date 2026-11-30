"""Frozen market-screen candidates, PAPER only. No broker/runtime registration.

The discovery used irregular ~5m diagnostic snapshots. This adapter uses an
explicit 5m grid with observed BBO, and fixed shared 35m opportunities. It
is a NEW sampling protocol, not a claim of identical historical performance.
"""
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from math import cos, sin, pi, log, isfinite
from statistics import mean, pstdev
from zoneinfo import ZoneInfo

OSLO=ZoneInfo("Europe/Oslo")
UTC=timezone.utc
FIVE=timedelta(minutes=5)
SLOT=timedelta(minutes=35)

@dataclass(frozen=True)
class Candidate:
    key: str
    side: str
    hold_minutes: int
    phase: int | None
    description: str

CANDIDATES=(
    Candidate("M-S30","SHORT",30,None,"Range expansion 15m >= 1.9549455921196597 OR ROC 10m >= 26.032999999998005"),
    Candidate("M-S15","SHORT",15,None,"Range expansion 15m >= 1.9549455921196597 OR spectral low fraction 30m >= 0.5959103147764554"),
    Candidate("M-L15-US","LONG",15,2,"Reversal frequency 15m = 1 OR second difference Hurst R/S 45m <= -0.07129172836712665"),
    Candidate("M-L30","LONG",30,None,"Second difference signed ER 45m >= 0.22526851485355798"),
)

def _ratio(a,b):
    return a/b if abs(b)>1e-10 else None

def _diff(z):
    return [b-a for a,b in zip(z,z[1:])]

def _er(z):
    r=_diff(z)
    return _ratio(sum(r),sum(map(abs,r)))

def _hurst(z):
    r=_diff(z)
    sd=pstdev(r)
    if sd<=1e-10:
        return None
    c=[0.]
    m=mean(r)
    for x in r:
        c.append(c[-1]+x-m)
    span=max(c)-min(c)
    return log(span/sd)/log(len(r)) if span>0 else None

def _second(z,n,fn):
    if len(z)<n+3:
        return None
    a,b,c=(fn(z[-n-3:-2]),fn(z[-n-2:-1]),fn(z[-n-1:]))
    return None if any(x is None for x in (a,b,c)) else c-2*b+a

def _spectral_low(z):
    r=_diff(z); n=len(r); m=mean(r)
    power=[]
    for k in range(1,n//2+1):
        re=sum((x-m)*cos(2*pi*j*k/n) for j,x in enumerate(r))
        im=sum((x-m)*sin(2*pi*j*k/n) for j,x in enumerate(r))
        power.append(re*re+im*im)
    return _ratio(power[0],sum(power))

def evaluate(candidate, closes):
    """Closes are consecutive known 5m midpoints, oldest first.
    None means missing/undefined feature; never substitute a zero.
    OR requires both features to be known, as in the discovery scan.
    """
    z=tuple(float(x) for x in closes)
    if any(not isfinite(x) or x<=0 for x in z):
        return None
    key=candidate.key
    if key in ("M-S30","M-S15"):
        if len(z)<7:return None
        old,new=z[-7:-3],z[-4:]
        expansion=_ratio(max(new)-min(new),max(old)-min(old))
        other=z[-1]-z[-3] if key=="M-S30" else _spectral_low(z[-7:])
        if expansion is None or other is None:return None
        return expansion>=1.9549455921196597 or other>=(
            26.032999999998005 if key=="M-S30" else .5959103147764554)
    if key=="M-L15-US":
        if len(z)<12:return None
        r=_diff(z[-4:])
        rev=mean(a*b<0 for a,b in zip(r,r[1:]))
        h=_second(z,9,_hurst)
        return None if h is None else rev>=1 or h<=-.07129172836712665
    if key=="M-L30":
        d=_second(z,9,_er)
        return None if d is None else d>=.22526851485355798
    raise ValueError("unknown candidate")

@dataclass(frozen=True)
class Observation:
    model: str
    side: str
    phase: int
    signal_at: datetime
    status: str
    entry_at: datetime | None = None
    exit_at: datetime | None = None
    net: float | None = None
    spread: float | None = None
    mae: float | None = None

def boundaries(day):
    # Research definition, fixed Oslo time. Not an exchange calendar.
    return tuple(datetime.combine(day,time(h,m),tzinfo=OSLO).astimezone(UTC)
                 for h,m in ((0,0),(12,0),(15,30)))+(
                 datetime.combine(day+timedelta(days=1),time(0),tzinfo=OSLO).astimezone(UTC),)

def replay_day(quotes,day,*,asof,delay_s=300.,extra_points=2.,offset_minutes=0):
    """One fixed 35m opportunity clock shared by four independent PAPER models.

    At each boundary use first observed quote within 5s, decision after 10s
    (includes the input adapter's max 5s source receipt lag). Entry/exit
    use first genuine BBO at/after scheduled fill time, within 8s. Hold is
    measured from hypothetical entry fill. No order, no forward-selection of
    opportunities, no fabricated gap fills. Missing outcomes are explicit.
    """
    if asof.tzinfo is None or not (5<=delay_s<=300 and extra_points>=0
            and isfinite(extra_points) and offset_minutes in (0,5,10,15,20,25,30)):
        raise ValueError("invalid research scenario")
    qs=tuple(q for q in quotes if q.at<=asof)
    ts=tuple(q.at for q in qs)
    if any(a>=b for a,b in zip(ts,ts[1:])) or any(
        not(isfinite(q.bid) and isfinite(q.ask) and 0<q.bid<=q.ask) for q in qs):
        raise ValueError("invalid quote series")
    gaps=[0]
    for a,b in zip(ts,ts[1:]):gaps.append(gaps[-1]+int((b-a).total_seconds()>8))
    def first(at,wait):
        i=bisect_left(ts,at)
        return i if i<len(ts) and (ts[i]-at).total_seconds()<=wait else None
    def history(at):
        values=[]
        for k in range(11,-1,-1):
            i=first(at-k*FIVE,5)
            # A missing sample breaks the contiguous history, not the clock.
            if i is None:values=[]
            else:values.append(qs[i].mid)
        return values
    out=[]
    bounds=boundaries(day)
    for phase,(start,end) in enumerate(zip(bounds,bounds[1:])):
        t=start+timedelta(minutes=offset_minutes)
        while t+SLOT+timedelta(seconds=30)<=end:
            signal=t+timedelta(seconds=10)
            if signal>asof:break
            z=history(t)
            for c in CANDIDATES:
                if c.phase is not None and c.phase!=phase:continue
                def add(status,**kw):
                    out.append(Observation(c.key,c.side,phase,signal,status,**kw))
                decision=evaluate(c,z)
                if decision is None:
                    add("UNKNOWN_FEATURE");continue
                if not decision:
                    add("FLAT");continue
                target=signal+timedelta(seconds=delay_s)
                if target>asof:
                    add("PENDING_ENTRY");continue
                a=first(target,8)
                if a is None:
                    add("PENDING_ENTRY" if target+timedelta(seconds=8)>asof else "MISSING_ENTRY");continue
                exit_target=ts[a]+timedelta(minutes=c.hold_minutes)
                if exit_target>asof:
                    add("OPEN_PAPER",entry_at=ts[a]);continue
                b=first(exit_target,8)
                if b is None:
                    add("OPEN_PAPER" if exit_target+timedelta(seconds=8)>asof else "MISSING_EXIT",entry_at=ts[a]);continue
                if ts[b]>=end or gaps[b]!=gaps[a]:
                    add("GAP_OR_BOUNDARY",entry_at=ts[a],exit_at=ts[b]);continue
                qa,qb=qs[a],qs[b]
                sign=1 if c.side=="LONG" else -1
                ep=qa.ask if sign>0 else qa.bid
                xp=qb.bid if sign>0 else qb.ask
                mae=min(sign*((q.bid if sign>0 else q.ask)-ep) for q in qs[a:b+1])
                add("COMPLETED",entry_at=qa.at,exit_at=qb.at,
                    net=sign*(xp-ep)-extra_points,
                    spread=((qa.ask-qa.bid)+(qb.ask-qb.bid))/2,mae=mae)
            t+=SLOT
    return tuple(out)

def summarize(rows):
    out=[]
    for c in CANDIDATES:
        rr=[r for r in rows if r.model==c.key]
        trades=[r for r in rr if r.status=="COMPLETED"]
        eq=peak=dd=0.
        for r in trades:
            eq+=r.net;peak=max(peak,eq);dd=max(dd,peak-eq)
        out.append(dict(model=c.key,side=c.side,opportunities=len(rr),
            completed=len(trades),wins=sum(r.net>0 for r in trades),
            net_points=round(eq,3),max_closed_drawdown=round(dd,3),
            worst_trade_mae=min((r.mae for r in trades),default=None),
            unknown=sum(r.status=="UNKNOWN_FEATURE" for r in rr),
            pending=sum(r.status in ("PENDING_ENTRY","OPEN_PAPER") for r in rr),
            missing=sum(r.status in ("MISSING_ENTRY","MISSING_EXIT","GAP_OR_BOUNDARY") for r in rr)))
    return out
