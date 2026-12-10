"""Channel Trader v1: causal, read-only geometric observer.

Completed minute closes form candidates; archived fresh BBO mids can break a
previously established boundary immediately at receipt. No orders or P/L.
"""
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from math import isfinite, sqrt, atan, degrees

MINUTE=timedelta(minutes=1)
WINDOWS=(8,15,30,60)
# Fixed research hypotheses, not calibrated trading settings.
MIN_EFF=.45
MIN_QUALITY=1.5
MIN_SLOPE_BPS=.12
PADDING_BPS=.4
BREAK_BPS=.5
MAX_QUOTE_DELAY=timedelta(seconds=5)


def utc(x):
    t=x if isinstance(x,datetime) else datetime.fromisoformat(str(x).replace("Z","+00:00"))
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


@dataclass(frozen=True)
class Point:
    at: datetime
    price: float


@dataclass(frozen=True)
class Channel:
    origin: datetime
    intercept: float
    slope: float
    low: float
    high: float
    reference: float
    window: int
    efficiency: float
    displacement: float
    detected: datetime
    version_at: datetime
    version: int=1

    @property
    def side(self):
        return 1 if self.slope>0 else -1

    @property
    def width(self):
        return self.high-self.low

    @property
    def slope_bps(self):
        return self.slope/self.reference*10000

    @property
    def width_bps(self):
        return self.width/self.reference*10000

    @property
    def angle(self):
        # Fixed metric: one time unit = 1 minute; one price unit = 1 bp of
        # frozen reference price. Never infer angle from screen pixels.
        return degrees(atan(self.slope_bps))

    @property
    def orthogonal_width(self):
        return self.width_bps/sqrt(1+self.slope_bps**2)

    @property
    def quality(self):
        return abs(self.slope)*(self.window-1)/self.width

    def bounds(self,at):
        center=self.intercept+self.slope*((at-self.origin).total_seconds()/60)
        return center+self.low,center+self.high


@dataclass(frozen=True)
class Revision:
    channel: Channel
    end: datetime
    reason: str


@dataclass(frozen=True)
class Event:
    at: datetime
    action: str
    reason: str
    price: float
    side: int
    source: str


@dataclass(frozen=True)
class Observation:
    at: datetime
    active: Channel|None
    candidates: tuple
    revisions: tuple
    events: tuple
    points: tuple
    quote_count: int
    last_quote: datetime|None
    last_bar: datetime|None


def fit(points,reference):
    n=len(points)
    if n<8 or reference<=0 or not all(isfinite(p.price) and p.price>0 for p in points):
        return None
    if any(b.at-a.at!=MINUTE for a,b in zip(points,points[1:])):
        return None
    center=(n-1)/2
    mean=sum(p.price for p in points)/n
    slope=sum((i-center)*(p.price-mean) for i,p in enumerate(points))/sum((i-center)**2 for i in range(n))
    intercept=mean-slope*center
    residual=[p.price-intercept-slope*i for i,p in enumerate(points)]
    padding=reference*PADDING_BPS/10000
    travel=sum(abs(b.price-a.price) for a,b in zip(points,points[1:]))
    dp=points[-1].price-points[0].price
    eff=dp/travel if travel else 0.
    return Channel(points[0].at,intercept,slope,min(residual)-padding,max(residual)+padding,
                   reference,n,eff,dp,points[-1].at,points[-1].at)


def qualifies(c):
    return (c is not None and abs(c.slope_bps)>=MIN_SLOPE_BPS
            and abs(c.efficiency)>=MIN_EFF and c.slope*c.displacement>0
            and c.quality>=MIN_QUALITY)


