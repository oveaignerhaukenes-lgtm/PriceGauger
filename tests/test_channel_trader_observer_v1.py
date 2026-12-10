from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
import pytest
from channel_trader_observer_v1 import observe,fit,Point,qualifies,tighten

T=datetime(2026,12,10,9,tzinfo=timezone.utc)
def bars(prices):
    return [SimpleNamespace(bar_time=T+timedelta(minutes=i),close=p) for i,p in enumerate(prices)]
def quote(at,mid,delay=0):
    return dict(quote_at=at,received_at=at+timedelta(seconds=delay),bid=mid-.1,ask=mid+.1)

@pytest.mark.parametrize("side",[1,-1])
def test_channel_forms_and_stays_active_on_clean_trend(side):
    x=bars([26000+side*5*i for i in range(20)])
    o=observe(x,[],T+timedelta(minutes=20,seconds=10))
    assert o.active and o.active.side==side
    assert o.active.detected==T+timedelta(minutes=8)
    assert sum(e.action=="FORMATION" for e in o.events)==1
    assert not any(e.action=="BREAK" for e in o.events)

def test_sideways_no_channel():
    o=observe(bars([26000+(-1)**i*10 for i in range(60)]),[],T+timedelta(minutes=60))
    assert not o.active
    assert not any(e.action=="FORMATION" for e in o.events)

def test_intraminute_adverse_break_uses_prior_boundary_and_receipt():
    x=bars([26000+5*i for i in range(10)])
    at=T+timedelta(minutes=10,seconds=15)
    o=observe(x,[quote(at,25900,2)],at+timedelta(seconds=3))
    assert not o.active
    e=o.events[-1]
    assert e.action=="BREAK" and e.source=="BBO"
    assert e.at==at+timedelta(seconds=2)
    c=o.revisions[-1].channel
    assert c.slope==pytest.approx(5)
    assert c.bounds(at)[0]>25900

def test_favorable_break_does_not_force_exit():
    x=bars([26000+5*i for i in range(10)])
    at=T+timedelta(minutes=10,seconds=15)
    o=observe(x,[quote(at,26300)],at)
    assert o.active

def test_no_future_or_delayed_quotes_and_no_preformation_quote():
    x=bars([26000+5*i for i in range(8)])
    at=T+timedelta(minutes=8)
    o=observe(x,[quote(at-timedelta(seconds=2),25900,3),
                 quote(at+timedelta(seconds=2),25900,6),
                 quote(at+timedelta(seconds=20),25900)],at+timedelta(seconds=10))
    assert o.active
    assert o.quote_count==1

def test_gap_and_incomplete_bar_do_not_form_fake_channel():
    x=bars([26000+5*i for i in range(20)])
    o=observe(x[:10]+x[12:14],[],T+timedelta(minutes=14))
    assert not o.active
    assert any(e.action=="GAP" for e in o.events)
    o=observe(x,[],T+timedelta(minutes=7,seconds=59))
    assert not o.active and len(o.points)==7

def test_tightening_keeps_slope_and_cannot_widen_or_retreat():
    p=[Point(T+timedelta(minutes=i),26000+5*i+(3 if i%2 else -3)) for i in range(8)]
    c=fit(p,26000)
    later=[Point(T+timedelta(minutes=i),c.intercept+c.slope*i) for i in range(8,20)]
    z=tighten(c,later,later[-1].at)
    assert z and z.version==2 and z.slope==c.slope
    assert z.low>=c.low and z.high<=c.high and z.width<c.width
    assert c.version==1
    assert tighten(c,[Point(q.at,q.price-100) for q in later],later[-1].at) is None

def test_prefix_causality_without_revisions():
    x=bars([26000+5*i for i in range(15)]+[26000+75-5*i for i in range(15)])
    cut=T+timedelta(minutes=15)
    a=observe(x[:15],[],cut)
    b=observe(x,[],T+timedelta(minutes=30))
    assert tuple(e for e in b.events if e.at<=cut)==a.events

def test_fixed_normalization_is_scale_invariant():
    p=[Point(T+timedelta(minutes=i),26000+5*i+(-1)**i) for i in range(10)]
    a=fit(p,26000)
    b=fit([Point(x.at,x.price*10) for x in p],260000)
    assert a.angle==pytest.approx(b.angle)
    assert a.orthogonal_width==pytest.approx(b.orthogonal_width)
    assert a.width*10==pytest.approx(b.width)
