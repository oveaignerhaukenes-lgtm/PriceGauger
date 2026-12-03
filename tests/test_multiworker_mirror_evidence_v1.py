from pathlib import Path
from threading import Event
import telegram_multi_worker as m
import live_mirror_telemetry_v1 as telemetry

def test_actual_worker_startup_records_trace_before_live():
    source=Path("telegram_multi_worker.py").read_text()
    start=source.index("def run_forever(")
    assert source.index("_start_mirror_evidence(db_path=db_path,stop_event=stop_event)",start)<source.index("v3_thread.start()",start)

def test_mirror_startup_respects_existing_audit_opt_in(monkeypatch):
    calls=[]
    monkeypatch.setattr(telemetry,"start_mirror_telemetry",lambda **kwargs:calls.append(("trace",kwargs)))
    class Thread:
        def __init__(self,**kwargs):self.kwargs=kwargs
        def start(self):calls.append(("audit",self.kwargs))
    monkeypatch.setattr(m.threading,"Thread",Thread)
    stop=Event()
    monkeypatch.delenv("PRICEGAUGER_MIRROR_AUDIT_ENABLED",raising=False)
    m._start_mirror_evidence(db_path="research.db",stop_event=stop)
    assert [x[0] for x in calls]==["trace"]
    monkeypatch.setenv("PRICEGAUGER_MIRROR_AUDIT_ENABLED","1")
    m._start_mirror_evidence(db_path="research.db",stop_event=stop)
    assert [x[0] for x in calls]==["trace","trace","audit"]
    assert calls[-1][1]["target"] is m.worker_module._run_mirror_readonly_audit
    assert calls[-1][1]["kwargs"]["stop_event"] is stop
    assert calls[-1][1]["daemon"] is True

def test_telemetry_failure_cannot_prevent_worker_start(monkeypatch):
    def fail(**kwargs):raise RuntimeError("synthetic failure")
    monkeypatch.setattr(telemetry,"start_mirror_telemetry",fail)
    monkeypatch.delenv("PRICEGAUGER_MIRROR_AUDIT_ENABLED",raising=False)
    m._start_mirror_evidence(db_path="research.db",stop_event=Event())
