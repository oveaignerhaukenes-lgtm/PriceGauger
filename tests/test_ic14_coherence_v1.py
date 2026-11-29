from datetime import datetime,timedelta,timezone
import pytest
from autotrader_ic14_coherence_v1 import (
    Trade,Pairing,ENTRY,signal_trades,broker_trades,compare_trades,status)
from autotrader_ic14_live_comparison_v1 import attach_archived_fills
T=datetime(2026,11,27,9,tzinfo=timezone.utc)
def t(s):return T+timedelta(seconds=s)
def trade(a,b):return Trade(t(a),t(b))

def test_98_percent_requires_both_legs_and_counts():
    sim=[trade(i*60,i*60+20) for i in range(50)]
    live=[trade(i*60+2,i*60+23) for i in range(49)]
    result=compare_trades(sim,live,tolerance_s=5)
    assert result.score==.98
    assert result.count_agreement==.98
    assert result.entry_mae==2
    assert result.exit_mae==3
    assert result.matches[0].hold_delta==1
    assert status(result,complete=True)=="SMALL_SAMPLE"
    assert status(result,complete=False)=="INCOMPLETE_EVIDENCE"
    live.append(trade(49*60+2,49*60+35))
    result=compare_trades(sim,live,tolerance_s=5)
    assert result.score==.98 and result.count_agreement==1.
    assert status(result,complete=True)=="PASS"
    assert len(result.sim_only)==len(result.live_only)==1
    assert compare_trades(sim,live,tolerance_s=1).score==0

def test_no_trades_or_disjoint_same_counts_never_pass():
    result=compare_trades([],[])
    assert result.score is None and status(result,complete=True)=="NO_TRADES"
    result=compare_trades([trade(0,10)],[trade(30,40)])
    assert result.count_agreement==1 and result.score==0
    assert status(result,complete=True)=="BELOW_THRESHOLD"

def test_one_live_trade_not_reused():
    result=compare_trades([trade(0,2),trade(3,5)],[trade(2,4)],tolerance_s=3)
    assert len(result.matches)==1 and result.score==.5
    with pytest.raises(ValueError):compare_trades([trade(0,10),trade(5,15)],[])

def test_signal_boundaries_and_unknowns():
    result=signal_trades([(t(0),"CONFIRMED_EXIT"),(t(1),ENTRY),(t(3),"URGENT_REVERSAL"),(t(5),ENTRY)])
    assert len(result.trades)==1 and result.boundary==2
    assert result.trades[0].reason=="URGENT_REVERSAL"
    assert signal_trades([(t(0),ENTRY),(t(1),ENTRY),(t(2),"CONFIRMED_EXIT")]).invalid==1

def execution(at,before,after,tag="ic",fill=True):
    return dict(executed_at=t(at),filled_at=t(at-1) if fill else None,
                inventory_before=before,inventory_after=after,strategy_key=tag)
def test_broker_inventory_and_distinct_clocks():
    ev=[execution(1,0,.01),execution(9,.01,0)]
    assert broker_trades(ev,side="LONG",key="ic").trades==(trade(1,9),)
    assert broker_trades(ev,side="LONG",key="ic",clock="filled_at").trades==(trade(0,8),)
    ev=[execution(1,0,-.01),execution(9,-.01,0,fill=False)]
    assert len(broker_trades(ev,side="SHORT",key="ic").trades)==1
    missing=broker_trades(ev,side="SHORT",key="ic",clock="filled_at")
    assert not missing.trades and missing.invalid
    unknown=broker_trades([execution(1,0,.01),execution(9,.01,0,None)],side="LONG",key="ic")
    assert not unknown.trades and unknown.invalid
    other=broker_trades([execution(1,0,.01,"other"),execution(9,.01,0,"other")],side="LONG",key="ic")
    assert other==Pairing(())
    assert attach_archived_fills([dict(account_id="a",broker_order_id="b",request_key="r")],{},{"r":"ic"})[0]["strategy_key"]=="ic"
