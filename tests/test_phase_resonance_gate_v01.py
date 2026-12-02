from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from phase_resonance_gate_v01 import (
    GateConfig, ReferenceMark, gate_trace, expansion_allowed, reference_marks,
    EXPLORATORY_CONFIGS, MINUTE_CONFIGS, compare,
)
from strategy_lab_v2_replay import ReplayCostsV2, replay_v3_strategy_v2
from phase_resonance_batch_v01 import CLOCKS, run_day, summarize
from autotrader_v3_macd_stoch_v21_split_v3 import LONG_KEY_V3_PRICE_HIST, SHORT_KEY_V3_PRICE_HIST
from math import sin

START=datetime(2026,11,30,tzinfo=timezone.utc)

def marks(values,episodes=None,reset=()):
    episodes=episodes or {}
    return [ReferenceMark(START+timedelta(minutes=i),v,0.,episodes.get(i),i in reset)
            for i,v in enumerate(values)]

class PhaseGateTest(unittest.TestCase):
    def test_warmup_attack_release_hold_and_causality(self):
        cfg=GateConfig(window=5,attack=2,release=1,hold=3,threshold=1,winners=1)
        a=marks([0,1,2,3,4,5,6,7,4,1,-2,-5,-8],{4:3,9:-3,10:-3})
        trace=gate_trace(a,cfg)
        self.assertFalse(trace[6].allowed)
        self.assertTrue(trace[7].allowed)
        self.assertTrue(trace[9].allowed)
        self.assertFalse(trace[11].allowed)
        for i in range(1,len(a)+1):
            self.assertEqual(gate_trace(a[:i],cfg),trace[:i])

    def test_wins_and_gap_reset(self):
        cfg=GateConfig(window=5,attack=1,release=1,hold=60,threshold=0,winners=1)
        self.assertFalse(any(x.allowed for x in gate_trace(marks(range(20)),cfg)))
        trace=gate_trace(marks(range(20),{4:2},reset=(8,)),cfg)
        self.assertTrue(trace[6].allowed)
        self.assertFalse(trace[8].allowed)
        self.assertFalse(trace[-1].allowed)

    def test_manual_modes_and_fresh_flat_entry(self):
        a=[ReferenceMark(START,100,1)]
        closed=gate_trace(a,GateConfig(mode="CLOSED"))[0]
        opened=gate_trace(a,GateConfig(mode="OPEN"))[0]
        self.assertFalse(closed.allowed)
        self.assertTrue(opened.allowed)
        self.assertFalse(expansion_allowed({START:opened},START,0,1))
        self.assertTrue(expansion_allowed({START:opened},START,1,2))
        self.assertFalse(expansion_allowed({START:closed},START,1,2))
        for p,t in ((1,0),(-1,0),(-2,-1),(1,-1)):
            self.assertTrue(expansion_allowed({},START,p,t))
        self.assertFalse(expansion_allowed({},START,0,-1))

    def test_roundtrip_cost_and_gap_excluded(self):
        points=[SimpleNamespace(at=START+timedelta(minutes=i),price=100.,
                                 nav_nok=v,lots=p) for i,(v,p) in
                enumerate([(1000,0),(997,1),(1010,2),(1008,0),(1007,1),(1006,0)])]
        result=SimpleNamespace(points=points,events=[SimpleNamespace(kind="GAP_FLAT",at=points[4].at)])
        cfg=ReplayCostsV2(1.,4.,0.,1.,lot_step=1.,max_lots=3.)
        a=list(reference_marks(result,cfg))
        self.assertAlmostEqual(a[1].equity,995.98)
        self.assertEqual(a[3].completed_net,8.)
        self.assertIsNone(a[5].completed_net)
        self.assertTrue(a[5].reset)

    def test_invalid_configuration_and_clock(self):
        for kw in (dict(window=0),dict(attack=0),dict(mode="AI"),dict(threshold=float("nan"))):
            with self.assertRaises(ValueError):GateConfig(**kw)
        self.assertEqual(len(EXPLORATORY_CONFIGS),8)
        with self.assertRaises(ValueError):gate_trace(marks([1,2])[::-1],GateConfig())


    def test_mark_to_market_attack_can_open_without_completed_trades(self):
        cfg=GateConfig(window=2,attack=2,release=2,hold=0,threshold=1.,
                       winners=0,require_reference_flat=False,loss_episode_veto=False)
        series=[ReferenceMark(START+timedelta(minutes=i),v,1.)
                for i,v in enumerate((0,1,2,4,6,8,10,8,5,1,-2,-6))]
        trace=gate_trace(series,cfg)
        self.assertFalse(trace[3].allowed)
        self.assertTrue(trace[4].allowed)
        self.assertFalse(trace[-1].allowed)
        self.assertTrue(expansion_allowed({trace[4].at:trace[4]},trace[4].at,0,1,
                                         require_reference_flat=False))
        self.assertFalse(expansion_allowed({trace[4].at:trace[4]},trace[4].at,0,1))
        for i in range(1,len(series)+1):
            self.assertEqual(gate_trace(series[:i],cfg),trace[:i])

    def test_minute_grid_contains_paired_entry_policies(self):
        self.assertEqual(len(MINUTE_CONFIGS),20)
        self.assertEqual({c.window for c in MINUTE_CONFIGS},{2,5,10,15,20,30,45,60})
        self.assertTrue(any(c.winners==0 for c in MINUTE_CONFIGS))
        self.assertEqual(CLOCKS,("2m","3m","5m","10m","15m","30m","1h"))

    def test_independent_pure_replays_and_cache_match(self):
        # Synthetic fixture exercises genuine V3 decisions, not market performance.
        bars=[]
        for i in range(240):
            t=START+timedelta(hours=9,minutes=i)
            p=26000+100*sin(i/14)+i*.4
            bars.append(SimpleNamespace(bar_time=t.isoformat(),market_name="Tech100",
                        open=p-.3,high=p+1,low=p-1,close=p,volume=1.))
        bars=tuple(bars)
        costs=ReplayCostsV2(1.,4.,0.,0.,lot_step=1.,max_lots=3.,starting_nav_nok=1e6)
        for key in (LONG_KEY_V3_PRICE_HIST,SHORT_KEY_V3_PRICE_HIST):
            args=dict(bars=bars,costs=costs,strategy_key=key,timeframe="2m",
                      regime_timeframe="2m",exit_timeframe="2m")
            plain=replay_v3_strategy_v2(**args)
            cache={}
            ref,opened,_=compare(**args,config=GateConfig(mode="OPEN"),decision_cache=cache)
            self.assertEqual(ref,plain)
            self.assertEqual(opened,plain)
            _,closed,_=compare(**args,config=GateConfig(mode="CLOSED"),
                                reference=ref,decision_cache=cache)
            self.assertEqual(closed.trades,0)
            cfg=MINUTE_CONFIGS[1]
            _,cached,trace=compare(**args,config=cfg,reference=ref,decision_cache=cache)
            _,uncached,other=compare(**args,config=cfg,reference=ref)
            self.assertEqual(cached,uncached)
            self.assertEqual(trace,other)
            with self.assertRaises(ValueError):
                replay_v3_strategy_v2(**{**args,"timeframe":"3m"},decision_cache=cache)
            daily=run_day(**args,day=START.date(),configs=(cfg,))
            self.assertEqual(len(daily),1)
            self.assertTrue(daily[0]["partial"])
            self.assertEqual(len(summarize(daily)),1)
            empty={**daily[0],"entries":0,"base_entries":5}
            self.assertFalse(summarize([empty])[0]["eligible"])

if __name__=="__main__":unittest.main()

