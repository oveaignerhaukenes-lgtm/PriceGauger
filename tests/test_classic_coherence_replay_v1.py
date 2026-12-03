from datetime import datetime,timedelta,timezone
from math import sin
from types import SimpleNamespace
import pytest

import classic_coherence_replay_v1 as m
from autotrader_mtf_entry_shadow_v2 import closed_bars_v2,macd_observations_v2
from autotrader_v3_macd_stoch_v21 import macd_stoch_v21_target_v3
from autotrader_macd_dry_run_v2 import MacdObservationV2
from autotrader_v3_macd_trailing_v1 import MacdTrailingConfigV3
from autotrader_v3_domain import TargetInventoryV3
from live_mirror_broker_v1 import MirrorAccount,MirrorTerms,MirrorQuote

NOW=datetime(2026,12,3,3,0,tzinfo=timezone.utc)
CFG=MacdTrailingConfigV3(.01,.10)
TERMS=MirrorTerms(1.,.05,0.,1.,0.,.01,10000.)

def point_history():
    # Includes a deliberate historical gap; only observed closes are provided.
    return tuple(((NOW-timedelta(minutes=300-i)).isoformat(),
                  26000+100*sin(i/25)+i*.1) for i in range(300) if i not in (100,101))

def quotes(clock=NOW,move=0.):
    out=[]
    for i in range(80):
        at=clock-timedelta(seconds=79-i)
        price=10000+(move if i>=75 else 0.)
        out.append(dict(quote_at=at.isoformat(),received_at=at.isoformat(),
                        bid=price-.1,ask=price+.1))
    return tuple(out)

def test_live_close_only_signal_contract_and_prior_memory():
    points=point_history()
    bars,obs=m.signal_snapshot(points,now=NOW,market="Tech100",timeframe=5)
    native=closed_bars_v2(points,market="Tech100",timeframe_minutes=5)
    assert bars==native
    assert obs==macd_observations_v2(native,timeframe_minutes=5)
    memory=m.ClassicMemory(obs[-2].bar_time,.01,obs[-2].spread)
    d=m.decide_cycle(memory=memory,actual=.01,bars=bars,observations=obs,
                     config=CFG,now=NOW,impulse_enabled=False)
    expected=macd_stoch_v21_target_v3(
        current_target=TargetInventoryV3(.01),observation=obs[-1],
        previous_observation=MacdObservationV2(obs[-1].bar_time,obs[-2].spread,0.),
        bars=bars,config=CFG)
    assert (d.raw,d.action,d.score)==(expected.target.amount,expected.action,expected.composite_score)
    assert d.memory.previous_spread==obs[-1].spread
    with pytest.raises(ValueError):
        m.signal_snapshot(points+((NOW+timedelta(seconds=1),26000.),),
                          now=NOW,market="Tech100",timeframe=5)

def test_directional_impulse_pause_and_missing_data_latch():
    bars,obs=m.signal_snapshot(point_history(),now=NOW,market="Tech100",timeframe=5)
    def decision(side):
        return m.decide_cycle(memory=m.ClassicMemory(obs[-1].bar_time,side,obs[-1].spread),
            actual=side,bars=bars,observations=obs,config=CFG,now=NOW,impulse_rows=quotes(move=-40.))
    long=decision(.01)
    short=decision(-.01)
    assert long.impulse.status=="IMPULSE_PAUSE"
    assert long.approved==long.memory.raw_target==0.
    assert short.impulse.status=="CLEAR" and short.approved==-.01
    paused=m.decide_cycle(memory=long.memory,actual=0.,bars=bars,observations=obs,
        config=CFG,now=NOW+timedelta(seconds=1),impulse_rows=())
    assert paused.impulse.status=="IMPULSE_PAUSE"
    calm1=m.decide_cycle(memory=paused.memory,actual=0.,bars=bars,observations=obs,
        config=CFG,now=NOW+timedelta(seconds=2),impulse_rows=quotes(NOW+timedelta(seconds=2)))
    assert calm1.impulse.status=="IMPULSE_PAUSE"
    calm2=m.decide_cycle(memory=calm1.memory,actual=0.,bars=bars,observations=obs,
        config=CFG,now=NOW+timedelta(seconds=27),impulse_rows=quotes(NOW+timedelta(seconds=27)))
    assert calm2.impulse.status=="CLEAR"

def test_same_bar_data_missing_can_release_pending_base_intent():
    bars,obs=m.signal_snapshot(point_history(),now=NOW,market="Tech100",timeframe=5)
    memory=m.ClassicMemory(obs[-1].bar_time,.02,obs[-1].spread)
    d=m.decide_cycle(memory=memory,actual=.01,bars=bars,observations=obs,config=CFG,now=NOW)
    assert d.action=="HOLD_DUPLICATE"
    assert d.raw==.02 and d.approved==.01 and d.memory.raw_target==.02
    clock=NOW+timedelta(seconds=1)
    d2=m.decide_cycle(memory=d.memory,actual=.01,bars=bars,observations=obs,
                    config=CFG,now=clock,impulse_rows=quotes(clock))
    assert d2.action=="HOLD_DUPLICATE" and d2.approved==.02

def test_independent_pending_uses_bbo_and_not_future():
    bars,obs=m.signal_snapshot(point_history(),now=NOW,market="Tech100",timeframe=5)
    initial=m.ClassicPaperState(MirrorAccount(10000.),
                              m.ClassicMemory(obs[-1].bar_time,.01,obs[-1].spread))
    def step(state,now,execution_quotes=()):
        return m.advance_paper(state=state,now=now,bars=bars,observations=obs,
            config=CFG,terms=TERMS,execution_quotes=execution_quotes,impulse_enabled=False)
    state,d,fill=step(initial,NOW)
    assert state.pending and state.account.inventory==0 and fill is None
    quote=MirrorQuote(NOW+timedelta(seconds=2),NOW+timedelta(seconds=2),100.,101.)
    state,d,fill=step(state,NOW+timedelta(seconds=1),(quote,))
    assert fill.status=="WAIT_QUOTE" and state.pending
    state,d,fill=step(state,NOW+timedelta(seconds=2),(quote,))
    assert fill.status=="FILLED" and state.account.inventory==.01
    assert state.account.entry_price==101. and state.pending is None
    assert state.memory.bar==initial.memory.bar
    with pytest.raises(ValueError):
        step(state,NOW+timedelta(seconds=2))

def test_expired_paper_intent_not_retried_on_same_bar():
    bars,obs=m.signal_snapshot(point_history(),now=NOW,market="Tech100",timeframe=5)
    s=m.ClassicPaperState(MirrorAccount(10000.),m.ClassicMemory(obs[-1].bar_time,.01,obs[-1].spread))
    def step(s,t):
        return m.advance_paper(state=s,now=t,bars=bars,observations=obs,
            config=CFG,terms=TERMS,impulse_enabled=False)
    s,_,_=step(s,NOW)
    s,_,f=step(s,NOW+timedelta(seconds=10))
    assert f.status=="QUOTE_EXPIRED"
    s,_,_=step(s,NOW+timedelta(seconds=11))
    assert s.pending is None and s.account.inventory==0
