from datetime import datetime,timedelta,timezone
import json
from phase_resonance_gate_v01 import GateConfig,GateMachine,ReferenceMark,gate_trace
T=datetime(2026,12,3,tzinfo=timezone.utc)

def test_serialized_machine_preserves_attack_release_and_hold():
    cfg=GateConfig(window=3,attack=2,release=2,hold=4,threshold=1,winners=0)
    values=[0,0,0,2,4,6,8,9,9,6,3,0,-2,0,4,8,10]
    marks=[ReferenceMark(T+timedelta(minutes=i),v,0) for i,v in enumerate(values)]
    expected=gate_trace(marks,cfg)
    assert any(m.allowed for m in expected)
    assert any(not m.allowed for m in expected[7:])
    machine=GateMachine(cfg)
    observed=[]
    for mark in marks:
        observed.append(machine.advance(mark))
        machine=GateMachine(cfg,json.loads(json.dumps(machine.dump())))
    assert tuple(observed)==expected
    assert len(machine.history)<=cfg.window+1

def test_missing_evidence_resets_and_never_grants_manual_open():
    cfg=GateConfig(mode="OPEN")
    machine=GateMachine(cfg)
    assert machine.advance(ReferenceMark(T,0,0)).allowed
    assert not machine.advance(ReferenceMark(T+timedelta(minutes=1),float("nan"),0)).allowed
    restored=GateMachine(cfg,json.loads(json.dumps(machine.dump(),allow_nan=False)))
    assert restored.advance(ReferenceMark(T+timedelta(minutes=2),2,0)).allowed
