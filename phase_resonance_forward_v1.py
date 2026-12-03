"""Persistent opt-in Phase Resonance for V3 PAPER pairs only.

No LIVE setting writes. Each settings revision starts a new paired epoch.
Minute samples are prospective; no fabricated catch-up after a restart or gap.
"""
from dataclasses import asdict
from datetime import timedelta
from hashlib import sha256
from math import isfinite
import json
from database import connect,run_postgres_schema_once_v1
from live_mirror_registry_v1 import _json,_stamp
from live_mirror_broker_v1 import MirrorAccount
from phase_resonance_gate_v01 import GateConfig,GateMachine,ReferenceMark,GateMark,expansion_allowed

def ensure_phase_schema(db_path):
    def initialize():
        with connect(db_path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS pg_phase_paper_config_v1(
                instance_id TEXT NOT NULL,strategy_key TEXT NOT NULL,enabled BOOLEAN NOT NULL,
                config_json TEXT NOT NULL,updated_at TEXT NOT NULL,
                PRIMARY KEY(instance_id,strategy_key))""")
            db.execute("""CREATE TABLE IF NOT EXISTS pg_phase_paper_state_v1(
                pair_id TEXT PRIMARY KEY,minute TEXT NOT NULL,observed_at TEXT NOT NULL,
                state_json TEXT NOT NULL,mark_json TEXT NOT NULL)""")
    run_postgres_schema_once_v1("pg_phase_paper_v1",initialize)

def load_phase_configs(*,db_path="pricegauger.db"):
    ensure_phase_schema(db_path)
    with connect(db_path) as db:
        rows=db.execute("SELECT * FROM pg_phase_paper_config_v1 WHERE enabled=TRUE").fetchall()
    return {(str(r["instance_id"]),str(r["strategy_key"])):GateConfig(**json.loads(r["config_json"])) for r in rows}

def load_phase_setting(instance_id,strategy_key,*,db_path="pricegauger.db"):
    ensure_phase_schema(db_path)
    with connect(db_path) as db:
        row=db.execute("SELECT enabled,config_json FROM pg_phase_paper_config_v1 WHERE instance_id=? AND strategy_key=?",
            (str(instance_id),str(strategy_key))).fetchone()
    return (bool(row["enabled"]),GateConfig(**json.loads(row["config_json"]))) if row else (False,GateConfig())

def save_phase_setting(instance_id,strategy_key,enabled,config,*,db_path="pricegauger.db",now=None):
    from datetime import datetime,timezone
    from live_mirror_execution_v1 import SUPPORTED
    if str(strategy_key) not in SUPPORTED or not str(instance_id) or type(enabled) is not bool or not isinstance(config,GateConfig):
        raise ValueError("unsupported PAPER setting")
    ensure_phase_schema(db_path)
    with connect(db_path) as db:
        db.execute("""INSERT INTO pg_phase_paper_config_v1(instance_id,strategy_key,enabled,config_json,updated_at)
            VALUES(?,?,?,?,?) ON CONFLICT(instance_id,strategy_key) DO UPDATE SET
            enabled=excluded.enabled,config_json=excluded.config_json,updated_at=excluded.updated_at""",
            (str(instance_id),str(strategy_key),enabled,_json(asdict(config)),(now or datetime.now(timezone.utc)).isoformat()))

def phase_model(base,config):
    return base if config is None else base+":phase:"+sha256(_json(asdict(config)).encode()).hexdigest()[:24]

def read_phase_state(pair_id,*,db_path):
    with connect(db_path) as db:
        row=db.execute("SELECT * FROM pg_phase_paper_state_v1 WHERE pair_id=?",(pair_id,)).fetchone()
    return dict(row) if row else None

def _mark(row):
    if row is None:return None
    raw=json.loads(row["mark_json"])
    raw["at"]=_stamp(raw["at"])
    return GateMark(**raw)

def sample_phase(*,session,config,now,terms,quote,db_path):
    """One actual minute observation, derived only from settled reference state.

    BBO must have arrived by the current cycle and be fresh. A missing
    observation clears AUTO hysteresis. Flat-to-flat episode credit excludes
    gaps and incomplete initial episodes. Never fill an absent historical mark.
    """
    minute=now.replace(second=0,microsecond=0)
    pair=session["pair_id"]
    prior=read_phase_state(pair,db_path=db_path)
    if prior and _stamp(prior["minute"])>=minute:
        return _mark(prior) if _stamp(prior["minute"])==minute else None
    # Sample only near the actual boundary; do not backdate late observations.
    if now-minute>timedelta(seconds=25):return None
    account=MirrorAccount(**json.loads(session["state_json"]))
    last_fill=_stamp(session.get("last_fill_at"))
    valid=(quote is not None and quote.at<=quote.received_at<=now
           and now-quote.received_at<=timedelta(seconds=10)
           and quote.received_at-quote.at<=timedelta(seconds=5)
           and (last_fill is None or quote.received_at>=last_fill))
    if not valid and now-minute<timedelta(seconds=10):
        return None # allow real data to arrive; no expansion until sampled
    state=json.loads(prior["state_json"]) if prior else {}
    machine=GateMachine(config,state.get("machine"))
    reset=(not prior or minute-_stamp(prior["minute"])!=timedelta(minutes=1)
           or not state.get("valid",False) or not valid)
    net=account.realized_nok-account.fees_nok
    previous_lots=state.get("lots",0.)
    basis=state.get("basis")
    completed=None
    if reset:
        basis=None
    elif not previous_lots and account.inventory:
        basis=state["net"]
    elif previous_lots and not account.inventory:
        if basis is not None:completed=net-basis
        basis=None
    equity=account.equity(quote.bid,quote.ask,terms) if valid else float("nan")
    mark=machine.advance(ReferenceMark(minute,equity,account.inventory,completed,reset))
    updated=dict(machine=machine.dump(),lots=account.inventory,net=net,basis=basis,valid=valid)
    with connect(db_path) as db:
        db.execute("""INSERT INTO pg_phase_paper_state_v1(pair_id,minute,observed_at,state_json,mark_json)
            VALUES(?,?,?,?,?) ON CONFLICT(pair_id) DO UPDATE SET minute=excluded.minute,
            observed_at=excluded.observed_at,state_json=excluded.state_json,mark_json=excluded.mark_json
            WHERE pg_phase_paper_state_v1.minute<excluded.minute""",
            (pair,minute.isoformat(),now.isoformat(),_json(updated),_json(asdict(mark))))
    return _mark(read_phase_state(pair,db_path=db_path))

def phase_allows(mark,config,now,position,target):
    minute=now.replace(second=0,microsecond=0)
    return expansion_allowed({minute:mark} if mark is not None and mark.at==minute else {},
        minute,position,target,require_reference_flat=(config.mode=="AUTO" and config.require_reference_flat))
