from datetime import datetime,timedelta,timezone
from types import SimpleNamespace as S
import json
import pytest
import forward_filter_pair_v1 as p
import live_mirror_execution_v1 as m
from live_mirror_broker_v1 import MirrorQuote
from database import connect

T=datetime(2026,12,3,10,tzinfo=timezone.utc)
def row(clock,version="m",stop="STOP"):
    cfg=dict(strategy=dict(strategy_key="macd-stoch-v2-1",timeframe="2m",
        control_mode="Manuell",modifiers_json="[]",regime_timeframe="5m",
        exit_timeframe="2m"),boundary=dict(uic=4912,asset_type="CfdOnIndex",instrument_id=7),
        stop=dict(strategy_key="macd-stoch-v2-1",mode=stop),regime={},missing_sources=[])
    return dict(instance_id="i",mirror_id=version,observed_at=clock.isoformat(),
        config_json=json.dumps(cfg),market_name="Tech100",account_name="test",
        reference_json=json.dumps(dict(quote=dict(quote_at=clock.isoformat(),
            received_at=clock.isoformat(),bid=100,ask=102))))

def test_stop_only_blocks_filtered_lane_and_state_survives_reload(tmp_path,monkeypatch):
    path=str(tmp_path/"pair.db")
    clock=T+timedelta(seconds=1)
    monkeypatch.setattr(p,"mirror_snapshot",lambda **kw:[row(clock)])
    monkeypatch.setitem(m.SUPPORTED,"macd-stoch-v2-1",lambda **kw:
        S(target=S(amount=.01),action="OPEN",reason="synthetic"))
    assert p.run_filter_pair_cycle(db_path=path,now=clock)["instances"]["i"]=="PAIR_STARTED"
    initial=p._sessions(path)
    assert len(initial)==2 and len({s["pair_id"] for s in initial})==1
    clock=T+timedelta(minutes=2)
    monkeypatch.setattr(m,"_features",lambda *args:((),(),(S(closed_at=clock),S(closed_at=clock))))
    p.run_filter_pair_cycle(db_path=path,now=clock)
    by={s["lane"]:s for s in p._sessions(path)}
    assert by["REFERENCE"]["pending_json"] and not by["FILTERED"]["pending_json"]
    clock+=timedelta(seconds=5)
    q=MirrorQuote(clock,clock,100.,102.)
    monkeypatch.setattr(m,"_quotes",lambda *args:(q,))
    p.run_filter_pair_cycle(db_path=path,now=clock)
    # Re-read durable state as a newly started worker would.
    by={s["lane"]:s for s in p._sessions(path)}
    assert json.loads(by["REFERENCE"]["state_json"])["inventory"]==.01
    assert json.loads(by["FILTERED"]["state_json"])["inventory"]==0.
    assert by["REFERENCE"]["last_fill_at"]==clock.isoformat()
    monkeypatch.setattr(p,"_quotes",lambda *args:(q,))
    report=p.pair_snapshot(db_path=path,now=clock)[0]
    assert report["reference_netto"]==pytest.approx(-2)
    assert report["filtered_netto"]==0 and report["effekt_netto"]==pytest.approx(2)
    # Existing comparison ledger is never written by the new PAPER lane.
    with connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM pg_forward_filter_pair_event_v1").fetchone()[0]==2

def test_changed_configuration_starts_new_matched_epoch(tmp_path,monkeypatch):
    path=str(tmp_path/"pair.db")
    clock=T
    version="m"
    monkeypatch.setattr(p,"mirror_snapshot",lambda **kw:[row(clock,version)])
    p.run_filter_pair_cycle(db_path=path,now=clock)
    first={s["pair_id"] for s in p._sessions(path)}
    version="m2"
    clock+=timedelta(seconds=2)
    p.run_filter_pair_cycle(db_path=path,now=clock)
    second={s["pair_id"] for s in p._sessions(path)}
    assert first.isdisjoint(second) and len(second)==1
    with connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM pg_forward_filter_pair_session_v1 WHERE active=FALSE").fetchone()[0]==2

def test_reference_config_does_not_mutate_filter_or_strategy():
    cfg=json.loads(row(T)["config_json"])
    cfg["strategy"]["modifiers_json"]='["impulse-exit"]'
    ref=p.reference_config(cfg)
    assert cfg["stop"]["mode"]=="STOP" and ref["stop"]=={}
    assert cfg["strategy"]["modifiers_json"]!='[]' and ref["strategy"]["modifiers_json"]=='[]'
    assert ref["strategy"]["strategy_key"]==cfg["strategy"]["strategy_key"]


