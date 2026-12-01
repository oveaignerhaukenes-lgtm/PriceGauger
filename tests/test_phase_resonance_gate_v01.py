from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from phase_resonance_gate_v01 import (
    GateConfig, ReferenceMark, gate_trace, expansion_allowed, reference_marks,
    EXPLORATORY_CONFIGS,
)
from strategy_lab_v2_replay import ReplayCostsV2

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

if __name__=="__main__":unittest.main()
