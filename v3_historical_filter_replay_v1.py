"""Isolated V3 historical filter scenarios on common canonical 1m OHLC.

Uses current strategy clocks and causal external regime/phase entry gates.
STOP and regime scenarios are held constant over the requested history;
not a reconstruction of past LIVE settings. No Saxo or LIVE state writes.
Second-scale protective exits cannot be reconstructed from minute OHLC.
"""
from bisect import bisect_right
from dataclasses import replace
from datetime import timedelta
from autotrader_v3_regime_gate_v1 import classify_regime_v1, decide_regime_entry_v1
from phase_resonance_gate_v01 import gate_trace, reference_marks, expansion_allowed
from strategy_lab_v2_replay import (PURE_V3, MAX_FILTER_EFFECT_BARS, utc,
                                    replay_v3_strategy_v2)
from historical_filter_effect_v1 import historical_effect

def regime_gate(bars,policy):
    ordered=tuple(sorted(bars,key=lambda b:utc(b.bar_time)))
    closes=tuple(utc(b.bar_time)+timedelta(minutes=1) for b in ordered)
    # Force the selected rule hypothetically, even if currently OFF/SHADOW.
    scenario=replace(policy,mode="LIVE")
    states={}
    def allow(at,position,target):
        if abs(target)<=abs(position)+1e-9 or target*position<0:
            return True
        if at not in states:
            i=bisect_right(closes,at)
            states[at]=classify_regime_v1(ordered[max(0,i-61):i],now=at)[0]
        return decide_regime_entry_v1(scenario,state=states[at],
            direction="LONG" if target>0 else "SHORT").allow_new_exposure
    return allow

def compare_v3_filter(*,bars,costs,strategy_key,timeframe,regime_timeframe,
                      exit_timeframe,start,end,kind,policy=None,phase=None):
    if strategy_key not in PURE_V3:
        raise ValueError("unsupported minute strategy")
    if kind not in ("REGIME","STOP","PHASE"):
        raise ValueError("unsupported filter")
    if kind=="REGIME" and policy is None or kind=="PHASE" and phase is None:
        raise ValueError("missing filter settings")
    bars=tuple(bars)
    if any(utc(b.bar_time)+timedelta(minutes=1)>end for b in bars):
        raise ValueError("forming/future bar")
    args=dict(bars=bars,costs=costs,strategy_key=strategy_key,timeframe=timeframe,
              regime_timeframe=regime_timeframe,exit_timeframe=exit_timeframe,
              max_bars=MAX_FILTER_EFFECT_BARS)
    reference=replay_v3_strategy_v2(**args)
    trace=()
    if kind=="REGIME":
        gate=regime_gate(bars,policy)
    elif kind=="STOP":
        gate=lambda at,p,t: False
    else:
        trace=gate_trace(reference_marks(reference,costs),phase)
        by_time={m.at:m for m in trace}
        gate=lambda at,p,t: expansion_allowed(by_time,at,p,t,
            require_reference_flat=(phase.mode=="AUTO" and phase.require_reference_flat))
    filtered=replay_v3_strategy_v2(**args,entry_gate=gate)
    return historical_effect(reference,filtered,start=start,end=end),reference,filtered,trace
