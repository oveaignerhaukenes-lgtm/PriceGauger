"""Continuous matched forward PAPER lanes, separate from calibrated LIVE Mirror.

No Saxo client, order authority, LIVE state mutations or actual account cash.
One normalized point per 0.01-lot virtual tranche; 5s assumed latency, observed
bid/ask, no additional slippage/fees/funding/FX. Not an account return.
Each immutable strategy/filter configuration is a new prospective pair.
"""
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
from math import isfinite
import json
import logging
from uuid import uuid4

from database import connect, run_postgres_schema_once_v1
from live_mirror_registry_v1 import mirror_snapshot, _json, _stamp
from live_mirror_broker_v1 import MirrorAccount, MirrorTerms
from live_mirror_execution_v1 import _advance, _policy, _quotes, support_reason
from phase_resonance_forward_v1 import (load_phase_configs, phase_model, sample_phase,
    phase_allows, read_phase_state)

LOGGER=logging.getLogger(__name__)
MODEL="forward-filter-pair-normalized-v1"
SEED=1_000_000.
# Internal MirrorAccount field names are NOK, but these isolated scenario
# units are normalized points. Synthetic margin is deliberately nonbinding
# under ordinary prices, not inferred Saxo leverage or account capacity.
TERMS=MirrorTerms(100.,.01,0.,5.,0.,.01,SEED,10.)
LANES=("REFERENCE","FILTERED")
MAX_PAIRS=8
_LAST_ERROR_LOG={}


def paper_policy_config(config):
    """Use documented current LIVE loaders' defaults for a stale strategy row.

    Both load_trade_filter_v1 and load_regime_policy_v1 ignore a row bound
    to another strategy key (GO/OFF). This is a private PAPER copy only.
    Never rewrite the persisted policy or treat unreadable sources as absent.
    """
    cfg=deepcopy(config)
    key=cfg["strategy"]["strategy_key"]
    for field in ("stop","regime"):
        raw=cfg.get(field) or {}
        if raw and str(raw.get("strategy_key"))!=key:
            cfg[field]={}
        elif raw:
            allowed=("GO","STOP") if field=="stop" else ("OFF","SHADOW","LIVE")
            if raw.get("mode") not in allowed:
                raise ValueError("invalid matching policy mode")
            if field=="regime" and any(raw.get(k) not in (0,1,False,True)
                for k in ("allow_bull","allow_bear","allow_sideways","trend_only","block_unknown")):
                raise ValueError("invalid matching regime flags")
    return cfg

def reference_config(config):
    """Disable only the external PAPER filters, preserve strategy and clocks."""
    cfg=deepcopy(config)
    cfg["stop"]={}
    cfg["regime"]={}
    cfg["strategy"]["modifiers_json"]="[]"
    cfg["modifier_settings"]=[]
    return cfg

