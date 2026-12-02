"""Chronological minute-phase experiment using private canonical bars.

No external network, orders, or database writes. The loader is supplied by
the caller; every day is a separate two-day warmup+evaluation scenario.
Never use held-out dates for candidate selection.
"""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from statistics import median
from phase_resonance_gate_v01 import compare, reference_marks, MINUTE_CONFIGS
from strategy_lab_v2_replay import replay_v3_strategy_v2, utc

CLOCKS=("2m","3m","5m","10m","15m","30m","1h")

def day_metrics(result,costs,start,end):
    marks=list(reference_marks(result,costs))
    prior=[m for m in marks if m.at<=start]
    within=[m for m in marks if start<m.at<=end]
    if not within:
        return None
    # No invented overnight return: compare marked liquidation equity from
    # first observation if the exact UTC boundary is missing. Flag partials.
    initial=prior[-1] if prior else within[0]
    partial=initial.at!=start or within[-1].at!=end
    if initial.at!=start:
        initial=within[0]
    if within[-1].at<=initial.at:
        return None
    path=[initial]+[m for m in within if m.at>initial.at]
    gap=any(m.reset for m in path[1:])
    entries=sum(e.kind=="OPEN" and initial.at<=e.at<within[-1].at for e in result.events)
    exits=sum(m.completed_net is not None for m in path[1:])
    top=path[0].equity
    dd=0.
    for m in path:
        top=max(top,m.equity);dd=max(dd,top-m.equity)
    return dict(net=path[-1].equity-path[0].equity,entries=entries,
                completed=exits,drawdown=dd,minutes=len(path)-1,
                gap=gap,partial=partial,open_end=bool(path[-1].lots))

def run_day(*,bars,costs,strategy_key,timeframe,regime_timeframe,exit_timeframe,
            day,configs=MINUTE_CONFIGS):
    if timeframe not in CLOCKS:
        raise ValueError("unsupported minute-scale clock")
    start=datetime.combine(day,datetime.min.time(),tzinfo=timezone.utc)
    end=start+timedelta(days=1)
    bars=tuple(bars)
    if any(not start-timedelta(days=1)<=utc(b.bar_time)<end for b in bars):
        raise ValueError("unexpected source interval")
    if len(bars)<45:return []
    # A split's regime MACD requires at least 35 full candles. Two UTC days
    # are insufficient for 60m on many days; report absence, don't extrapolate.
    args=dict(bars=bars,costs=costs,strategy_key=strategy_key,timeframe=timeframe,
              regime_timeframe=regime_timeframe,exit_timeframe=exit_timeframe)
    cache={}
    reference=replay_v3_strategy_v2(**args,decision_cache=cache)
    base=day_metrics(reference,costs,start,end)
    if base is None:return []
    results=[]
    for i,cfg in enumerate(configs):
        _,filtered,trace=compare(**args,config=cfg,reference=reference,decision_cache=cache)
        score=day_metrics(filtered,costs,start,end)
        if score is None:continue
        daily=[m for m in trace if start<m.at<=end]
        if not daily:continue
        results.append(dict(day=str(day),strategy=strategy_key,signal=timeframe,
            regime=regime_timeframe,exit=exit_timeframe,candidate=i,
            **asdict(cfg),**score,base_net=base["net"],base_entries=base["entries"],
            base_drawdown=base["drawdown"],base_completed=base["completed"],
            gate_open_pct=100*sum(m.allowed for m in daily)/len(daily),
            delta=score["net"]-base["net"]))
    return results

def summarize(rows,*,minimum_participation=.20):
    """Report every candidate incl. zero-trade cases; no selection by holdout."""
    groups={}
    for r in rows:
        key=(r["strategy"],r["signal"],r["regime"],r["exit"],r["candidate"])
        groups.setdefault(key,[]).append(r)
    out=[]
    for key,group in groups.items():
        n=sum(r["entries"] for r in group)
        b=sum(r["base_entries"] for r in group)
        participation=n/b if b else None
        out.append(dict(strategy=key[0],signal=key[1],regime=key[2],exit=key[3],
            candidate=key[4],days=len(group),net=sum(r["net"] for r in group),
            base_net=sum(r["base_net"] for r in group),delta=sum(r["delta"] for r in group),
            entries=n,base_entries=b,participation=participation,
            eligible=bool(n and b and participation>=minimum_participation),
            positive_days=sum(r["net"]>0 for r in group),
            improved_days=sum(r["delta"]>0 for r in group),
            median_daily=median(r["net"] for r in group),
            worst_daily=min(r["net"] for r in group),
            worst_drawdown=max(r["drawdown"] for r in group),
            gaps=sum(r["gap"] for r in group),partial_days=sum(r["partial"] for r in group),
            open_end_days=sum(r["open_end"] for r in group)))
    return out
