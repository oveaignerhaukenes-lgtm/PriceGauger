from dataclasses import dataclass
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from unittest.mock import patch
import pytest

from autotrader_impulse_catcher_replay_v1 import ImpulseQuote
from momentum_catcher_paper_v01 import (
    completed_retraces,ClosedContext,Context,momentum_preview,blocked_outcomes,
)

T=datetime(2026,11,30,12,tzinfo=timezone.utc)

def quote(s,p,spread=2):
    return ImpulseQuote(T+timedelta(seconds=s),p-spread/2,p+spread/2)

def bars(prices):
    return [SimpleNamespace(bar_time=T+timedelta(minutes=i-61),close=p)
            for i,p in enumerate(prices)]

def test_retrace_completed_only_and_mirrored():
    # First falling leg and last falling leg are both incomplete.
    p=[100,98,101,100,99,103,102,104,100]
    assert completed_retraces(p,"LONG")== (2,1)
    assert completed_retraces([300-x for x in p],"SHORT")== (2,1)

def test_context_requires_61_closed_bars_and_no_future():
    prices=[100+i for i in range(61)]
    ctx=ClosedContext(bars(prices+[1]))
    c=ctx.at(T)
    assert c.state()=="BULL"
    assert c.er60==pytest.approx(1)
    assert c.tolerance("LONG") is None
    assert ClosedContext(bars(prices)[1:]).at(T) is None
    assert ClosedContext(bars(prices)[:30]+bars(prices)[31:]).at(T) is None

class Entry:
    def __init__(self,config):
        self.config=config
        self.last_exit_at=None
    def on_quote(self,at,bid,ask,*,allow_entry):
        return SimpleNamespace(target=self.config.side) if allow_entry and self.last_exit_at is None else None

@pytest.mark.parametrize("side,sign", [("LONG",1),("SHORT",-1)])
def test_momentum_keeps_normal_retrace_and_exits_larger(side,sign):
    c=Context(sign*.5,sign*.5,(5,5,5),(5,5,5))
    ctx=SimpleNamespace(at=lambda _:c)
    qs=[quote(i,100+sign*p) for i,p in enumerate([0,10,6,5,4])]
    with patch("momentum_catcher_paper_v01.ImpulseCatcherV14",Entry):
        r=momentum_preview(qs,ctx,side=side,start=T,end=T+timedelta(seconds=5))
    assert [x["target"] for x in r]==[side,side,side,side,"FLAT"]
    assert r[-1]["decision"]=="MOMENTUM_RETRACE_EXIT"

def test_opposite_regime_blocks_entry_but_does_not_force_exit():
    bull=Context(.5,.5,(5,5,5),(5,5,5))
    bear=Context(-.5,-.5,(5,5,5),(5,5,5))
    ctx=SimpleNamespace(at=lambda t:bull if t==T else bear)
    with patch("momentum_catcher_paper_v01.ImpulseCatcherV14",Entry):
        r=momentum_preview([quote(0,100),quote(1,103),quote(2,99)],ctx,side="LONG",start=T,end=T+timedelta(seconds=3))
        s=momentum_preview([quote(0,100)],ctx,side="SHORT",start=T,end=T+timedelta(seconds=3))
    assert r[-1]["target"]=="LONG"
    assert s[0]["target"]=="FLAT"

def test_gap_exit_and_missing_context():
    c=Context(.5,.5,(5,5,5),(5,5,5))
    with patch("momentum_catcher_paper_v01.ImpulseCatcherV14",Entry):
        r=momentum_preview([quote(0,100),quote(20,110)],SimpleNamespace(at=lambda _:c),side="LONG",start=T,end=T+timedelta(seconds=21))
        m=momentum_preview([quote(0,100)],SimpleNamespace(at=lambda _:None),side="LONG",start=T,end=T+timedelta(seconds=21))
    assert r[-1]["decision"]=="QUOTE_GAP_FLAT"
    assert m[0]["decision"] is None

def test_veto_uses_executable_sides_delay_and_no_missing_imputation():
    e=dict(instance_id="A",strategy_key="s",decision_key="k",action="OPEN",
           direction="LONG",state="SIDEWAYS",blocked_at=T)
    ctx=SimpleNamespace(at=lambda _:Context(.1,.1,(5,5,5),(5,5,5)))
    # Entry first strictly after 5s, exit first strictly after 5min.
    qs=[quote(5,10),quote(6,100),quote(307,110)]
    r=blocked_outcomes([e,e],qs,ctx,horizons=(5,15))
    assert len(r)==2
    assert r[0]["net_points"]==8
    assert r[1]["net_points"] is None
    s=blocked_outcomes([{**e,"direction":"SHORT"}],qs,ctx,horizons=(5,))
    assert s[0]["net_points"]==-12

def test_real_entry_engine_smoke():
    c=Context(.5,.5,(5,5,5),(5,5,5))
    qs=[quote(i,100+i*.01 if i<160 else 102+(i-160)*3,spread=1) for i in range(190)]
    r=momentum_preview(qs,SimpleNamespace(at=lambda _:c),side="LONG",start=T,end=T+timedelta(seconds=189))
    assert len(r)==190
    assert any(x["decision"]=="QUALIFIED_IMPULSE_V14" for x in r)
