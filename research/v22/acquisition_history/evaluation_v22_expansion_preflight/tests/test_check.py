import sys,unittest,tempfile,contextlib,io,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import check as p
from scope import utc

class Meta:
    def __init__(self):self.calls=[];self.degraded=None;self.fail_costs=0
    def get_dataset_condition(self,**q):
        self.calls.append(('condition',q));return [{'date':q['start_date'],'condition':'degraded' if q['start_date']==self.degraded else 'available'}]
    def get_cost(self,**q):
        self.calls.append(('cost',q))
        if self.fail_costs:self.fail_costs-=1;raise TimeoutError('PRIVATE_SECRET')
        return .01
    def get_billable_size(self,**q):self.calls.append(('size',q));return 1000
class Client:
    def __init__(self):self.metadata=Meta()
    @property
    def timeseries(self):raise AssertionError('Paid endpoint must never be accessed')

class Tests(unittest.TestCase):
    def test_scope_dates_dst_and_budget(self):
        d=p.validate();self.assertEqual(len(d['requests']),295)
        dates=[x for w in d['new_windows'] for x in w['path_days']]
        self.assertEqual(len(dates),len(set(dates)));self.assertEqual(len(dates),36)
        self.assertTrue(utc('2025-10-31','15:20').startswith('2025-10-31T19:20'))
        self.assertTrue(utc('2025-11-03','15:20').startswith('2025-11-03T20:20'))
        self.assertEqual(d['minimum_windows_per_target'],20);self.assertEqual(d['minimum_windows_per_target_per_block'],3)
        self.assertEqual(d['hard_total_cap_usd'],100)
        refresh=[j for j in d['requests'] if j['kind']=='existing_remaining_future']
        self.assertEqual(len(refresh),85)
        completed=json.loads((p.ROOT/'evidence/entry_discovery_report.json').read_text())
        self.assertFalse({j['day'] for j in refresh}&{x[:10] for x in completed['receipts']})
    def test_complete_and_resume_without_requery_or_paid_access(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            c=Client();out=Path(t)/'out';r=p.Preflight(c,out,sleeper=lambda _:None).run()
            self.assertTrue(r['complete']);self.assertEqual(len(r['conditions']),138)
            self.assertEqual(len(c.metadata.calls),295*2+138)
            self.assertFalse(r['acquisition_ready']);self.assertEqual(r['paid_downloads'],0)
            self.assertAlmostEqual(r['budget_screen']['known_total_excluding_new_window_options_usd'],4.672879796454+295*.01)
            count=len(c.metadata.calls);r=p.Preflight(c,out).run();self.assertEqual(len(c.metadata.calls),count)
            self.assertEqual(r['last_run_outcome'],'complete')
    def test_resume_limit_keeps_estimates(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            c=Client();out=Path(t)/'out';r=p.Preflight(c,out).run(1)
            self.assertFalse(r['complete']);self.assertEqual(len(r['estimates']),1)
            p.Preflight(c,out).run(1)
            self.assertEqual(sum(x[0]=='cost' for x in c.metadata.calls),2)
    def test_interrupt_preserves_partial_and_error_history(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            c=Client();out=Path(t)/'out';base=c.metadata.get_cost;calls=[]
            def interrupted(**q):
                calls.append(1)
                if len(calls)==2:raise KeyboardInterrupt()
                return base(**q)
            c.metadata.get_cost=interrupted;r=p.Preflight(c,out).run()
            self.assertEqual(len(r['estimates']),1);self.assertFalse(r['complete'])
            self.assertEqual(r['last_stop']['error_type'],'KeyboardInterrupt')
            self.assertTrue((Path(t)/'evaluation_v22_expansion_preflight_review.zip').exists())
            c.metadata.get_cost=base;r=p.Preflight(c,out).run(1)
            self.assertEqual(len(r['estimates']),2);self.assertTrue(r['errors'])
    def test_transient_metadata_retry_redacts_exception(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            c=Client();c.metadata.fail_costs=2;s=p.Preflight(c,Path(t)/'out',sleeper=lambda _:None);r=s.run(1)
            self.assertEqual(len(r['estimates']),1);self.assertEqual(len(r['errors']),2)
            self.assertNotIn('PRIVATE_SECRET',s.path.read_text())
    def test_degraded_dates_flagged_no_substitution(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            c=Client();c.metadata.degraded='2025-05-02';r=p.Preflight(c,Path(t)/'out').run(1)
            self.assertIn('2025-05-02',r['condition_flags']);self.assertFalse(r['acquisition_ready'])
    def test_expired_estimate_refreshed(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            c=Client();out=Path(t)/'out';s=p.Preflight(c,out);s.run(1)
            label=next(iter(s.r['estimates']));s.r['estimates'][label]['time_utc']='2000-01-01T00:00:00+00:00';s.checkpoint()
            n=sum(x[0]=='cost' for x in c.metadata.calls);r=p.Preflight(c,out).run(1)
            self.assertEqual(sum(x[0]=='cost' for x in c.metadata.calls),n+1)
            self.assertEqual(len(r['estimates']),1);self.assertTrue(p.fresh(r['estimates'][label]['time_utc']))
if __name__=='__main__':unittest.main()
