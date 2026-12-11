from dataclasses import replace
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace

import pytest
from channel_trader_observer_v1 import Point
from channel_trader_hierarchy_v11 import (
    observe_hierarchy,candidate,adverse,revise,Track,BREAK_BPS_V11,
)

T=datetime(2026,12,11,9,tzinfo=timezone.utc)

def bars(prices):
    return [SimpleNamespace(bar_time=T+timedelta(minutes=i),close=p)
            for i,p in enumerate(prices)]

def quote(at,mid,delay=0):
    return dict(quote_at=at,received_at=at+timedelta(seconds=delay),
                bid=mid-.1,ask=mid+.1)

@pytest.mark.parametrize("side",[1,-1])
def test_independent_scales_and_stable_ids(side):
    data=bars([26000+side*5*i for i in range(65)])
    a=observe_hierarchy(data,[],T+timedelta(minutes=60))
    b=observe_hierarchy(data,[],T+timedelta(minutes=65))
    assert [t.scale for t in a.active]==[8,15,30,60]
    assert {t.identity for t in a.active}=={t.identity for t in b.active}
    assert all(t.channel.side==side for t in b.active)
    assert not any(e.action=="BREAK" for e in b.events)

@pytest.mark.parametrize("side",[1,-1])
def test_local_break_leaves_larger_same_direction_track(side):
    data=bars([26000+side*(5*i+(7*(-1)**i if i<15 else 0))
               for i in range(30)])
    now=T+timedelta(minutes=30)
    before=observe_hierarchy(data,[],now)
    by={t.scale:t for t in before.active}
    assert 8 in by and 30 in by
    at=now+timedelta(seconds=10)
    short,long=by[8].channel,by[30].channel
    edge8=adverse(short,at)-side*short.reference*BREAK_BPS_V11/10000
    edge30=adverse(long,at)-side*long.reference*BREAK_BPS_V11/10000
    assert side*(edge8-edge30)>0
    result=observe_hierarchy(data,[quote(at,(edge8+edge30)/2,1)],at+timedelta(seconds=1))
    assert 8 not in [t.scale for t in result.active]
    assert by[30].identity in [t.identity for t in result.active]
    local=[e for e in result.events if e.action=="BREAK" and e.scale==8][-1]
    assert 30 in local.surviving_scales and local.source=="BBO"
    assert local.at==at+timedelta(seconds=1)

def test_revision_pivots_but_cannot_hide_prior_break():
    pts=[Point(T+timedelta(minutes=i),26000+5*i) for i in range(15)]
    old=candidate(pts,26000)
    tr=Track(15,"test",old,old)
    at=T+timedelta(minutes=20)
    lo,hi=old.bounds(at)
    center=(lo+hi)/2
    new=replace(old,origin=at,intercept=center,slope=4.5,version_at=at)
    adjusted=revise(tr,new,at,center)
    assert adjusted is not None
    assert adjusted.channel.slope==pytest.approx(4.5)
    assert adjusted.channel.version==2
    assert adjusted.channel.detected==old.detected
    assert adjusted.identity==tr.identity
    assert tr.channel==old
    assert revise(tr,new,at,lo-10) is None
    assert revise(tr,replace(new,version_at=at+timedelta(seconds=1)),at,center) is None

def test_retreat_budget_and_width_cap():
    old=candidate([Point(T+timedelta(minutes=i),26000+5*i) for i in range(15)],26000)
    tr=Track(15,"test",old,old)
    at=T+timedelta(minutes=20)
    lo,hi=old.bounds(at)
    center=(lo+hi)/2
    proposed=replace(old,origin=at,intercept=center-1,slope=4.5,version_at=at)
    a=revise(tr,proposed,at,center)
    assert a is not None and a.retreat_used==pytest.approx(1.)
    at+=timedelta(minutes=5)
    lo,hi=a.channel.bounds(at)
    center=(lo+hi)/2
    b=revise(a,replace(a.channel,origin=at,intercept=center-1,
        slope=4.,version_at=at),at,center)
    assert b is not None
    assert b.retreat_used<=26000*.5/10000+1e-9
    assert revise(tr,replace(proposed,low=-100,high=100),at,center) is None

def test_no_future_and_stale_gap_is_deterministic():
    data=bars([26000+5*i for i in range(20)])
    cut=T+timedelta(minutes=20,seconds=20)
    q=[quote(cut+timedelta(seconds=1),25000),
       quote(cut-timedelta(seconds=3),25000,6)]
    a=observe_hierarchy(data,q,cut)
    assert a.active and not a.quote_count
    stale=T+timedelta(minutes=21,seconds=6)
    x=observe_hierarchy(data,[],stale)
    y=observe_hierarchy(data,[],stale+timedelta(minutes=2))
    assert not x.active and not x.candidates
    assert x.events==y.events
    assert all(e.at<=stale for e in x.events)
    assert any(e.action=="GAP" for e in x.events)

def test_prefix_replay_no_future_influences():
    data=bars([26000+5*i for i in range(35)]+[26175-6*i for i in range(20)])
    cut=T+timedelta(minutes=35,seconds=10)
    quotes=[quote(cut+timedelta(seconds=2),26000)]
    a=observe_hierarchy(data,quotes,cut)
    b=observe_hierarchy(data,quotes,T+timedelta(minutes=55))
    assert tuple(e for e in b.events if e.at<=cut)==a.events
    assert all(p.at<=cut for p in a.points)

def test_sideways_not_promoted():
    result=observe_hierarchy(bars([26000+(-1)**i*10 for i in range(65)]),[],
        T+timedelta(minutes=65))
    assert not result.active and not any(e.action=="FORMATION" for e in result.events)