def test_stale_strategy_policy_uses_live_defaults_only_in_paper(tmp_path,monkeypatch):
    cfg=json.loads(row(T)["config_json"])
    cfg["stop"]["strategy_key"]="old-strategy"
    cfg["regime"]={"strategy_key":"old-strategy","mode":"LIVE"}
    normalized=p.paper_policy_config(cfg)
    assert normalized["stop"]=={} and normalized["regime"]=={}
    assert cfg["stop"]["mode"]=="STOP" and cfg["regime"]["mode"]=="LIVE"
    cfg["stop"]={"strategy_key":"macd-stoch-v2-1","mode":"invalid"}
    with pytest.raises(ValueError):
        p.paper_policy_config(cfg)
    cfg["stop"]={"strategy_key":"old-strategy","mode":"STOP"}
    rec=row(T)
    rec["config_json"]=json.dumps(cfg)
    monkeypatch.setattr(p,"mirror_snapshot",lambda **kw:[rec])
    assert p.run_filter_pair_cycle(db_path=str(tmp_path/"p.db"),now=T)["instances"]["i"]=="PAIR_STARTED"


def test_phase_closed_keeps_reference_trading_and_exits_exempt(tmp_path,monkeypatch):
    from phase_resonance_forward_v1 import save_phase_setting,load_phase_setting,phase_allows
    from phase_resonance_gate_v01 import GateConfig
    path=str(tmp_path/"phase.db")
    clock=T+timedelta(seconds=1)
    key="macd-stoch-v2-1"
    setting=GateConfig(mode="CLOSED")
    save_phase_setting("i",key,True,setting,db_path=path,now=clock)
    assert load_phase_setting("i",key,db_path=path)==(True,setting)
    monkeypatch.setattr(p,"mirror_snapshot",lambda **kw:[row(clock,stop="GO")])
    monkeypatch.setitem(m.SUPPORTED,key,lambda **kw:S(target=S(amount=.01),action="OPEN",reason="test"))
    assert p.run_filter_pair_cycle(db_path=path,now=clock)["instances"]["i"]=="PAIR_STARTED"
    clock=T+timedelta(minutes=2)
    monkeypatch.setattr(m,"_features",lambda *args:((),(),(S(closed_at=clock),S(closed_at=clock))))
    monkeypatch.setattr(p,"_quotes",lambda *args:(MirrorQuote(clock,clock,100.,102.),))
    p.run_filter_pair_cycle(db_path=path,now=clock)
    by={s["lane"]:s for s in p._sessions(path)}
    assert by["REFERENCE"]["pending_json"] and not by["FILTERED"]["pending_json"]
    assert ":phase:" in by["REFERENCE"]["model"]
    clock+=timedelta(seconds=5)
    monkeypatch.setattr(m,"_quotes",lambda *args:(MirrorQuote(clock,clock,100.,102.),))
    p.run_filter_pair_cycle(db_path=path,now=clock)
    by={s["lane"]:s for s in p._sessions(path)}
    assert json.loads(by["REFERENCE"]["state_json"])["inventory"]==.01
    assert json.loads(by["FILTERED"]["state_json"])["inventory"]==0.
    assert p.pair_snapshot(db_path=path,now=clock)[0]["phase_status"]=="MANUAL_CLOSED"
    assert phase_allows(None,setting,clock,.02,.01)
    assert not phase_allows(None,setting,clock,0,.01)

def test_phase_settings_change_new_epoch_and_no_live_writes(tmp_path,monkeypatch):
    from phase_resonance_forward_v1 import save_phase_setting
    from phase_resonance_gate_v01 import GateConfig
    path=str(tmp_path/"phase.db")
    clock=T
    monkeypatch.setattr(p,"mirror_snapshot",lambda **kw:[row(clock)])
    p.run_filter_pair_cycle(db_path=path,now=clock)
    first={s["pair_id"] for s in p._sessions(path)}
    save_phase_setting("i","macd-stoch-v2-1",True,GateConfig(mode="AUTO"),db_path=path)
    clock+=timedelta(seconds=2)
    p.run_filter_pair_cycle(db_path=path,now=clock)
    assert first.isdisjoint({s["pair_id"] for s in p._sessions(path)})
    with connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM pg_forward_filter_pair_session_v1 WHERE active=FALSE").fetchone()[0]==2
