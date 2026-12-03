from datetime import datetime,timedelta,timezone
from types import SimpleNamespace as S
from math import sin
import pytest
from autotrader_v3_regime_gate_v1 import RegimePolicyV1
from phase_resonance_gate_v01 import GateConfig
from strategy_lab_v2_replay import ReplayCostsV2,_segments,MAX_FILTER_EFFECT_BARS
from v3_historical_filter_replay_v1 import regime_gate,compare_v3_filter

T=datetime(2026,12,1,tzinfo=timezone.utc)
def bars(n):
    return tuple(S(bar_time=T+timedelta(minutes=i),close=100+i*.1,
        open=100+i*.1,high=101+i*.1,low=99+i*.1,volume=1.,market_name="Tech100",
        instrument_id=7) for i in range(n))
def test_regime_gate_is_causal_and_exits_exempt():
    history=bars(80)
    p=RegimePolicyV1("i","macd-stoch-v2-1",mode="OFF",
                     allowed_states=("BULL",),trend_only=True,block_unknown=True)
    gate=regime_gate(history,p)
    assert not gate(T+timedelta(minutes=20),0,1)
    assert gate(T+timedelta(minutes=61),0,1)
    assert not gate(T+timedelta(minutes=61),0,-1)
    assert gate(T+timedelta(minutes=61),-2,-1)
    assert gate(T+timedelta(minutes=61),1,-1)
def test_extended_bound_is_opt_in():
    history=bars(3001)
    with pytest.raises(ValueError): _segments(history)
    assert len(_segments(history,max_bars=MAX_FILTER_EFFECT_BARS)[0])==3001
def test_independent_stop_and_manual_phase_match():
    history=bars(150)
    args=dict(bars=history,costs=ReplayCostsV2(1,4,0,0,lot_step=1,max_lots=10,
        starting_nav_nok=1e6),strategy_key="macd-stoch-v2-1",timeframe="1m",
        regime_timeframe="5m",exit_timeframe="2m",start=T,end=T+timedelta(minutes=150))
    _,ref,stop,_=compare_v3_filter(**args,kind="STOP")
    assert stop.trades==0
    _,plain,opened,_=compare_v3_filter(**args,kind="PHASE",phase=GateConfig(mode="OPEN"))
    assert plain==ref and opened==ref
    with pytest.raises(ValueError): compare_v3_filter(**{**args,"end":T+timedelta(minutes=100)},kind="STOP")
