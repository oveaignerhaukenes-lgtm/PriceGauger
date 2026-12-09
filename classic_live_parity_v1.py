"""Read-only comparison of three actual LIVE Classic instances.

No broker requests, new telemetry, state mutations or interpolation of missing
decisions. Account TotalValue changes are not isolated strategy P/L.
"""
from datetime import datetime, timedelta, timezone
from math import isfinite, sqrt
import json

from database import connect
from autotrader_v3_classic_direction_v1 import LONG_CLASSIC_KEY, SHORT_CLASSIC_KEY

KEYS={"A":LONG_CLASSIC_KEY,"B":SHORT_CLASSIC_KEY,"C":"macd-stoch-v2-1"}
SIDES=tuple(KEYS)
STEP=timedelta(minutes=5)
MAX_WINDOW=timedelta(hours=48)
EPS=1e-8


def stamp(value):
    x=value if isinstance(value,datetime) else datetime.fromisoformat(str(value).replace("Z","+00:00"))
    return x.replace(tzinfo=timezone.utc) if x.tzinfo is None else x.astimezone(timezone.utc)


def num(value):
    if isinstance(value,bool):
        raise ValueError("boolean is not a measurement")
    x=float(value)
    if not isfinite(x):
        raise ValueError("nonfinite measurement")
    return x


def rows(db,query,args=()):
    return [dict(r) for r in db.execute(query,args).fetchall()]


def discover(db_path="pricegauger.db"):
    with connect(db_path) as db:
        data=rows(db,"""SELECT i.instance_id,i.account_id,i.uic,i.asset_type,i.instrument_id,
            i.market_name,c.strategy_key,c.timeframe,c.control_mode,c.modifiers_json,
            c.updated_at AS config_at,a.armed,p.budget_nok,p.exposure_pct,
            r.strategy_key AS regime_key,r.mode AS regime_mode,
            s.strategy_key AS stop_key,s.mode AS stop_mode
            FROM autotrader_v3_engine_instances i
            JOIN autotrader_v3_config c ON c.trader_id=i.instance_id
            LEFT JOIN autotrader_v3_live_authority a ON a.trader_id=i.instance_id
            LEFT JOIN autotrader_v3_execution_policy p ON p.trader_id=i.instance_id
            LEFT JOIN pg_v3_regime_entry_policy_v1 r ON r.instance_id=i.instance_id
            LEFT JOIN pg_v3_trade_filter_control_v1 s ON s.instance_id=i.instance_id
            WHERE i.enabled=TRUE AND c.strategy_key IN (?,?,?)
            ORDER BY i.instance_id""",tuple(KEYS.values()))
    return data


def validate_cohort(cohort):
    if set(cohort)!=set(KEYS):
        raise ValueError("three exact Classic roles required")
    ids=[cohort[k]["instance_id"] for k in SIDES]
    accounts=[cohort[k]["account_id"] for k in SIDES]
    if len(set(ids))!=3 or len(set(accounts))!=3:
        raise ValueError("three distinct instances and accounts required")
    if len({(r["instrument_id"],r["uic"],r["asset_type"]) for r in cohort.values()})!=1:
        raise ValueError("exact same canonical instrument required")
    for k,r in cohort.items():
        if r["strategy_key"]!=KEYS[k] or r["timeframe"]!="5m":
            raise ValueError("require original 5m directional pair and original C")
    return max(stamp(r["config_at"]) for r in cohort.values())


def config_check(cohort):
    result=[]
    for k in SIDES:
        r=cohort[k]
        modifiers=json.loads(r["modifiers_json"])
        regime=r["regime_mode"] if r["regime_key"]==r["strategy_key"] else "OFF"
        stop=r["stop_mode"] if r["stop_key"]==r["strategy_key"] else "GO"
        result.append(dict(role=k,armed=r["armed"],timeframe=r["timeframe"],
            mode=r["control_mode"],modifiers=tuple(sorted(modifiers)),
            regime=regime,stop=stop,budget=r["budget_nok"],exposure=r["exposure_pct"],
            config_at=stamp(r["config_at"])))
    return result


def decision_grid(records,cohort,start,end):
    """Join by original closed 5m signal bar, not by worker wall-clock.

    The first decision observes pre-order actual inventory. A match is not
    confirmation of the subsequent fill. Missing/late/duplicate evidence
    is explicitly excluded rather than silently filled with zero.
    """
    maps={k:{} for k in SIDES}
    bad=0
    for role in SIDES:
        identity=cohort[role]["instance_id"]
        for r in records[role]:
            try:
                payload=json.loads(r["payload_json"])
                if payload["strategy"]!=KEYS[role] or payload["timeframe"]!="5m":
                    continue
                prefix,bar=r["decision_key"].split("|",1)
                if prefix!=identity:
                    raise ValueError("wrong decision identity")
                at=stamp(bar)+STEP
                observed=stamp(r["observed_at"])
                if not start<=at<=end:
                    continue
                if not at<=observed<=at+STEP or observed>end:
                    raise ValueError("stale or future observation")
                values={k:num(payload[k]) for k in ("raw","approved","actual")}
                if at in maps[role]:
                    maps[role][at]=None
                    bad+=1
                    continue
                maps[role][at]=dict(**values,observed=observed,action=str(payload["action"]))
            except (KeyError,TypeError,ValueError,OverflowError):
                bad+=1
    grid=[]
    for at in sorted(set().union(*(set(m) for m in maps.values()))):
        z={k:maps[k].get(at) for k in SIDES}
        row=dict(at=at,complete=all(v is not None for v in z.values()))
        row["missing"]=",".join(k for k,v in z.items() if v is None)
        if row["complete"]:
            for field in ("raw","approved","actual"):
                a,b,c=(z[k][field] for k in SIDES)
                for k,v in zip(SIDES,(a,b,c)):
                    row[field+"_"+k]=v
                row[field+"_AB"]=a+b
                row[field+"_delta"]=a+b-c
                row[field+"_match"]=abs(a+b-c)<=EPS and a>=-EPS and b<=EPS and not (abs(a)>EPS and abs(b)>EPS)
            row["overlap"]=abs(z["A"]["actual"])>EPS and abs(z["B"]["actual"])>EPS
            row["skew_s"]=(max(v["observed"] for v in z.values())-min(v["observed"] for v in z.values())).total_seconds()
            row["actions"]=" / ".join(z[k]["action"] for k in SIDES)
            row["vetoes"]=",".join(k for k,v in z.items() if abs(v["raw"]-v["approved"])>EPS)
        grid.append(row)
    return grid,bad


