import threading

import pytest

import live_sim_lab_worker_v1 as lab
import paper_stream_control_v1 as control


TOKEN = "a-valid-long-test-operator-token-1234"


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    import database
    monkeypatch.setattr(database, "database_url", lambda: None)
    monkeypatch.setenv("PRICEGAUGER_STREAM_CONTROL_TOKEN", TOKEN)
    monkeypatch.delenv("PRICEGAUGER_PAPER_DEFAULT_OFF", raising=False)
    for item in control.PAPER_STREAMS:
        if item.environment_opt_in:
            monkeypatch.delenv(item.environment_opt_in, raising=False)


def test_operator_switch_persists_with_no_live_keys(tmp_path):
    db = tmp_path / "paper.db"
    with pytest.raises(PermissionError):
        control.save_paper_stream_override("hyper", False, token="wrong", db_path=db)
    assert not db.exists()
    for key in ("saxo", "orders", "risk_control", "context"):
        with pytest.raises(ValueError):
            control.save_paper_stream_override(key, False, token=TOKEN, db_path=db)
    control.save_paper_stream_override("hyper", False, token=TOKEN, db_path=db)
    gate = control.PaperStreamGate(db)
    assert not gate("hyper")
    assert gate("mirror")
    assert not gate("ai_technical")
    assert not control.load_paper_stream_overrides(db)["hyper"][0]


def test_default_off_profile_allows_selected_jobs_without_removing_env_optin(tmp_path, monkeypatch):
    db = tmp_path / "paper.db"
    monkeypatch.setenv("PRICEGAUGER_PAPER_DEFAULT_OFF", "1")
    now = [0.0]
    gate = control.PaperStreamGate(db, clock=lambda: now[0])
    assert not any(gate(item.key) for item in control.PAPER_STREAMS)
    control.save_paper_stream_override("hyper", True, token=TOKEN, db_path=db)
    control.save_paper_stream_override("ai_technical", True, token=TOKEN, db_path=db)
    assert not gate("hyper")
    now[0] += 15
    assert gate("hyper")
    assert not gate("ai_technical")
    assert not gate("lab")
    monkeypatch.setenv("PRICEGAUGER_LAB_AI_TECH_ENABLED", "1")
    now[0] += 15
    assert gate("ai_technical")


def test_many_workers_share_one_bounded_refresh_and_pause_on_error(tmp_path, monkeypatch):
    db = tmp_path / "paper.db"
    now = [0.0]
    gate = control.PaperStreamGate(db, clock=lambda: now[0])
    reads = []
    original = control._read

    def tracked(path):
        reads.append(path)
        return original(path)

    monkeypatch.setattr(control, "_read", tracked)
    threads = [threading.Thread(target=gate, args=(item.key,)) for item in control.PAPER_STREAMS]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert reads == [db]

    def down(_path):
        raise RuntimeError("db unavailable")
    monkeypatch.setattr(control, "_read", down)
    now[0] += 15
    assert not gate("hyper")
    assert not gate("mirror")
    monkeypatch.setattr(control, "_read", original)
    now[0] += 15
    assert gate("hyper")


def test_hyper_pause_skips_both_database_jobs(monkeypatch):
    class StopAfterWait:
        stopped = False
        def is_set(self):
            return self.stopped
        def wait(self, _seconds):
            self.stopped = True

    def unexpected(**_kwargs):
        pytest.fail("Paused PAPER loop must not run any market or research job")
    monkeypatch.setattr(lab, "process_hyper_cycle", unexpected)
    monkeypatch.setattr(lab, "process_chase_cycle_v1", unexpected)
    lab.run_hyper_one_second_loop(stop_event=StopAfterWait(), gate=lambda _key: False)


def test_all_saxo_and_live_work_runs_independently_of_paper_toggle(monkeypatch, tmp_path):
    import worker

    calls = []
    monkeypatch.setattr(worker, "_refresh_telegram_flow", lambda **_: calls.append("context"))
    monkeypatch.setattr(worker, "run_ai_baseline_shadow_once_v1", lambda **_: None)
    monkeypatch.setattr(worker, "refresh_indicator_ai_once_v1", lambda **_: None)
    monkeypatch.setattr(worker, "openai_api_key", lambda: None)
    monkeypatch.setattr(worker, "run_v3_live_cycle_v1", lambda **_: calls.append("live"))
    monkeypatch.setattr(worker, "run_monitor_once", lambda **_: [])
    def unexpected(**_kwargs):
        pytest.fail("Optional background recalculation ran when off")
    monkeypatch.setattr(worker, "materialize_strategy_series_once_v1", unexpected)
    monkeypatch.setattr(worker, "run_v3_sim_cycle_v1", unexpected)
    worker.run_once(db_path=tmp_path / "worker.db", plans_fetcher=lambda *a, **k: [],
                    paper_gate=lambda _key: False)
    assert calls == ["context", "live"]