def tighten(c,points,at):
    """Same slope, same origin, narrower parallel envelope only.
    Never move the adverse boundary away from price; past versions immutable.
    """
    if at-c.version_at<timedelta(minutes=5) or len(points)<12:
        return None
    recent=points[-12:]
    if recent[0].at<c.detected:
        return None
    residual=[p.price-c.intercept-c.slope*((p.at-c.origin).total_seconds()/60) for p in recent]
    pad=c.reference*PADDING_BPS/10000
    lo,hi=min(residual)-pad,max(residual)+pad
    if lo<c.low or hi>c.high or hi-lo>=.85*c.width:
        return None
    return replace(c,low=lo,high=hi,version_at=at,version=c.version+1)


def observe(bars,quotes,now):
    """Replay receipt-ordered quotes and closed bars. Canonical bar availability
    is modeled at close; later backfills/revisions cannot prove real as-of state.
    Quote data must already have arrived and have <=5s source delay.
    """
    now=utc(now)
    points=[]
    for b in bars:
        at=utc(b.bar_time)+MINUTE
        price=float(b.close)
        if at<=now and isfinite(price) and price>0:
            points.append(Point(at,price))
    points.sort(key=lambda p:p.at)
    if len({p.at for p in points})!=len(points):
        raise ValueError("duplicate minute bars")
    stream=[(p.at,0,p.at,p.price) for p in points]
    last_source=None
    accepted=[]
    for q in sorted(quotes,key=lambda r:(utc(r["received_at"]),utc(r["quote_at"]))):
        at,seen=utc(q["quote_at"]),utc(q["received_at"])
        bid,ask=float(q["bid"]),float(q["ask"])
        if not (at<=seen<=now and seen-at<=MAX_QUOTE_DELAY and
                isfinite(bid) and isfinite(ask) and 0<bid<=ask):
            continue
        if last_source is not None and at<=last_source:
            continue
        last_source=at
        accepted.append(seen)
        stream.append((seen,1,at,(bid+ask)/2))
    stream.sort()
    active=None
    history=[]
    revisions=[]
    events=[]
    candidates=()
    last_bar=None
    reference=None
    blocked_until=None

    def finish(at,price,action,reason,source):
        nonlocal active,blocked_until
        revisions.append(Revision(active,at,reason))
        events.append(Event(at,action,reason,price,active.side,source))
        active=None
        blocked_until=at

    for seen,kind,at,price in stream:
        # Invalidate a stale formation before looking at new observations.
        if active and last_bar and seen-last_bar>MINUTE+timedelta(seconds=5):
            finish(seen,price,"GAP","minute continuity lost","coverage")
        if active and at>=active.version_at:
            lo,hi=active.bounds(at)
            pad=active.reference*BREAK_BPS/10000
            if (active.side>0 and price<lo-pad) or (active.side<0 and price>hi+pad):
                finish(seen,price,"BREAK","adverse breach of prior boundary",
                       "BBO" if kind else "1m close")
        if kind:
            continue
        if last_bar is not None and at-last_bar!=MINUTE:
            history=[]
            reference=None
            candidates=()
        last_bar=at
        if reference is None:
            reference=price
        history.append(Point(at,price))
        history=history[-max(WINDOWS):]
        candidates=tuple(fit(history[-n:],reference) for n in WINDOWS if len(history)>=n)
        candidates=tuple(c for c in candidates if c is not None)
        if active:
            adjusted=tighten(active,history,at)
            if adjusted:
                revisions.append(Revision(active,at,"tightened parallel envelope"))
                active=adjusted
                events.append(Event(at,"ADJUST","same slope; narrower envelope",price,active.side,"1m close"))
        elif blocked_until is None or at>blocked_until:
            # Shortest qualifying structure can establish a new local channel
            # before the long scales turn. Longer scales remain diagnostics.
            valid=[c for c in candidates if qualifies(c)]
            if valid:
                active=valid[0]
                events.append(Event(at,"FORMATION","first qualifying causal window",price,active.side,"1m close"))
    if active and last_bar and now-last_bar>MINUTE+timedelta(seconds=5):
        finish(now,points[-1].price,"GAP","minute feed stale","coverage")
    return Observation(now,active,candidates,tuple(revisions),tuple(events),tuple(points),
                       len(accepted),accepted[-1] if accepted else None,last_bar)