def equity_grid(records,start,end):
    """Align verified NOK TotalValue snapshots by stored 5m slot.

    Only common slots within 60 seconds of each other count. Missing or
    unreliable slots remain missing. Normalize each account at the first
    common slot; never add duplicate initial capital or compare percentages.
    """
    maps={k:{} for k in SIDES}
    for role in SIDES:
        for r in records[role]:
            try:
                at=stamp(r["slot_utc"])
                observed=stamp(r["observed_at"])
                if not (start<=at<=end and at<=observed<at+STEP and observed<=end):
                    continue
                if r["currency"].upper()!="NOK" or r["calculation_reliability"].lower()!="ok":
                    continue
                if at in maps[role]:
                    maps[role][at]=None
                    continue
                maps[role][at]=(observed,num(r["total_value"]))
            except (KeyError,ValueError,TypeError,OverflowError):
                continue
    result=[]
    base=None
    for at in sorted(set().union(*(set(m) for m in maps.values()))):
        obs=[maps[k].get(at) for k in SIDES]
        row=dict(at=at,complete=False)
        if all(v is not None for v in obs):
            times=[v[0] for v in obs]
            skew=(max(times)-min(times)).total_seconds()
            if skew<=60:
                values=[v[1] for v in obs]
                if base is None:
                    base=values
                delta=[x-y for x,y in zip(values,base)]
                row.update(complete=True,skew_s=skew,A=delta[0],B=delta[1],C=delta[2],
                           AB=delta[0]+delta[1],difference=delta[0]+delta[1]-delta[2])
        result.append(row)
    return result


def return_correlation(grid):
    """Pearson on adjacent 5m changes, not trending cumulative levels."""
    pairs=[]
    for a,b in zip(grid,grid[1:]):
        if a["complete"] and b["complete"] and b["at"]-a["at"]==STEP:
            pairs.append((b["AB"]-a["AB"],b["C"]-a["C"]))
    n=len(pairs)
    if n<3:
        return None,n
    x,y=zip(*pairs)
    mx,my=sum(x)/n,sum(y)/n
    xx=sum((v-mx)**2 for v in x)
    yy=sum((v-my)**2 for v in y)
    if not xx or not yy:
        return None,n
    return max(-1.,min(1.,sum((a-mx)*(b-my) for a,b in pairs)/sqrt(xx*yy))),n


def load_comparison(cohort,start,end,db_path="pricegauger.db"):
    earliest=validate_cohort(cohort)
    start,end=stamp(start),stamp(end)
    if start<earliest or not timedelta(0)<end-start<=MAX_WINDOW:
        raise ValueError("window must follow latest saved strategy config and be at most 48 hours")
    traces,accounts,executions={},{},[]
    for k,r in cohort.items():
        with connect(db_path) as db:
            traces[k]=rows(db,"""SELECT decision_key,observed_at,payload_json
                FROM pg_live_mirror_trace_v1 WHERE instance_id=? AND event_type='DECISION'
                AND observed_at>=? AND observed_at<=? ORDER BY observed_at LIMIT 1500""",
                (r["instance_id"],start.isoformat(),end.isoformat()))
            accounts[k]=rows(db,"""SELECT slot_utc,observed_at,currency,total_value,calculation_reliability
                FROM pg_saxo_account_truth_v1 WHERE account_id=? AND observed_at>=? AND observed_at<=?
                ORDER BY observed_at LIMIT 1000""",(r["account_id"],start.isoformat(),end.isoformat()))
            events=rows(db,"""SELECT executed_at,action,side,amount,inventory_before,inventory_after,request_key
                FROM autotrader_v3_execution_events
                WHERE instance_id=? AND account_id=? AND uic=? AND asset_type=?
                AND executed_at>=? AND executed_at<=? ORDER BY executed_at,request_key LIMIT 2000""",
                (r["instance_id"],r["account_id"],r["uic"],r["asset_type"],start.isoformat(),end.isoformat()))
        if len(traces[k])>=1500 or len(accounts[k])>=1000 or len(events)>=2000:
            raise ValueError("query bound exceeded; shorten window")
        executions.extend(dict(role=k,**e) for e in events)
    signals,bad=decision_grid(traces,cohort,start,end)
    equity=equity_grid(accounts,start,end)
    return dict(signals=signals,equity=equity,bad=bad,executions=sorted(executions,key=lambda e:stamp(e["executed_at"])))
