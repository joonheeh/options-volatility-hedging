import sys,unittest
from pathlib import Path
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from events import extract
from audit_definitions import utc

def row(clock,bid_size=1,ask_size=1,flags=128,day='2025-04-07',iid=100):
    t=utc(day,clock)
    return dict(ts_recv=t,ts_event=t-pd.Timedelta(milliseconds=1),publisher_id=1,instrument_id=iid,action='A',flags=flags,sequence=1,bid_px_00=5000.,ask_px_00=5000.25,bid_sz_00=bid_size,ask_sz_00=ask_size)

def normal(day='2025-04-07',iid=100):
    return [row('15:20',day=day,iid=iid),row('15:29:59.500',2,2,day=day,iid=iid),row('15:44:59',3,3,day=day,iid=iid),row('15:46:04',4,3,day=day,iid=iid),row('15:46:05',4,4,day=day,iid=iid),row('15:50:01',5,5,day=day,iid=iid),row('15:59:59',6,6,day=day,iid=iid)]

class EventsTests(unittest.TestCase):
    def summary(self,rows,chunksize=100):return extract([pd.DataFrame(rows[i:i+chunksize]) for i in range(0,len(rows),chunksize)],'2025-04-07',100)[2]
    def test_exact_deadline_and_unchanged_age_rule(self):
        s=self.summary(normal());self.assertTrue(s['anchor_valid']);self.assertTrue(s['decision_valid'])
        self.assertEqual(s['execution_by_delay_seconds']['0']['wait_seconds'],0)
        self.assertEqual(s['execution_by_delay_seconds']['60']['wait_seconds'],5)
        self.assertEqual(s['execution_by_delay_seconds']['300']['wait_seconds'],1)
    def test_chunk_invariance(self):
        base=self.summary(normal())
        for n in [1,2,3,4]:self.assertEqual(self.summary(normal(),n),base)
    def test_same_timestamp_incomplete_invalidates_candidate(self):
        r=normal();r.insert(5,row('15:46:05',4,4,flags=0))
        self.assertIsNone(self.summary(r,1)['execution_by_delay_seconds']['60'])
    def test_first_eligible_not_later_better_state(self):
        r=normal();r.insert(3,row('15:46:01',8,8))
        self.assertEqual(self.summary(r)['execution_by_delay_seconds']['60']['wait_seconds'],1)
    def test_no_future_anchor_lookahead(self):
        r=[row('15:20'),row('15:30',2,2),row('15:59',3,3)]
        self.assertFalse(self.summary(r)['anchor_valid'])
    def test_unknown_age_and_no_events_during_wait(self):
        r=[row('15:20'),row('15:59')];s=self.summary(r)
        self.assertFalse(s['anchor_valid']);self.assertTrue(all(x is None for x in s['execution_by_delay_seconds'].values()))
    def test_identity_order_and_quality_guards(self):
        for bad in [[row('15:20',iid=101)], [row('15:21'),row('15:20')], [row('15:20',flags=128|4)]]:
            with self.assertRaises(ValueError):self.summary(bad,1)
    def test_event_after_deadline_rejected(self):
        r=normal();r[4]=row('15:46:05.000000001',4,4)
        self.assertIsNone(self.summary(r)['execution_by_delay_seconds']['60'])
if __name__=='__main__':unittest.main()
