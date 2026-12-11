from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
import pytest

from channel_trader_hierarchy_v11 import observe_hierarchy
from channel_trader_tv_v1 import build_channel_tv_payload,build_channel_chart_js

T=datetime(2026,12,11,9,tzinfo=timezone.utc)

def bars(n=35):
    return [SimpleNamespace(bar_time=T+timedelta(minutes=i),
        open=26000+5*i-1,high=26000+5*i+2,low=26000+5*i-2,close=26000+5*i)
        for i in range(n)]

def test_completed_candles_and_whitespace_do_not_add_future_prices():
    data=bars()
    data.pop(21)
    cursor=T+timedelta(minutes=24,seconds=30)
    result=observe_hierarchy(data,[],cursor)
    p=build_channel_tv_payload(data,result,T,(8,15,30,60))
    candle_times=[c["time"] for c in p["candles"]]
    assert candle_times[0]==int(T.timestamp())
    assert all(b-a==60 for a,b in zip(candle_times,candle_times[1:]))
    assert p["candles"][22]=={"time":int((T+timedelta(minutes=22)).timestamp())}
    real=[c for c in p["candles"] if "close" in c]
    assert real[0]["time"]==int((T+timedelta(minutes=1)).timestamp())
    assert real[0]["open"]==25999
    assert real[-1]["time"]==int((T+timedelta(minutes=24)).timestamp())
    assert all(c["time"]<=cursor.timestamp() for c in real)
    assert all(c["end"]<=cursor.timestamp() for c in p["channels"])

def test_overlay_is_exact_active_geometry_and_filters_scales():
    data=bars()
    cursor=T+timedelta(minutes=35,seconds=20)
    result=observe_hierarchy(data,[],cursor)
    p=build_channel_tv_payload(data,result,T,(15,),False)
    assert p["channels"]
    assert all(c["scale"]==15 and c["kind"]!="shadow" for c in p["channels"])
    active=next(c for c in p["channels"] if c["kind"]=="active")
    track=next(t for t in result.active if t.scale==15)
    lo,hi=track.channel.bounds(cursor)
    assert active["end"]==cursor.timestamp()
    assert active["low1"]==pytest.approx(lo)
    assert active["high1"]==pytest.approx(hi)
    assert all(e["scale"]==15 for e in p["events"])

def test_event_receipt_seconds_not_rounded_to_candle():
    data=bars(30)
    at=T+timedelta(minutes=30,seconds=13,microseconds=250000)
    seen=at+timedelta(seconds=1)
    result=observe_hierarchy(data,[dict(quote_at=at,received_at=seen,bid=25900,ask=25900.2)],seen)
    p=build_channel_tv_payload(data,result,T,(8,15,30,60))
    breaks=[e for e in p["events"] if e["action"]=="BREAK"]
    assert breaks and all(e["time"]==seen.timestamp() for e in breaks)
    assert all(c["time"]%60==0 for c in p["candles"])

def test_separate_renderer_keeps_shared_chart_and_native_primitives():
    from live_sim_tv_charts_v1 import _TV_LAB_JS
    js=build_channel_chart_js(_TV_LAB_JS)
    assert "attachPrimitive" not in _TV_LAB_JS
    assert "candles.attachPrimitive" in js
    assert "logicalToCoordinate((t-payload.grid_start)/60)" in js
    assert "useMediaCoordinateSpace" in js
    assert "setData(payload.candles)" in js
    assert "pinch:true" in js
    assert "Europe/Oslo" in js
    with pytest.raises(RuntimeError):
        build_channel_chart_js("different renderer")