def ensure_pair_schema(db_path):
    def initialize():
        with connect(db_path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS pg_forward_filter_pair_session_v1(
                session_id TEXT PRIMARY KEY, pair_id TEXT NOT NULL,
                mirror_id TEXT NOT NULL, instance_id TEXT NOT NULL, lane TEXT NOT NULL,
                model TEXT NOT NULL, terms_json TEXT NOT NULL, started_at TEXT NOT NULL,
                active BOOLEAN NOT NULL, last_bar TEXT NOT NULL, state_json TEXT NOT NULL,
                pending_json TEXT, last_status TEXT NOT NULL, revision INTEGER NOT NULL,
                last_fill_at TEXT)""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS pg_forward_filter_pair_active_v1
                ON pg_forward_filter_pair_session_v1(instance_id,lane) WHERE active=TRUE""")
            db.execute("""CREATE TABLE IF NOT EXISTS pg_forward_filter_pair_event_v1(
                session_id TEXT NOT NULL, decision_bar TEXT NOT NULL,
                decided_at TEXT NOT NULL, outcome TEXT NOT NULL, event_json TEXT NOT NULL,
                PRIMARY KEY(session_id,decision_bar))""")
    run_postgres_schema_once_v1("pg_forward_filter_pair_v1",initialize)

def _sessions(db_path):
    with connect(db_path) as db:
        return [dict(r) for r in db.execute(
            "SELECT * FROM pg_forward_filter_pair_session_v1 WHERE active=TRUE").fetchall()]

def _start(row,now,db_path,model=MODEL):
    pair="filter-pair:"+uuid4().hex
    clock=now.isoformat()
    with connect(db_path) as db:
        for lane in LANES:
            added=db.execute("""INSERT INTO pg_forward_filter_pair_session_v1
                (session_id,pair_id,mirror_id,instance_id,lane,model,terms_json,started_at,
                 active,last_bar,state_json,pending_json,last_status,revision,last_fill_at)
                VALUES(?,?,?,?,?,?,?,?,TRUE,?,?,NULL,'WARMUP',0,NULL)
                ON CONFLICT DO NOTHING""",
                (pair+":"+lane,pair,row["mirror_id"],row["instance_id"],lane,model,
                 _json(asdict(TERMS)),clock,clock,_json(asdict(MirrorAccount(SEED)))))
            if added.rowcount!=1:
                raise RuntimeError("pair enrollment conflict; roll back both lanes")
    return pair

def _persist(session,*,db_path,last_bar,pending,account,status,event=None,impulse=None):
    state=asdict(account)
    if impulse is not None:
        state["impulse"]=impulse
    filled=event.get("fill_received_at") if event and status=="FILLED" else None
    if filled is not None:
        filled=_stamp(filled).isoformat()
    with connect(db_path) as db:
        changed=db.execute("""UPDATE pg_forward_filter_pair_session_v1
            SET last_bar=?,pending_json=?,state_json=?,last_status=?,revision=revision+1,
            last_fill_at=COALESCE(?,last_fill_at)
            WHERE session_id=? AND revision=? AND active=TRUE""",
            (last_bar,None if pending is None else _json(pending),_json(state),status,
             filled,session["session_id"],session["revision"]))
        if changed.rowcount!=1:
            return False
        if event is not None:
            db.execute("""INSERT INTO pg_forward_filter_pair_event_v1
                (session_id,decision_bar,decided_at,outcome,event_json) VALUES(?,?,?,?,?)""",
                (session["session_id"],event["bar"],event["decided_at"],status,_json(event)))
    return True

def _retire(pair_id,status,db_path):
    with connect(db_path) as db:
        db.execute("""UPDATE pg_forward_filter_pair_session_v1 SET active=FALSE,
            last_status=?,revision=revision+1 WHERE pair_id=? AND active=TRUE""",
            (status,pair_id))

def _fresh_quote(row,now):
    q=(json.loads(row["reference_json"]).get("quote") or {})
    try:
        received,at=_stamp(q["received_at"]),_stamp(q["quote_at"])
        bid,ask=float(q["bid"]),float(q["ask"])
        return (0<bid<=ask and isfinite(bid) and isfinite(ask)
                and 0<=(received-at).total_seconds()<=5
                and 0<=(now-received).total_seconds()<=10)
    except (ValueError,TypeError,KeyError):
        return False

def run_filter_pair_cycle(*,db_path="pricegauger.db",now=None):
    now=now or datetime.now(timezone.utc)
    refs=mirror_snapshot(db_path=db_path)
    if refs is None:
        return {"status":"WAIT_REFERENCE","processed":0}
    if any(_stamp(r["observed_at"]) is None or not
           0<=(now-_stamp(r["observed_at"])).total_seconds()<=90 for r in refs):
        return {"status":"STALE_REFERENCE","processed":0}
    ensure_pair_schema(db_path)
    active={r["instance_id"]:r for r in refs}
    phases=load_phase_configs(db_path=db_path)
    def phase_for(row):
        return phases.get((row["instance_id"],(json.loads(row["config_json"]).get("strategy") or {}).get("strategy_key")))
    groups={}
    for s in _sessions(db_path):
        groups.setdefault(s["instance_id"],[]).append(s)
    for identity,group in list(groups.items()):
        r=active.get(identity)
        if not r or any(s["mirror_id"]!=r["mirror_id"] or s["model"]!=phase_model(MODEL,phase_for(r))
                        or s["terms_json"]!=_json(asdict(TERMS)) for s in group):
            for pair in {s["pair_id"] for s in group}:
                _retire(pair,"CONFIG_CHANGED_OR_INACTIVE",db_path)
            groups.pop(identity)
    cache={}
    processed=0
    statuses={}
    for identity,row in list(active.items())[:MAX_PAIRS]:
        try:
            cfg=json.loads(row["config_json"])
            reason=support_reason(cfg)
            if reason:
                statuses[identity]=reason
                continue
            try:
                cfg=paper_policy_config(cfg)
                _policy(cfg,identity)
            except ValueError:
                statuses[identity]="WAIT_POLICY"
                continue
            phase=phase_for(row)
            group=groups.get(identity,[])
            if not group:
                if not _fresh_quote(row,now):
                    statuses[identity]="WAIT_BBO"
                    continue
                _start(row,now,db_path,phase_model(MODEL,phase))
                statuses[identity]="PAIR_STARTED"
                continue
            if {s["lane"] for s in group}!=set(LANES) or len(group)!=2 or len({s["pair_id"] for s in group})!=1:
                statuses[identity]="INCOMPLETE_PAIR"
                continue
            reference,filtered=sorted(group,key=lambda s:LANES.index(s["lane"]))
            changed=_advance(reference,row,reference_config(cfg),TERMS,now,db_path,cache,persist=_persist)
            processed+=int(changed)
            gate=None
            if phase is not None:
                mark=None
                try:
                    if changed:
                        with connect(db_path) as db:
                            fresh=db.execute("SELECT * FROM pg_forward_filter_pair_session_v1 WHERE session_id=?",
                                (reference["session_id"],)).fetchone()
                        reference=dict(fresh) if fresh else reference
                    # Only actual currently available BBO. One shared mark per minute.
                    minute=now.replace(second=0,microsecond=0)
                    previous=read_phase_state(reference["pair_id"],db_path=db_path)
                    if previous and _stamp(previous["minute"])==minute:
                        from phase_resonance_forward_v1 import _mark
                        mark=_mark(previous)
                    elif now-minute<=timedelta(seconds=25):
                        qs=_quotes(cfg,now-timedelta(seconds=10),now,db_path)
                        q=max((q for q in qs if q.at<=q.received_at<=now and
                               q.received_at-q.at<=timedelta(seconds=5)),
                              key=lambda q:(q.received_at,q.at),default=None)
                        mark=sample_phase(session=reference,config=phase,now=now,
                            terms=TERMS,quote=q,db_path=db_path)
                except Exception as exc:
                    previous=_LAST_ERROR_LOG.get(identity)
                    if previous is None or now-previous>=timedelta(seconds=30):
                        LOGGER.warning("PAPER phase evidence unavailable type=%s",type(exc).__name__)
                        _LAST_ERROR_LOG[identity]=now
                # Missing phase evidence blocks only expansions; reference and exits continue.
                gate=lambda position,target:phase_allows(mark,phase,now,position,target)
            kwargs={"entry_gate":gate} if phase is not None else {}
            processed+=int(_advance(filtered,row,cfg,TERMS,now,db_path,cache,persist=_persist,**kwargs))
            statuses[identity]="NORMALIZED_PAPER"
        except Exception as exc:
            statuses[identity]="PAIR_ERROR"
            previous=_LAST_ERROR_LOG.get(identity)
            if previous is None or now-previous>=timedelta(seconds=30):
                LOGGER.warning("Forward filter pair error type=%s",type(exc).__name__)
                _LAST_ERROR_LOG[identity]=now
    return {"status":"NORMALIZED_PAPER_ONLY","processed":processed,"instances":statuses}

def pair_snapshot(*,db_path="pricegauger.db",now=None,instance_id=None):
    """Read-only current matched liquidation marks; stale/missing marks unknown."""
    now=now or datetime.now(timezone.utc)
    refs=mirror_snapshot(db_path=db_path) or ()
    by_id={r["mirror_id"]:r for r in refs
           if instance_id is None or r["instance_id"]==str(instance_id)}
    try:
        sessions=_sessions(db_path)
    except Exception:
        return None
    groups={}
    for s in sessions:
        groups.setdefault(s["pair_id"],[]).append(s)
    out=[]
    quote_cache={}
    for group in groups.values():
        if len(group)!=2 or {s["lane"] for s in group}!=set(LANES):
            continue
        r=by_id.get(group[0]["mirror_id"])
        if r is None:
            continue
        cfg=json.loads(r["config_json"])
        b=cfg["boundary"]
        key=(b["uic"],b["asset_type"])
        if key not in quote_cache:
            try:
                qs=_quotes(cfg,now-timedelta(seconds=10),now,db_path)
                quote_cache[key]=max((q for q in qs if
                    0<=(q.received_at-q.at).total_seconds()<=5),
                    key=lambda q:(q.received_at,q.at),default=None)
            except Exception:
                quote_cache[key]=None
        q=quote_cache[key]
        marks={}
        row=dict(instance_id=r["instance_id"],strategi=cfg["strategy"]["strategy_key"],konto=r["account_name"],
                 startet=group[0]["started_at"],signal=cfg["strategy"]["timeframe"])
        for s in group:
            state=json.loads(s["state_json"])
            state.pop("impulse",None)
            account=MirrorAccount(**state)
            last_fill=_stamp(s["last_fill_at"])
            prefix=s["lane"].lower()
            row[prefix+"_status"]=s["last_status"]
            row[prefix+"_trancher"]=account.inventory/TERMS.minimum_lots
            row[prefix+"_realisert_brutto"]=account.realized_nok
            if q is not None and (last_fill is None or q.received_at>=last_fill):
                marks[s["lane"]]=account.equity(q.bid,q.ask,TERMS)-SEED
            row[prefix+"_netto"]=marks.get(s["lane"])
        row["effekt_netto"]=(marks["FILTERED"]-marks["REFERENCE"]
                              if len(marks)==2 else None)
        row["bbo_tid"]=q.received_at.isoformat() if q is not None else None
        row["phase_enabled"]=":phase:" in group[0]["model"]
        row["phase_status"]="OFF"
        if row["phase_enabled"]:
            try:
                evidence=read_phase_state(group[0]["pair_id"],db_path=db_path)
                row["phase_status"]=(json.loads(evidence["mark_json"])["reason"] if evidence and
                    now-timedelta(seconds=90)<=_stamp(evidence["observed_at"])<=now else "WAIT_FRESH_EVIDENCE")
            except Exception:
                row["phase_status"]="UNKNOWN"
        out.append(row)
    return out
