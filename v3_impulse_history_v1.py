"""Bounded V3 historical Impulse Exit comparison on archived actual BBO.

Independent accounts use the same PAPER reducer as forward Mirror. Current
canonical minute revisions are NOT historical as-of snapshots; bar completion
is enforced, but historical availability/revision provenance is unverified.
No SQL writes, broker calls, LIVE config or interpolation.
"""
from bisect import bisect_left,bisect_right
from copy import deepcopy
from dataclasses import asdict,dataclass
from datetime import timedelta
from math import isfinite
import json
from live_mirror_registry_v1 import _stamp,_json
from live_mirror_broker_v1 import MirrorAccount,MirrorQuote,MirrorTerms
from live_mirror_execution_v1 import (_advance,features_from_source,
    impulse_from_rows,support_reason)
from autotrader_v3_protective_live_v1 import IMPULSE_LOOKBACK_S
from impulse_exit_paper_v2 import ImpulseConfigV2,ImpulseStateV2,impulse_exit_v2
from canonical_market_bars_v2 import CanonicalMarketBarStoreV2
from database import connect

MAX_HOURS=6
MAX_QUOTES=25000
MAX_SOURCE_BARS=21000
CYCLE_S=2
SEED=1e6

@dataclass(frozen=True)
class ImpulseHistory:
    rows: tuple
    marks: tuple
    quote_count: int
    observed_cycles: int
    total_cycles: int
    last_mark: object
    version: str

def archive_terms(*,latency=5.,slippage=0.,fee_per_tranche=0.):
    return MirrorTerms(100.,.01,float(fee_per_tranche)*100.,float(latency),
                       float(slippage),.01,SEED,max(10.,float(latency)+5.))

def _account(session):
    state=json.loads(session["state_json"])
    state.pop("impulse",None)
    return MirrorAccount(**state)

