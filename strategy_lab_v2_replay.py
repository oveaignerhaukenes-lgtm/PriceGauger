"""Strategy Lab v2: an isolated, causal replay of genuine pure V3 strategy rules.

This module NEVER calls the stateful V3 closed-bar driver or production SQL.
It consumes exact subscribed Saxo 1m OHLC, computes closed-bar MACD from
contiguous segments, fills a prior-bar target only on NEXT 1m open, and
charges explicit research-cost assumptions. This is PAPER, not Saxo fills.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime,timedelta,timezone
from math import isfinite
from typing import Sequence
from collections import defaultdict

from autotrader_v3_registry_v1 import STRATEGIES_V3,TIMEFRAMES_V3
from autotrader_v3_domain import TargetInventoryV3
from autotrader_mtf_entry_shadow_v2 import macd_observations_v2
from trading_desk import ChartBar
from autotrader_v3_macd_flip_v1 import macd_flip_target_v3
from autotrader_v3_macd_histogram_v1 import MacdHistogramConfigV3,macd_histogram_target_v3
from autotrader_v3_macd_trailing_v1 import MacdTrailingConfigV3,macd_trailing_target_v3
from autotrader_v3_macd_histogram_flip_build_v1 import macd_histogram_flip_build_target_v3
from autotrader_v3_macd_histogram_peak_flip_v1 import (
    HistogramPeakStateV3,histogram_peak_flip_transition_v3,
)
from autotrader_v3_macd_stoch_v1 import macd_stoch_target_v3
from autotrader_v3_macd_stoch_v2 import macd_stoch_v2_target_v3
from autotrader_v3_classic_direction_v1 import (CLASSIC_DIRECTION_KEYS, LONG_CLASSIC_KEY, SHORT_CLASSIC_KEY, classic_long_target_v3, classic_short_target_v3)
from autotrader_v3_macd_stoch_v21 import macd_stoch_v21_target_v3
from autotrader_v3_macd_stoch_v21_split_v1 import (
    LONG_KEY_V3, SHORT_KEY_V3, SPLIT_KEYS_V3,
    long_flat_target_v3, short_flat_target_v3,
)
from autotrader_v3_macd_stoch_v21_split_v2 import (
    LONG_KEY_V2,SHORT_KEY_V2,
    long_flat_target_v2,short_flat_target_v2,
)
from autotrader_v3_macd_stoch_v21_split_v3 import (
    LONG_KEY_V3_PRICE_HIST, SHORT_KEY_V3_PRICE_HIST, ALL_SPLIT_KEYS_V3,
    long_flat_target_v3_price_hist, short_flat_target_v3_price_hist,
)
from autotrader_v3_macd_stoch_v22_flip import macd_stoch_v22_flip_target_v3
from autotrader_v3_macd_stoch_rhythm_build_v1 import macd_stoch_rhythm_build_target_v3
from autotrader_v3_precross_price_v1 import precross_price_target_v3,histogram_price_target_v3
from autotrader_v3_vwap_regime_histogram_v1 import vwap_regime_histogram_target_v3
from autotrader_v3_macd_regime_histogram_v1 import macd_regime_histogram_target_v3
from autotrader_v3_aen2_sticky_regime_v1 import aen2_sticky_regime_target_v3
from autotrader_v3_aen21_sticky_fast_exit_v1 import aen21_sticky_fast_exit_target_v3
from autotrader_v3_pricetrend_v1 import (
    pricetrend_target_v1,sma_9_21_baseline_target_v1,
)
from autotrader_v3_rhythm_trend_v1 import rhythm_trend_target_v3
from autotrader_v3_fractal_rhythm_variants_v1 import (
    rhythm_build_fractal_target_v3,rhythm_trend_fractal_target_v3,
)

PURE_V3={
    "pricetrend-1":pricetrend_target_v1,
    "sma-9-21-baseline":sma_9_21_baseline_target_v1,
    "macd-flip":macd_flip_target_v3,
    "macd":macd_trailing_target_v3,
    "macd-histogram":macd_histogram_target_v3,
    "macd-histogram-flip-build":macd_histogram_flip_build_target_v3,
    "macd-histogram-peak-flip":histogram_peak_flip_transition_v3,
    "macd-stoch-v1":macd_stoch_target_v3,
    "macd-stoch-v2":macd_stoch_v2_target_v3,
    "macd-stoch-v2-1":macd_stoch_v21_target_v3,
    LONG_CLASSIC_KEY:classic_long_target_v3,
    SHORT_CLASSIC_KEY:classic_short_target_v3,
    LONG_KEY_V3:long_flat_target_v3,
    SHORT_KEY_V3:short_flat_target_v3,
    LONG_KEY_V2:long_flat_target_v2,
    SHORT_KEY_V2:short_flat_target_v2,
    LONG_KEY_V3_PRICE_HIST:long_flat_target_v3_price_hist,
    SHORT_KEY_V3_PRICE_HIST:short_flat_target_v3_price_hist,
    "macd-stoch-v2-2-flip":macd_stoch_v22_flip_target_v3,
    "macd-stoch-rhythm-build":macd_stoch_rhythm_build_target_v3,
    "precross-price-1m-macd2m":precross_price_target_v3,
    "histogram-price-1m-macd2m":histogram_price_target_v3,
    "vwap-regime-histogram":vwap_regime_histogram_target_v3,
    "macd-regime-histogram":macd_regime_histogram_target_v3,
    "aen2-sticky-regime":aen2_sticky_regime_target_v3,
    "aen21-sticky-fast-exit":aen21_sticky_fast_exit_target_v3,
    "rhythm-trend-1":rhythm_trend_target_v3,
    "rhythm-build-fractal":rhythm_build_fractal_target_v3,
    "rhythm-trend-fractal":rhythm_trend_fractal_target_v3,
}
PRECROSS=frozenset(("precross-price-1m-macd2m","histogram-price-1m-macd2m"))
REGIME=frozenset(("macd-regime-histogram","aen2-sticky-regime",
                  "aen21-sticky-fast-exit","rhythm-trend-1","rhythm-trend-fractal"))
SOURCE_ONLY=frozenset(("vwap-regime-histogram",
    "pricetrend-1","sma-9-21-baseline"))
FRACTAL_BUILD=frozenset(("rhythm-build-fractal",))
MICRO_TIMING=PRECROSS|FRACTAL_BUILD|frozenset((
    "macd-stoch-rhythm-build","rhythm-trend-1","rhythm-trend-fractal"))
STOCH=frozenset(("macd-stoch-v1","macd-stoch-v2",
                 "macd-stoch-v2-1","macd-stoch-v2-2-flip","macd-stoch-rhythm-build")) | ALL_SPLIT_KEYS_V3 | CLASSIC_DIRECTION_KEYS
TRAILING=frozenset(("macd-flip","macd","macd-stoch-v1","macd-stoch-v2",
                    "macd-stoch-v2-1","macd-stoch-v2-2-flip","macd-stoch-rhythm-build","rhythm-build-fractal")) | ALL_SPLIT_KEYS_V3 | CLASSIC_DIRECTION_KEYS
PERIODS={"1m":1,"2m":2,"3m":3,"5m":5,"10m":10,"15m":15,"30m":30,"1h":60}
MIN_HISTORY=45
MAX_BARS=3000
MAX_FILTER_EFFECT_BARS=11520


def utc(raw)->datetime:
    val=raw if isinstance(raw,datetime) else datetime.fromisoformat(str(raw).replace("Z","+00:00"))
    if val.tzinfo is None:
        raise ValueError("replay requires timestamp with timezone")
    return val.astimezone(timezone.utc)


def strategy_family_v2(key:str)->str:
    k=str(key)
    if k.startswith("aen-") or k.startswith("aen2") or k.startswith("aen21"):
        return "AEn / adaptive"
    if "sma-9-21" in k or "pricetrend" in k:
        return "Pris / trend (Tech100)"
    if "precross" in k or "price" in k or "fraktal" in k:
        return "Pris / fraktal"
    if "stoch" in k or "rhythm" in k:
        return "Stochastic / rytme"
    if "histogram" in k or "regime" in k:
        return "MACD histogram / regime"
    if "macd" in k:
        return "MACD basis"
    return "Andre / forskningsstrategier"


def strategy_catalog_v2()->dict[str,tuple]:
    result=defaultdict(list)
    for entry in STRATEGIES_V3:
        result[strategy_family_v2(entry.key)].append({
            "key":entry.key,"name":entry.label,"description":entry.description,
            "replay_ready":entry.key in PURE_V3,
            "runtime_ready":entry.runtime_ready,
            "ai_capable":False,  # AI manager is an external overlay, not an LLM strategy.
        })
    return {key:tuple(result[key]) for key in sorted(result)}


@dataclass(frozen=True,slots=True)
class ReplayCostsV2:
    """Research inputs; never represent as archived broker costs."""
    point_value_nok:float
    spread_bps:float
    variable_fee_bps:float
    fixed_fee_nok:float
    lot_step:float=.01
    max_lots:float=.03
    starting_nav_nok:float=10000.
    source:str="MANUAL_SCENARIO"

    def __post_init__(self):
        for name in ("point_value_nok","lot_step","max_lots","starting_nav_nok"):
            v=float(getattr(self,name))
            if not isfinite(v) or v<=0:raise ValueError(f"{name} must be positive")
        for name in ("spread_bps","variable_fee_bps","fixed_fee_nok"):
            v=float(getattr(self,name))
            if not isfinite(v) or v<0:raise ValueError(f"{name} must be nonnegative")
        if self.max_lots<self.lot_step:
            raise ValueError("max_lots < lot_step")


@dataclass(frozen=True,slots=True)
class ReplayEventV2:
    at:datetime
    strategy:str
    kind:str
    prior_lots:float
    after_lots:float
    price:float
    cost_nok:float
    reason:str


@dataclass(frozen=True,slots=True)
class ReplayPointV2:
    at:datetime
    price:float
    nav_nok:float
    lots:float
    macd_hist:float|None
    signal:str


@dataclass(frozen=True,slots=True)
class ReplayResultV2:
    strategy:str
    points:tuple[ReplayPointV2,...]
    events:tuple[ReplayEventV2,...]
    total_cost_nok:float
    trades:int
    drawdown_pct:float
    net_return_pct:float
    skipped_gaps:int
    cost_source:str


def _segments(bars, *, max_bars=MAX_BARS):
    """Reject duplicate and malformed source data; gaps reset indicator state."""
    ordered=sorted(bars,key=lambda b:utc(b.bar_time))
    if len(ordered)>max_bars:
        raise ValueError(f"replay limited to {max_bars} historical 1m bars")
    result=[]; segment=[];prev=None
    for bar in ordered:
        t=utc(bar.bar_time)
        values=(float(bar.open),float(bar.high),float(bar.low),float(bar.close))
        if (t.second or t.microsecond or not all(isfinite(x) and x>0 for x in values)
            or values[2]>min(values[0],values[3])
            or values[1]<max(values[0],values[3])):
            raise ValueError("invalid canonical OHLC source")
        if prev and t<=prev:raise ValueError("duplicate/out-of-order canonical 1m time")
        if prev and t-prev!=timedelta(minutes=1):
            if segment:result.append(tuple(segment))
            segment=[]
        segment.append(bar);prev=t
    if segment:result.append(tuple(segment))
    return tuple(result)


def _complete_candles(segment,minutes,market):
    buckets=defaultdict(list)
    for b in segment:
        start=utc(b.bar_time)
        epoch=int(start.timestamp())
        aligned=datetime.fromtimestamp(epoch-epoch%(60*minutes),tz=timezone.utc)
        buckets[aligned].append(b)
    out=[]
    for start in sorted(buckets):
        group=buckets[start]
        if len(group)!=minutes or utc(group[0].bar_time)!=start:
            continue
        if utc(group[-1].bar_time)!=start+timedelta(minutes=minutes-1):
            continue
        out.append(ChartBar(
            market=market,bar_time=start,open=float(group[0].open),
            high=max(float(x.high) for x in group),
            low=min(float(x.low) for x in group),
            close=float(group[-1].close),
            volume=(sum(float(x.volume) for x in group)
                    if all(x.volume is not None for x in group) else None),
        ))
    return tuple(out)


def _call_strategy(key,target,obs,prev,bars,source,peak_state,config,market,regime_minutes=30,exit_minutes=2):
    func=PURE_V3[key]
    args=dict(current_target=TargetInventoryV3(target),observation=obs,
              previous_observation=prev,config=config)
    if key=="macd-histogram-peak-flip":
        result=func(**args,state=peak_state)
        return result.decision,result.state
    if key in PRECROSS:
        args.update(bars=bars,source_bars=source,market_name=market)
    elif key in ALL_SPLIT_KEYS_V3:
        args.update(bars=bars,source_bars=source,market_name=market,
                    regime_timeframe_minutes=regime_minutes,
                    exit_timeframe_minutes=exit_minutes)
    elif key in STOCH:
        args["bars"]=bars
    elif key in REGIME:
        args.update(source_bars=source,regime_timeframe_minutes=15,
                    market_name=market)
        if key.startswith("rhythm-trend"):
            args["bars"]=bars
    elif key in SOURCE_ONLY:
        args["source_bars"]=source
        if key in ("pricetrend-1","sma-9-21-baseline"):
            args["market_name"]=market
    elif key in FRACTAL_BUILD:
        args.update(bars=bars,source_bars=source)
    return func(**args),peak_state


def replay_v3_strategy_v2(*,strategy_key:str,bars:Sequence,costs:ReplayCostsV2,
                          timeframe:str="2m",regime_timeframe:str="30m",
                          exit_timeframe:str="2m",entry_gate=None,decision_cache=None,
                          max_bars:int=MAX_BARS,classic_research_decider=None)->ReplayResultV2:
    """Full replay, no SQL. An order from candle T fills at T+1m OPEN only.

    A reversal first closes at the next open. Re-entry cannot fill before a
    subsequent observed minute. If a canonical gap occurs, positions are
    flattened at the last verified close with explicit cost, and pending
    intent is cancelled (no fictitious cross-gap profit).
    """
    if classic_research_decider is not None and (strategy_key != 'macd-stoch-v2-1' or decision_cache is not None):
        raise ValueError('classic research override only supports isolated Classic replay')
    if strategy_key in ALL_SPLIT_KEYS_V3 and (regime_timeframe not in PERIODS or exit_timeframe not in PERIODS):
        raise ValueError("Unsupported split V2.1 regime or exit period")
    if strategy_key not in PURE_V3:
        raise ValueError(f"Strategy not yet replay-ready: {strategy_key}")
    if timeframe not in PERIODS:
        raise ValueError("unsupported signal timeframe")
    if strategy_key in {"pricetrend-1","sma-9-21-baseline"} and timeframe!="2m":
        raise ValueError("PriceTrend and SMA baseline require complete 2m signals")
    if strategy_key in MICRO_TIMING and timeframe!="1m":
        raise ValueError("Price, rhythm and fractal microstructure strategies require 1m signal")
    if decision_cache is not None:
        # Cache only pure one-sided V3 decisions, within this exact replay context.
        # Previous observations and price evidence are deterministic per cutoff.
        if strategy_key not in (LONG_KEY_V3_PRICE_HIST, SHORT_KEY_V3_PRICE_HIST):
            raise ValueError("decision cache only supports pure price-hist V3")
        identity=(strategy_key,timeframe,regime_timeframe,exit_timeframe,costs)
        if "_context" not in decision_cache:
            decision_cache["_context"]=(bars,identity)
        elif decision_cache["_context"][0] is not bars or decision_cache["_context"][1]!=identity:
            raise ValueError("decision cache context mismatch")
    if type(max_bars) is not int or not 1<=max_bars<=MAX_FILTER_EFFECT_BARS:
        raise ValueError("invalid bounded replay size")
    segments=_segments(bars,max_bars=max_bars)
    if sum(len(x) for x in segments)<MIN_HISTORY:
        raise ValueError("Not enough real 1m candles for technical warmup")
    nav=float(costs.starting_nav_nok)
    position=0.;peak=nav;dd=0.;spent=0.;trades=0;gaps=0
    events=[];points=[]
    market=str(segments[0][0].market_name)
    max_lots=float(costs.max_lots)
    config=(MacdTrailingConfigV3(tranche=costs.lot_step,max_inventory=max_lots)
            if strategy_key in TRAILING else
            MacdHistogramConfigV3(tranche=costs.lot_step,max_inventory=max_lots))
    all_source = tuple(bar for segment in segments for bar in segment)
    for index,segment in enumerate(segments):
        if index and position:
            prev_close=float(segments[index-1][-1].close)
            charge=abs(position)*prev_close*costs.point_value_nok*(
                costs.spread_bps/20000+costs.variable_fee_bps/10000
            )+costs.fixed_fee_nok
            nav-=charge;spent+=charge;trades+=1
            events.append(ReplayEventV2(
                utc(segments[index-1][-1].bar_time)+timedelta(minutes=1),
                strategy_key,"GAP_FLAT",position,0.,prev_close,charge,
                "Discontinuity in real 1m bars; flatten at last known close",
            ))
            position=0.
        if index:gaps+=1
        tf=PERIODS[timeframe]
        macd_tf=2 if strategy_key in PRECROSS else tf
        chart=_complete_candles(segment,macd_tf,market)
        observations=macd_observations_v2(chart,timeframe_minutes=macd_tf) if len(chart)>=34 else ()
        by_end={utc(x.closed_at):x for x in observations}
        signal_chart=_complete_candles(segment,tf,market) if tf!=macd_tf else chart
        signal_by_end={utc(x.bar_time)+timedelta(minutes=tf):j
                       for j,x in enumerate(signal_chart)}
        previous_obs=None;pending=None
        most_recent=None
        target=0.;peak_state=HistogramPeakStateV3()
        last_close=None
        for ix,bar in enumerate(segment):
            opened=utc(bar.bar_time); closed=opened+timedelta(minutes=1)
            op=float(bar.open);cl=float(bar.close)
            if last_close is not None:
                nav+=position*(op-last_close)*costs.point_value_nok
            # Process a prior CLOSE-bar request only now at the NEXT observed OPEN.
            if pending is not None:
                wanted=float(pending[0])
                wanted=round(max(-max_lots,min(max_lots,wanted))/costs.lot_step)*costs.lot_step
                wanted=round(wanted,10)
                # Never net-cross opposite sides at a single fake fill.
                if wanted*position<0:
                    actual_next=0.
                else:
                    actual_next=wanted
                if abs(actual_next-position)>1e-9:
                    delta=abs(actual_next-position)
                    charge=delta*op*costs.point_value_nok*(
                        costs.spread_bps/20000+costs.variable_fee_bps/10000
                    )+costs.fixed_fee_nok
                    before=position
                    nav-=charge;spent+=charge;trades+=1
                    position=actual_next
                    events.append(ReplayEventV2(
                        opened,strategy_key,
                        "CLOSE" if not position else "OPEN" if not before
                        else "ADD" if abs(position)>abs(before) else "REDUCE",
                        before,position,op,charge,str(pending[1])[:500],
                    ))
                    if wanted*before<0:
                        # Subsequent leg of a flat-first reversal waits again.
                        pending=(wanted,pending[1])
                    else:pending=None
                else:pending=None
            nav+=position*(cl-op)*costs.point_value_nok
            if nav<0:
                raise ValueError("paper NAV exhausted; exposure/capital unrealistic")
            last_close=cl
            if closed in by_end:
                most_recent=by_end[closed]
            sig="WARMUP"
            if classic_research_decider is not None:
                # PAPER only. A research profile sees the actual independent
                # inventory and the completed minute, never the next open.
                proposed=classic_research_decider(closed,position)
                if proposed is not None:
                    wanted,sig,reason=proposed
                    if not isfinite(wanted):
                        raise ValueError("invalid research target")
                    target=round(max(-max_lots,min(max_lots,wanted))/costs.lot_step)*costs.lot_step
                    if target*position<0:
                        target=0.
                    if (entry_gate is not None and abs(target)>abs(position)+1e-9
                            and not entry_gate(closed,position,target)):
                        target=position
                        sig="PHASE_GATE_VETO"
                    pending=(target,reason) if abs(target-position)>1e-9 else None
            elif most_recent and (closed in signal_by_end):
                obs=most_recent if strategy_key in PRECROSS else by_end.get(closed)
                if obs is not None:
                    end_i=signal_by_end[closed]+1
                    visible=signal_chart[max(0,end_i-130):end_i]
                    # 15m macro MACD requires > 35*15 observed minutes to warm up.
                    # A 650m as-of window is bounded but preserves its context.
                    source=(all_source if strategy_key in ALL_SPLIT_KEYS_V3
                            else segment[max(0,ix-650):ix+1])
                    # Price strategies check last 5 contiguous source bars,
                    # and the only 2m observation available at this minute.
                    args_bars=(tuple(segment[max(0,ix-130):ix+1])
                               if strategy_key in MICRO_TIMING else visible)
                    cache_key=(closed,target)
                    if decision_cache is not None and cache_key in decision_cache:
                        decision=decision_cache[cache_key]
                    else:
                        decision,peak_state=_call_strategy(
                            strategy_key,target,obs,previous_obs,args_bars,source,
                            peak_state,config,market,
                            regime_minutes=PERIODS[regime_timeframe],
                            exit_minutes=PERIODS[exit_timeframe])
                        if decision_cache is not None:
                            decision_cache[cache_key]=decision
                    target=max(-max_lots,min(max_lots,float(decision.target.amount)))
                    sig=str(decision.action)
                    reason=decision.reason
                    # Research-only optional entry gate; never intercept exits.
                    # Restore the target to executed inventory on a denied expansion,
                    # so later decisions cannot accumulate phantom exposure.
                    if (entry_gate is not None and abs(target)>abs(position)+1e-9
                            and not target*position<0
                            and not entry_gate(closed, position, target)):
                        target=position
                        sig="PHASE_GATE_VETO"
                        reason="PAPER entry gate: " + str(reason)
                    if abs(target-position)>1e-9:
                        pending=(target,reason)
                    else:pending=None
                    previous_obs=obs
            peak=max(peak,nav)
            dd=max(dd,(peak-nav)/peak*100)
            points.append(ReplayPointV2(
                closed,cl,nav,position,
                float(most_recent.spread) if most_recent else None,sig,
            ))
        # Don't carry a pending order or indicators across a data gap.
    return ReplayResultV2(strategy_key,tuple(points),tuple(events),spent,
                          trades,dd,100*(nav/costs.starting_nav_nok-1),
                          gaps,costs.source)


__all__=["ReplayCostsV2","ReplayEventV2","ReplayPointV2","ReplayResultV2",
         "PURE_V3","strategy_catalog_v2","strategy_family_v2",
         "replay_v3_strategy_v2"]
