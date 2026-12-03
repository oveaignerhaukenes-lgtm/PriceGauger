from datetime import datetime,timedelta,timezone
from types import SimpleNamespace as S
import pytest
import live_mirror_execution_v1 as mirror
import v3_impulse_history_v1 as h

T=datetime(2026,12,3,10,tzinfo=timezone.utc)
END=T+timedelta(minutes=4)
def inputs():
    bars=tuple(S(bar_time=(T+timedelta(minutes=i)).isoformat(),instrument_id=7,
        market_name="Tech100",close=100.) for i in range(-60,4))
    rows=[]
    for i in range(-300,241):
        at=T+timedelta(seconds=i)
        mid=100. if i<110 else 98.
        rows.append(dict(quote_at=at,received_at=at,bid=mid-.01,ask=mid+.01))
    cfg=dict(strategy=dict(strategy_key="macd-stoch-v2-1",timeframe="1m",
        control_mode="Manuell",modifiers_json="[]",regime_timeframe="5m",exit_timeframe="2m"),
        boundary=dict(instrument_id=7,uic=4912,asset_type="CfdOnIndex"),missing_sources=[])
    return dict(bars=bars,quote_rows=rows,cfg=cfg,start=T,end=END,terms=h.archive_terms())
@pytest.mark.parametrize("version",["V1","V2"])
def test_archived_impulse_uses_actual_bbo_and_independent_inventory(monkeypatch,version):
    def features(source,*,market,tf):
        at=h._stamp(source[-1].bar_time)+timedelta(minutes=1)
        return source,(),(S(closed_at=at),S(closed_at=at))
    monkeypatch.setattr(h,"features_from_source",features)
    monkeypatch.setitem(mirror.SUPPORTED,"macd-stoch-v2-1",
        lambda **kw:S(target=S(amount=.01),action="OPEN",reason="synthetic"))
    x=h.replay_impulse_history(**inputs(),version=version)
    a,b=x.rows
    assert a["fills"]==1 and a["impulse_exit_fills"]==0
    assert b["impulse_exit_fills"]>=1
    assert a["utført_spread_slippage_estimat"]==pytest.approx(.01)
    assert a["netto"]==pytest.approx(-2.02)
    assert x.last_mark==END and x.observed_cycles==x.total_cycles
    assert x.quote_count==241

def test_future_quotes_and_wrong_instrument_rejected():
    args=inputs()
    args["quote_rows"].append(dict(quote_at=END,received_at=END+timedelta(seconds=1),bid=100.,ask=101.))
    with pytest.raises(ValueError,match="future quote"):h.replay_impulse_history(**args)
    args=inputs();args["bars"][0].instrument_id=8
    with pytest.raises(ValueError,match="wrong instrument"):h.replay_impulse_history(**args)

def test_missing_bbo_not_counted_as_full_period(monkeypatch):
    args=inputs()
    args["quote_rows"]=[r for r in args["quote_rows"] if r["received_at"]<=T+timedelta(minutes=2)]
    monkeypatch.setattr(h,"features_from_source",lambda source,**kw:(source,(),()))
    x=h.replay_impulse_history(**args)
    assert x.last_mark<END and x.observed_cycles<x.total_cycles
    assert x.rows[0]["fills"]==0


def test_paper_split_hour_clock_is_sixty_minutes(monkeypatch):
    from live_mirror_broker_v1 import MirrorAccount
    from autotrader_v3_macd_stoch_v21_split_v3 import LONG_KEY_V3_PRICE_HIST
    cfg=inputs()["cfg"]
    cfg["strategy"].update(strategy_key=LONG_KEY_V3_PRICE_HIST,regime_timeframe="1h",exit_timeframe="1h")
    def strategy(**kw):
        assert kw["regime_timeframe_minutes"]==60 and kw["exit_timeframe_minutes"]==60
        return S(target=S(amount=0.),action="HOLD",reason="test")
    monkeypatch.setitem(mirror.SUPPORTED,LONG_KEY_V3_PRICE_HIST,strategy)
    mirror.decide_target(cfg,MirrorAccount(100.),(),(),(object(),object()),now=T,
                         terms=h.archive_terms(),market="Tech100")
