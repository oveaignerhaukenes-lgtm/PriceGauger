from datetime import datetime,timedelta,timezone
from types import SimpleNamespace as S
import pytest
from historical_filter_effect_v1 import historical_effect

T=datetime(2026,12,1,tzinfo=timezone.utc)
def result(nav,events=(),signals=None,offsets=(0,1,2,3)):
    return S(strategy="test",points=tuple(S(at=T+timedelta(minutes=i),price=100.,
        nav_nok=n,lots=0.,signal=(signals or ["HOLD"]*4)[j])
        for j,(i,n) in enumerate(zip(offsets,nav))),events=events)
def event(i,c,kind="OPEN"):
    return S(at=T+timedelta(minutes=i),cost_nok=c,kind=kind)
def test_matched_effect_excludes_warmup_and_counts_cost_once():
    a=result([100,90,95,85],[event(0,4),event(1,2),event(2,3,"CLOSE"),event(3,9)])
    b=result([100,98,101,104],[event(1,1)],["HOLD","HOLD","PHASE_GATE_VETO","HOLD"])
    x=historical_effect(a,b,start=T+timedelta(minutes=1),end=T+timedelta(minutes=3))
    u,f=x.rows
    assert (u["netto"],u["kostnader"],u["brutto"])==(-5,5,0)
    assert (f["netto"],f["kostnader"],f["brutto"])==(6,1,7)
    assert f["blokkert"]==1 and x.observed_minutes==2
    assert u["maks_drawdown"]==10
def test_gaps_and_incomplete_coverage_visible():
    a=result([100,100,97,99],[event(1,2,"GAP_FLAT")],offsets=(0,1,4,5))
    x=historical_effect(a,a,start=T,end=T+timedelta(minutes=6))
    assert x.observed_minutes==2 and x.calendar_minutes==6
    assert x.rows[0]["gap_flat"]==1 and x.rows[0]["kostnader"]==2
def test_reject_mismatched_or_empty_data():
    a=result([100,100,100,100])
    b=result([100,100,100,100],offsets=(0,1,2,5))
    with pytest.raises(ValueError): historical_effect(a,b,start=T,end=T+timedelta(minutes=5))
    with pytest.raises(ValueError): historical_effect(a,a,start=T+timedelta(minutes=4),end=T+timedelta(minutes=5))