def replay_impulse_history(*,bars,quote_rows,cfg,start,end,terms,version="V1",
                           v2_config=ImpulseConfigV2()):
    start,end=_stamp(start),_stamp(end)
    if not start or not end or not timedelta(0)<end-start<=timedelta(hours=MAX_HOURS):
        raise ValueError("bounded history interval required")
    if start.second or start.microsecond or end.second or end.microsecond:
        raise ValueError("whole-minute UTC boundaries required")
    if version not in ("V1","V2"):
        raise ValueError("unsupported impulse version")
    if (terms.minimum_lots!=.01 or terms.nok_per_point_per_lot!=100.):
        raise ValueError("normalized scenario terms required")
    if len(bars)>MAX_SOURCE_BARS or len(quote_rows)>MAX_QUOTES:
        raise ValueError("bounded archive exceeded")
    plain=deepcopy(cfg)
    plain["strategy"]["modifiers_json"]="[]"
    plain["regime"]={};plain["stop"]={}
    filtered=deepcopy(plain);filtered["strategy"]["modifiers_json"]='["impulse-exit"]'
    if support_reason(filtered):
        raise ValueError("unsupported V3 research configuration")
    ordered=tuple(sorted(bars,key=lambda b:_stamp(b.bar_time)))
    opens=tuple(_stamp(b.bar_time) for b in ordered)
    if any(b<=a for a,b in zip(opens,opens[1:])):
        raise ValueError("ambiguous canonical history")
    if any(t>=end for t in opens):
        raise ValueError("forming or future bar")
    if any(int(b.instrument_id)!=int(cfg["boundary"]["instrument_id"]) for b in ordered):
        raise ValueError("wrong instrument bars")
    closes=tuple(t+timedelta(minutes=1) for t in opens)
    if not ordered:raise ValueError("canonical bars unavailable")
    # Quote receipt and source clocks are kept distinct. The protective
    # detector gets original source-ordered data already received at cycle.
    source=[]
    for r in quote_rows:
        at,seen=_stamp(r["quote_at"]),_stamp(r["received_at"])
        q=MirrorQuote(at,seen,float(r["bid"]),float(r["ask"]))
        if seen>end or at>end:
            raise ValueError("future quote")
        source.append((q,dict(r)))
    source.sort(key=lambda x:x[0].at)
    source_times=tuple(q.at for q,_ in source)
    if any(b<=a for a,b in zip(source_times,source_times[1:])):
        raise ValueError("duplicate quote source time")
    received=tuple(sorted((q for q,_ in source),key=lambda q:(q.received_at,q.at)))
    receipt_times=tuple(q.received_at for q in received)
    if not any(start<=q.received_at<=end for q in received):
        raise ValueError("no BBO in evaluation period")
    def quote_reader(c,decided,now,db):
        return received[bisect_left(receipt_times,decided):bisect_right(receipt_times,now)][:200]
    def recent_rows(now,seconds):
        a=bisect_left(source_times,now-timedelta(seconds=seconds))
        b=bisect_right(source_times,now)
        return tuple(r for q,r in source[a:b] if q.received_at<=now)
    def impulse_reader(c,account,previous,now,db,cache):
        if version=="V1":
            return impulse_from_rows(recent_rows(now,IMPULSE_LOOKBACK_S),account,previous,now)
        state=dict(previous.get("v2",{}))
        for key in ("attack_since","quiet_since","last_quote"):
            if state.get(key):state[key]=_stamp(state[key])
        result=impulse_exit_v2(rows=recent_rows(now,v2_config.history_s),now=now,
            actual_amount=account.inventory,state=ImpulseStateV2(**state),config=v2_config)
        return result.evidence,{"status":result.evidence.status,"v2":asdict(result.state)}
    feature_cache={}
    def feature_reader(c,market,now,db,cache):
        tf=int(c["strategy"]["timeframe"][:-1])
        key=(now.replace(second=0,microsecond=0),tf)
        if key not in feature_cache:
            feature_cache.clear()
            i=bisect_left(opens,now-timedelta(days=14))
            j=bisect_right(closes,now)
            feature_cache[key]=features_from_source(ordered[i:j][:20000],market=market,tf=tf)
        return feature_cache[key]
    sessions=[dict(session_id=str(i),state_json=_json(asdict(MirrorAccount(SEED))),
                   pending_json=None,last_bar=start.isoformat(),last_status="WARMUP")
              for i in range(2)]
    events=[[],[]]
    def persist(session,*,db_path,last_bar,pending,account,status,event=None,impulse=None):
        state=asdict(account)
        if impulse is not None:state["impulse"]=impulse
        session.update(state_json=_json(state),pending_json=_json(pending) if pending else None,
                       last_bar=last_bar,last_status=status)
        if event is not None:events[int(session["session_id"])].append((status,event))
        return True
    market=ordered[0].market_name
    marks=[];observed=0;cycles=0;peaks=[SEED,SEED];drawdown=[0.,0.]
    now=start
    while now<=end:
        cycles+=1
        for session,c in zip(sessions,(plain,filtered)):
            _advance(session,{"market_name":market},c,terms,now,None,{},persist=persist,
                     quote_reader=quote_reader,feature_reader=feature_reader,impulse_reader=impulse_reader)
        i=bisect_right(receipt_times,now)
        latest=next((q for q in reversed(received[max(0,i-30):i])
            if q.at<=q.received_at and q.received_at-q.at<=timedelta(seconds=5)
            and now-q.received_at<=timedelta(seconds=5)),None)
        if latest is not None:
            observed+=1
            values=[_account(s).equity(latest.bid,latest.ask,terms) for s in sessions]
            for j,value in enumerate(values):
                peaks[j]=max(peaks[j],value);drawdown[j]=max(drawdown[j],peaks[j]-value)
            marks.append((now,values[0]-SEED,values[1]-SEED))
        now+=timedelta(seconds=CYCLE_S)
    rows=[]
    # No final mark without fresh observed quote. Report last marked timestamp
    # and whether it is the requested end; never fabricate a liquidation fill.
    for i,(label,session) in enumerate(zip(("Uten filter","Impulse Exit "+version),sessions)):
        fills=[e for status,e in events[i] if status=="FILLED"]
        account=_account(session)
        crossing=0.
        for e in fills:
            clock=_stamp(e["fill_received_at"])
            qs=received[bisect_left(receipt_times,clock):bisect_right(receipt_times,clock)]
            eligible=[q for q in qs if q.at>=_stamp(e["decided_at"]) and
                      q.at<=q.received_at and q.received_at-q.at<=timedelta(seconds=5)]
            if not eligible:raise ValueError("fill without matched quote")
            q=min(eligible,key=lambda q:q.at)
            delta=abs(e["inventory_after"]-e["inventory_before"])
            crossing+=delta*terms.nok_per_point_per_lot*(
                (q.ask-q.bid)/2+terms.adverse_slippage_points)
        rows.append(dict(modell=label,netto=marks[-1][i+1] if marks else None,
            gebyrer=account.fees_nok,utført_spread_slippage_estimat=crossing,
            fills=len(fills),utganger=sum(e["inventory_after"]==0 for e in fills),
            impulse_exit_fills=sum(e.get("kind")=="PROTECTIVE_TICK" for e in fills),
            veto=sum(e.get("action") in ("IMPULSE_PAUSE","DATA_MISSING") and
                     status=="NO_CHANGE" for status,e in events[i]),
            utløpt=sum(status=="QUOTE_EXPIRED" for status,e in events[i]),
            maks_drawdown=drawdown[i] if marks else None,
            beholdning_slutt=account.inventory/terms.minimum_lots,
            ventende=bool(session["pending_json"])))
    return ImpulseHistory(tuple(rows),tuple(marks),sum(start<=q.received_at<=end for q in received),
                          observed,cycles,marks[-1][0] if marks else None,version)

def load_impulse_history(*,instance,cfg,start,end,terms,version,db_path="pricegauger.db"):
    if not timedelta(0)<end-start<=timedelta(hours=MAX_HOURS):
        raise ValueError("bounded history interval required")
    b=cfg["boundary"]
    if (int(b["instrument_id"])!=int(instance.instrument_id) or
        int(b["uic"])!=int(instance.uic) or b["asset_type"]!=instance.asset_type):
        raise ValueError("exact product boundary required")
    bars=CanonicalMarketBarStoreV2(db_path).load_instrument_range(
        instrument_id=int(instance.instrument_id),start=start-timedelta(days=14),
        end=end-timedelta(minutes=1),limit=MAX_SOURCE_BARS+1)
    with connect(db_path) as db:
        rows=db.execute("""SELECT quote_at,received_at,bid,ask FROM lsim_hyper_quotes_1s
            WHERE provider_uic=? AND asset_type=? AND quote_at>=? AND quote_at<=?
            AND received_at<=? ORDER BY quote_at LIMIT ?""",
            (int(instance.uic),str(instance.asset_type),(start-timedelta(seconds=600)).isoformat(),
             end.isoformat(),end.isoformat(),MAX_QUOTES+1)).fetchall()
    return replay_impulse_history(bars=bars,quote_rows=tuple(dict(r) for r in rows),
        cfg=cfg,start=start,end=end,terms=terms,version=version)
