"""Matched historical PAPER effect, not verified broker/account performance."""
from dataclasses import dataclass, asdict
from datetime import timedelta
from math import isfinite

@dataclass(frozen=True)
class HistoricalEffect:
    start: object
    end: object
    observed_minutes: int
    calendar_minutes: int
    rows: tuple

def historical_effect(reference, filtered, *, start, end):
    """Compare the same observed close marks, excluding prior warmup P/L.

    Fills are booked at the following close. An event at the initial close
    belongs to the following interval, including artificial GAP_FLAT.
    Gross = net marked change + charges booked in that interval.
    Open positions are marked at mid/close, not assumed liquidated.
    """
    if start.tzinfo is None or end.tzinfo is None or end <= start:
        raise ValueError("invalid evaluation interval")
    if reference.strategy != filtered.strategy:
        raise ValueError("different strategies")
    clocks = [tuple(p.at for p in x.points) for x in (reference, filtered)]
    if clocks[0] != clocks[1] or any(b <= a for a,b in zip(clocks[0],clocks[0][1:])):
        raise ValueError("unmatched observation clocks")
    if any(a.price != b.price for a,b in zip(reference.points,filtered.points)):
        raise ValueError("unmatched prices")
    idx = [i for i,t in enumerate(clocks[0]) if start <= t <= end]
    if len(idx) < 2:
        raise ValueError("insufficient matched observations")
    first,last = idx[0],idx[-1]
    a,b = clocks[0][first],clocks[0][last]
    rows = []
    for label,result in (("Uten filter",reference),("Med filter",filtered)):
        path = result.points[first:last+1]
        events = [e for e in result.events if a <= e.at < b]
        net = path[-1].nav_nok-path[0].nav_nok
        cost = sum(e.cost_nok for e in events)
        if not isfinite(net) or not isfinite(cost) or cost < 0:
            raise ValueError("invalid replay accounting")
        peak = path[0].nav_nok
        dd = 0.
        for p in path:
            peak = max(peak,p.nav_nok)
            dd = max(dd,peak-p.nav_nok)
        rows.append(dict(modell=label, brutto=net+cost, kostnader=cost,
            netto=net, ordreendringer=sum(e.kind!="GAP_FLAT" for e in events),
            innganger=sum(e.kind=="OPEN" for e in events),
            utganger=sum(e.kind=="CLOSE" for e in events),
            gap_flat=sum(e.kind=="GAP_FLAT" for e in events),
            blokkert=sum(p.signal=="PHASE_GATE_VETO" for p in path[1:]),
            maks_drawdown=dd, beholdning_start=path[0].lots,
            beholdning_slutt=path[-1].lots))
    # Count observed minute increments, not missing elapsed intervals.
    observed = sum(y-x==timedelta(minutes=1) for x,y in
                   zip(clocks[0][first:last],clocks[0][first+1:last+1]))
    return HistoricalEffect(a,b,observed,int((end-start).total_seconds()//60),tuple(rows))
