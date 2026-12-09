from datetime import datetime,timedelta,timezone
from pathlib import Path
import json
import pytest

from classic_live_parity_v1 import (
    KEYS,SIDES,validate_cohort,config_check,decision_grid,equity_grid,return_correlation,
)

T=datetime(2026,12,9,10,tzinfo=timezone.utc)


def cohort():
    return {k:dict(instance_id=k,account_id="account"+k,uic=4912,asset_type="CfdOnIndex",
                   instrument_id=1,strategy_key=KEYS[k],timeframe="5m",config_at=T,
                   control_mode="Manuell",modifiers_json="[]",armed=True,budget_nok=1000,
                   exposure_pct=50,regime_key="old",regime_mode="LIVE",stop_key="old",stop_mode="STOP")
            for k in SIDES}


def signal(k,i,raw,approved=None,actual=0,delay=2):
    at=T+timedelta(minutes=5*i)
    return dict(decision_key=k+"|"+(at-timedelta(minutes=5)).isoformat(),
                observed_at=(at+timedelta(seconds=delay)).isoformat(),
                payload_json=json.dumps(dict(strategy=KEYS[k],timeframe="5m",
                  raw=raw,approved=raw if approved is None else approved,actual=actual,action="TEST")))


def balance(i,value,delay=2,currency="NOK",reliability="Ok"):
    at=T+timedelta(minutes=5*i)
    return dict(slot_utc=at.isoformat(),observed_at=(at+timedelta(seconds=delay)).isoformat(),
                total_value=value,currency=currency,calculation_reliability=reliability)


def test_scope_and_current_policy_defaults():
    c=cohort()
    assert validate_cohort(c)==T
    assert all(r["regime"]=="OFF" and r["stop"]=="GO" for r in config_check(c))
    c["B"]["account_id"]=c["A"]["account_id"]
    with pytest.raises(ValueError):validate_cohort(c)


def test_signal_vs_approval_vs_inventory_and_missing():
    records={"A":[signal("A",1,.01),signal("A",2,.01),signal("A",3,.01)],
             "B":[signal("B",1,0),signal("B",2,-.01)],
             "C":[signal("C",1,.01,approved=0),signal("C",2,0)]}
    grid,bad=decision_grid(records,cohort(),T,T+timedelta(hours=1))
    assert not bad
    assert grid[0]["raw_match"] and not grid[0]["approved_match"] and grid[0]["actual_match"]
    assert grid[0]["vetoes"]=="C"
    assert not grid[1]["raw_match"] # net zero must not hide simultaneous long and short
    assert not grid[2]["complete"] and grid[2]["missing"]=="B,C"


def test_no_stale_or_duplicated_evidence_or_wrong_strategy():
    records={k:[signal(k,1,0)] for k in SIDES}
    records["A"].append(signal("A",1,0,delay=3))
    records["B"].append(signal("B",2,0,delay=301))
    grid,bad=decision_grid(records,cohort(),T,T+timedelta(hours=1))
    assert bad==2
    assert len(grid)==1 and not grid[0]["complete"]


def test_equity_normalizes_three_independent_seeds_and_correlation_of_changes():
    increments=[0,1,3,2,6]
    records={"A":[balance(i,100+x*2) for i,x in enumerate(increments)],
             "B":[balance(i,200-x) for i,x in enumerate(increments)],
             "C":[balance(i,300+x) for i,x in enumerate(increments)]}
    grid=equity_grid(records,T,T+timedelta(hours=1))
    assert all(r["complete"] and r["difference"]==0 for r in grid)
    assert grid[-1]["AB"]==6
    corr,n=return_correlation(grid)
    assert n==4 and corr==pytest.approx(1.)
    records["B"][2]=balance(2,197,delay=90)
    grid=equity_grid(records,T,T+timedelta(hours=1))
    assert not grid[2]["complete"]
    assert return_correlation(grid)==(None,2)


def test_unverified_or_foreign_currency_not_summed():
    records={k:[balance(1,100)] for k in SIDES}
    records["B"]=[balance(1,100,currency="USD")]
    assert not equity_grid(records,T,T+timedelta(hours=1))[0]["complete"]
    records["B"]=[balance(1,100,reliability="Unknown")]
    assert not equity_grid(records,T,T+timedelta(hours=1))[0]["complete"]


def test_ui_opt_in_and_read_only():
    assert 'st.toggle("LIVE-kontroll · Classic A+B mot C"' in Path("pages/0_AutoTrader_V3.py").read_text()
    for name in ("classic_live_parity_v1.py","classic_live_parity_ui_v1.py"):
        source=Path(name).read_text()
        for forbidden in ("INSERT INTO","CREATE TABLE","DELETE FROM","place_order(","save_autotrader_config"):
            assert forbidden not in source
