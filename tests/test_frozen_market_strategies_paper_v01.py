import unittest
from datetime import datetime,date,timedelta,timezone
from types import SimpleNamespace
from frozen_market_strategies_paper_v01 import CANDIDATES,evaluate,replay_day,boundaries,summarize,_second,_er

class FrozenMarketTests(unittest.TestCase):
    def test_short_range_and_roc(self):
        c=CANDIDATES[0]
        self.assertTrue(evaluate(c,[100,101,102,103,104,120,140]))
        self.assertFalse(evaluate(c,[100,101,102,103,104,105,106]))
        self.assertIsNone(evaluate(c,[100]*7))
        self.assertIsNone(evaluate(c,[100,101]))
    def test_second_difference(self):
        self.assertAlmostEqual(_second([100,101,102,103,104],2,_er),0)
    def test_direction_and_phase(self):
        self.assertEqual([c.side for c in CANDIDATES],["SHORT","SHORT","LONG","LONG"])
        self.assertEqual(CANDIDATES[2].phase,2)
        self.assertEqual([c.hold_minutes for c in CANDIDATES],[30,15,15,30])
    def test_causal_bbo_replay(self):
        day=date(2026,11,30)
        start=boundaries(day)[0]
        # Smooth, rapidly rising mid price; ROC10 > 26.
        quotes=[]
        for i in range(-3600,3600):
            p=27000+i*.06
            quotes.append(SimpleNamespace(at=start+timedelta(seconds=i),bid=p-1,ask=p+1,mid=p))
        early=replay_day(quotes,day,asof=start+timedelta(seconds=10),delay_s=5)
        self.assertEqual(next(r for r in early if r.model=="M-S30").status,"PENDING_ENTRY")
        full=replay_day(quotes,day,asof=start+timedelta(minutes=34),delay_s=5,extra_points=2)
        row=next(r for r in full if r.model=="M-S30")
        self.assertEqual(row.status,"COMPLETED")
        self.assertEqual(row.entry_at,start+timedelta(seconds=15))
        self.assertEqual(row.exit_at,row.entry_at+timedelta(minutes=30))
        self.assertAlmostEqual(row.net,-112)
        self.assertEqual(row.spread,2)
        self.assertTrue(all(r.model!="M-L15-US" for r in full))
        self.assertEqual(summarize(full)[0]["completed"],1)
        gap=[q for q in quotes if not start+timedelta(minutes=5)<q.at<start+timedelta(minutes=6)]
        missing=replay_day(gap,day,asof=start+timedelta(minutes=34),delay_s=5)
        self.assertEqual(next(r for r in missing if r.model=="M-S30").status,"GAP_OR_BOUNDARY")
    def test_missing_future_not_credited(self):
        day=date(2026,11,30);start=boundaries(day)[0]
        rows=replay_day([],day,asof=start+timedelta(minutes=36))
        self.assertTrue(rows)
        self.assertTrue(all(r.status=="UNKNOWN_FEATURE" and r.net is None for r in rows))
        self.assertTrue(all(s["completed"]==0 for s in summarize(rows)))
