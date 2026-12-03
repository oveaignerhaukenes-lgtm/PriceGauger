from dataclasses import replace
from datetime import datetime,timedelta,timezone
from math import sin
import pytest

from impulse_exit_paper_v2 import (
    ImpulseConfigV2,ImpulseStateV2,SideConfig,impulse_exit_v2,
)
import classic_coherence_replay_v1 as replay
from autotrader_v3_macd_trailing_v1 import MacdTrailingConfigV3

NOW=datetime(2026,12,3,3,0,tzinfo=timezone.utc)

def series(clock=NOW,change=0.,noise=0.,seconds=240):
    rows=[]
    for i in range(seconds+1):
        at=clock-timedelta(seconds=seconds-i)
        price=10000+noise*sin(i/3)+change*max(0.,(i-(seconds-10))/10)
        rows.append(dict(quote_at=at.isoformat(),received_at=at.isoformat(),
                         bid=price-.1,ask=price+.1))
    return rows

def run(rows,side=.01,state=ImpulseStateV2(),clock=NOW,config=ImpulseConfigV2()):
    return impulse_exit_v2(rows=rows,actual_amount=side,state=state,now=clock,config=config)

def test_mirror_direction_and_explicit_asymmetry():
    down=series(change=-40)
    up=series(change=40)
    assert run(down).state.paused
    assert not run(down,side=-.01).state.paused
    assert run(up,side=-.01).state.paused
    assert not run(up).state.paused
    cfg=ImpulseConfigV2(short=SideConfig(floor_bps=25,ceiling_bps=40,emergency_ratio=3))
    assert not run(up,side=-.01,config=cfg).state.paused

def test_normal_retracement_and_noise_baseline_not_current_shock():
    normal=run(series(change=-3))
    shock=run(series(change=-40))
    assert not normal.state.paused
    assert shock.state.paused
    assert [w.threshold_bps for w in normal.windows]==[w.threshold_bps for w in shock.windows]
    loud=run(series(noise=20))
    quiet=run(series())
    assert all(a.threshold_bps>=b.threshold_bps for a,b in zip(loud.windows,quiet.windows))

def test_missing_does_not_clear_pause_or_create_exit():
    paused=run(series(change=-40))
    missing=run([],state=paused.state,side=0)
    assert missing.evidence.status=="IMPULSE_PAUSE" and missing.state.side==1
    unpaused=run([])
    assert unpaused.evidence.status=="DATA_MISSING" and not unpaused.state.paused

def test_release_needs_fresh_sequential_observations():
    state=run(series(change=-40)).state
    for second in range(1,27):
        at=NOW+timedelta(seconds=second)
        r=run(series(at),side=0,state=state,clock=at)
        state=r.state
        if second<26:assert state.paused
    assert not state.paused
    state=run(series(change=-40)).state
    at=NOW+timedelta(seconds=1)
    rows=series(at)
    r=run(rows,side=0,state=state,clock=at)
    # Repeat the identical quote: time alone is not sufficient for release.
    for i in range(1,5):
        r=run(rows,side=0,state=r.state,clock=at+timedelta(seconds=i))
    assert r.state.paused
    assert run(rows,side=0,state=r.state,clock=at+timedelta(seconds=30)).state.paused

def test_gap_and_future_evidence_not_used():
    rows=series(change=-40)
    result=run(rows[:-10])
    assert result.evidence.status=="DATA_MISSING"
    rows=series()
    rows[-1]["received_at"]=(NOW+timedelta(seconds=1)).isoformat()
    assert run(rows).evidence.status=="DATA_MISSING"
    rows=series()
    del rows[-15:-4]
    assert run(rows).evidence.status=="DATA_MISSING"

def test_classic_optional_v2_does_not_change_v1_default():
    points=[((NOW-timedelta(minutes=400-i)).isoformat(),26000+100*sin(i/30))
            for i in range(400)]
    bars,obs=replay.signal_snapshot(points,now=NOW,market="Tech100",timeframe=5)
    memory=replay.ClassicMemory(obs[-1].bar_time,.02,obs[-1].spread)
    kwargs=dict(memory=memory,actual=.01,bars=bars,observations=obs,now=NOW,
                config=MacdTrailingConfigV3(.01,.1))
    old=replay.decide_cycle(**kwargs)
    assert old.impulse.code=="impulse-exit"
    new=replay.decide_cycle(**kwargs,impulse_rows=series(change=-40),
                            impulse_v2_config=ImpulseConfigV2())
    assert new.impulse.code=="impulse-exit-v2"
    assert new.approved==new.memory.raw_target==0.
    assert new.memory.impulse_v2.paused
