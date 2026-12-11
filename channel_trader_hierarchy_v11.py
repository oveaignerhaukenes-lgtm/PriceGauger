"""Channel Trader 1.1: independent causal channel tracks, observation only.

No trading authority. Use the V1 fit/normalization, but keep each scale alive
independently. Refit only after checking the old adverse boundary.
"""
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from math import isfinite
from channel_trader_observer_v1 import (
    Channel, Point, WINDOWS, MINUTE, MAX_QUOTE_DELAY, fit, qualifies, utc,
)

# Provisional hypotheses; fixed, not fitted to profitability.
PADDING_BPS_V11=1.0
BREAK_BPS_V11=.5
MAX_TURN=.15
MIN_CHANGE=.02
MAX_ADVERSE_RETREAT_BPS=.5
MAX_WIDTH_RATIO=1.25


@dataclass(frozen=True)
class Track:
    scale: int
    identity: str
    channel: Channel
    formed: Channel
    retreat_used: float=0.


@dataclass(frozen=True)
class TrackEvent:
    at: datetime
    scale: int
    identity: str
    action: str
    reason: str
    price: float
    side: int
    source: str
    surviving_scales: tuple=()


@dataclass(frozen=True)
class Segment:
    track: Track
    end: datetime
    reason: str


@dataclass(frozen=True)
class Hierarchy:
    at: object
    active: tuple
    candidates: tuple
    segments: tuple
    events: tuple
    points: tuple
    quote_count: int
    last_quote: datetime|None
    last_bar: datetime|None


def candidate(points,reference):
    c=fit(points,reference)
    if c is None:
        return None
    # V1 pads by .4 bp; use wider explicit margin for V1.1.
    extra=reference*(PADDING_BPS_V11-.4)/10000
    return replace(c,low=c.low-extra,high=c.high+extra)


def adverse(c,at):
    lo,hi=c.bounds(at)
    return lo if c.side>0 else hi


def violated(c,at,price):
    return c.side*(price-adverse(c,at)) < -c.reference*BREAK_BPS_V11/10000


def revise(track,new,at,price):
    """Pivot at a checked minute close, bounded slope/width changes.

    At the revision instant, total outward translations over the entire
    identity may not exceed .5 bp. Slope may pivot, but the current price
    must pass the previous boundary first. A change in future projection
    is deliberate, not retrospective rewriting.
    Every accepted geometry is immutable and only effective from at.
    """
    old=track.channel
    if (new is None or not qualifies(new) or new.side!=old.side
            or at-old.version_at<timedelta(minutes=max(3,track.scale//4))):
        return None
    # New geometry may use earlier formation data, but never future data.
    if new.version_at!=at or violated(old,at,price):
        return None
    target_slope=max(old.slope-abs(old.slope)*MAX_TURN,
                     min(old.slope+abs(old.slope)*MAX_TURN,new.slope))
    lo,hi=new.bounds(at)
    # Re-anchor at current time; keep candidate envelope vertical width.
    # No arbitrary widening or repeated outward translations.
    if hi-lo>old.width*MAX_WIDTH_RATIO or hi-lo>track.formed.width*MAX_WIDTH_RATIO:
        return None
    prev=adverse(old,at)
    allowance=max(0.,old.reference*MAX_ADVERSE_RETREAT_BPS/10000-track.retreat_used)
    if old.side>0:
        lo=max(lo,prev-allowance)
    else:
        hi=min(hi,prev+allowance)
    if hi-lo<old.reference*PADDING_BPS_V11/10000 or not lo<=price<=hi:
        return None
    # Retain latest window statistics as diagnostics, separate from formation.
    revised=replace(old,origin=at,intercept=(lo+hi)/2,slope=target_slope,
        low=-(hi-lo)/2,high=(hi-lo)/2,version_at=at,version=old.version+1,
        efficiency=new.efficiency,displacement=new.displacement)
    if (abs(target_slope-old.slope)<abs(old.slope)*MIN_CHANGE
            and abs(revised.width-old.width)<old.width*.1
            and abs(adverse(revised,at)-prev)<old.reference*.2/10000):
        return None
    retreat=max(0.,old.side*(prev-adverse(revised,at)))
    return replace(track,channel=revised,retreat_used=track.retreat_used+retreat)


def observe_hierarchy(bars,quotes,now):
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
        if not(at<=seen<=now and seen-at<=MAX_QUOTE_DELAY
               and isfinite(bid) and isfinite(ask) and 0<bid<=ask):
            continue
        if last_source is not None and at<=last_source:
            continue
        last_source=at
        accepted.append(seen)
        stream.append((seen,1,at,(bid+ask)/2))
    stream.sort()
    active={}
    segments=[]
    events=[]
    history=[]
    candidates=()
    last_bar=None
    reference=None
    blocked={}

    def close_tracks(scales,seen,price,action,reason,source):
        removed=[active.pop(n) for n in scales]
        for track in removed:
            blocked[track.scale]=seen
            segments.append(Segment(track,seen,reason))
            survivors=tuple(n for n,t in sorted(active.items())
                if n>track.scale and t.channel.side==track.channel.side)
            events.append(TrackEvent(seen,track.scale,track.identity,action,
                reason,price,track.channel.side,source,survivors))

    for seen,kind,at,price in stream:
        if last_bar is not None and seen-last_bar>MINUTE+timedelta(seconds=5):
            if active:
                close_tracks(tuple(sorted(active)),last_bar+MINUTE+timedelta(seconds=5),history[-1].price,"GAP","minute feed stale","coverage")
        # Evaluate all tracks against their PREVIOUS version simultaneously.
        # A smaller break must not clear a surviving larger channel.
        broken=tuple(n for n,t in sorted(active.items())
            if at>=t.channel.version_at and violated(t.channel,at,price))
        if broken:
            close_tracks(broken,seen,price,"BREAK","adverse breach of prior boundary",
                         "BBO" if kind else "1m close")
        if kind:
            continue
        if last_bar is not None and at-last_bar!=MINUTE:
            history=[]
            reference=None
        last_bar=at
        if reference is None:
            reference=price
        history=(history+[Point(at,price)])[-max(WINDOWS):]
        candidates=tuple(c for n in WINDOWS if len(history)>=n
            if (c:=candidate(history[-n:],reference)) is not None)
        for new in candidates:
            n=new.window
            if n in active:
                old=active[n]
                adjusted=revise(old,new,at,price)
                if adjusted:
                    segments.append(Segment(old,at,"adjusted"))
                    active[n]=adjusted
                    events.append(TrackEvent(at,n,old.identity,"ADJUST","bounded angle/envelope revision",
                        price,old.channel.side,"1m close"))
            elif (n not in blocked or at>blocked[n]) and qualifies(new):
                # Independent tracks, deterministic identity per formation.
                identity=f"{n}m/{at.isoformat()}"
                active[n]=Track(n,identity,new,new)
                events.append(TrackEvent(at,n,identity,"FORMATION","qualified independent window",
                    price,new.side,"1m close"))
    if last_bar and now-last_bar>MINUTE+timedelta(seconds=5):
        if active:
            close_tracks(tuple(sorted(active)),last_bar+MINUTE+timedelta(seconds=5),points[-1].price,"GAP","minute feed stale","coverage")
        candidates=()
    return Hierarchy(now,tuple(t for _,t in sorted(active.items())),candidates,
        tuple(segments),tuple(events),tuple(points),len(accepted),
        accepted[-1] if accepted else None,last_bar)
