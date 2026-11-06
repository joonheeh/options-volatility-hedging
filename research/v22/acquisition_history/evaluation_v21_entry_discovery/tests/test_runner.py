import contextlib,io,json,tempfile,unittest,sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import run as r
from test_events import normal

class Meta:
    def __init__(self):self.calls=0;self.cost=.001
    def get_cost(self,**q):self.calls+=1;return self.cost
    def get_billable_size(self,**q):return 1000
    def get_dataset_condition(self,**q):return [{'date':q['start_date'],'condition':'available'}]
class Client:
    def __init__(self):self.metadata=Meta();self.timeseries=self;self.calls=[];self.fail=False
    def get_range(self,**q):
        assert q['schema']=='mbp-1' and q['stype_in']=='raw_symbol'
        self.calls.append(q)
        if self.fail:raise TimeoutError('PRIVATE_SECRET')
        j=next(j for j in r.validate()['entry_requests'] if j['query']['start']==q['start'])
        Path(q['path']).write_text(json.dumps(normal(j['day'],j['future_id']),default=str))
class DB:
    class DBNStore:
        @staticmethod
        def from_file(path):return SimpleNamespace(to_df=lambda **kw:iter([pd.DataFrame(json.loads(Path(path).read_text()))]))
def selected_fake(*a,**k):return dict(status='failed',reason='fixture')

class RunnerTests(unittest.TestCase):
    def session(self,out,c=None):
        s=r.Session(c or Client(),out,sleeper=lambda _:None)
        for j in s.all_jobs:s.r['estimates'][j['label']]=dict(estimated_usd=.001,billable_bytes=1000,time_utc=r.now())
        s.checkpoint();return s
    def test_exact_scope(self):
        d=r.validate();self.assertEqual(len(d['entry_requests']),17)
        self.assertTrue(all(j['query']['stype_in']=='raw_symbol' for j in d['entry_requests']))
        self.assertFalse(any(j['day']=='2026-04-06' for j in d['entry_requests']))
    def test_budget_disk_and_nonentry_prevent_paid_calls(self):
        with tempfile.TemporaryDirectory() as t:
            s=self.session(t);j=s.jobs[0];s.client.metadata.cost=20
            with self.assertRaises(r.Halt):s.get(j)
            s.client.metadata.cost=.001
            with patch.object(r.shutil,'disk_usage',return_value=SimpleNamespace(free=1)):
                with self.assertRaises(r.Halt):s.get(j)
            with self.assertRaises(r.Halt):s.get(s.all_jobs[1])
            self.assertEqual(s.client.calls,[])
    def test_uncertain_paid_attempt_never_retried(self):
        with tempfile.TemporaryDirectory() as t:
            c=Client();s=self.session(t,c);c.fail=True
            with self.assertRaises(r.Halt):s.get(s.jobs[0])
            s2=r.Session(c,t)
            with self.assertRaises(r.Halt):s2.get(s2.jobs[0])
            self.assertEqual(len(c.calls),1);self.assertNotIn('PRIVATE_SECRET',s.path.read_text())
            self.assertAlmostEqual(s2.used(),3.351619210075+.001)
    def test_local_processing_and_resume_no_repurchase(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()),patch.object(r,'select_window',selected_fake):
            c=Client();out=Path(t)/'out';s=self.session(out,c);raw=s.get(s.jobs[0])
            class NoNetwork:
                def __getattr__(self,n):raise AssertionError('Unexpected network '+n)
            s2=r.execute(NoNetwork(),DB,out,'unused',local_only=True)
            self.assertFalse(raw.exists());self.assertEqual(len(c.calls),1)
            self.assertEqual(s2.r['receipts'][s.jobs[0]['label']]['status'],'processed')
            r.execute(NoNetwork(),DB,out,'unused',local_only=True)
            self.assertEqual(len(c.calls),1)
            r.execute(c,DB,out,'unused',download=True,max_days=1)
            self.assertEqual(len(c.calls),2)
    def test_changed_export_stops_before_metadata_or_paid_request(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()),patch.object(r,'select_window',selected_fake):
            c=Client();out=Path(t)/'out';s=self.session(out,c);r.process_one(s,DB,s.jobs[0])
            (out/s.r['receipts'][s.jobs[0]['label']]['export']).write_bytes(b'changed')
            before=c.metadata.calls
            with self.assertRaises(r.Halt):r.execute(c,DB,out,'unused',download=True)
            self.assertEqual(c.metadata.calls,before);self.assertEqual(len(c.calls),1)
    def test_metadata_retries_are_persisted(self):
        with tempfile.TemporaryDirectory() as t:
            s=self.session(t);calls=[]
            def unstable(**kw):
                calls.append(1)
                if len(calls)<3:raise TimeoutError('PRIVATE_SECRET')
                return .1
            s.client.metadata.get_cost=unstable
            self.assertEqual(s.metadata('get_cost','fixture'),.1)
            self.assertEqual(len(s.r['errors']),2);self.assertNotIn('PRIVATE_SECRET',s.path.read_text())
    def test_selected_options_are_estimated_only(self):
        with tempfile.TemporaryDirectory() as t:
            s=self.session(t);seen=[]
            def cost(**q):seen.append(q);return .001
            s.client.metadata.get_cost=cost
            w=dict(window_id='fixture',path_days=['2025-04-07','2025-04-08'],inventory=[{'instrument_id':123},{'instrument_id':456}])
            r.option_estimates(s,[w])
            self.assertEqual(s.client.calls,[])
            self.assertEqual(len(seen),2)
            self.assertTrue(all(q['stype_in']=='instrument_id' and q['symbols']==['123','456'] for q in seen))
            self.assertFalse(s.r['cost_screen']['option_acquisition_ready'])
            self.assertEqual(s.r['cost_screen']['selected_option_requests'],2)
    def test_complete_pilot_never_buys_option_or_nonentry_data(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()),patch.object(r,'select_window',selected_fake):
            c=Client();out=Path(t)/'out';self.session(out,c)
            s=r.execute(c,DB,out,'unused',download=True)
            self.assertEqual(len(c.calls),17);self.assertTrue(s.r['complete'])
            self.assertEqual(s.r['cost_screen']['selected_option_requests'],0)
            self.assertFalse(s.r['cost_screen']['option_acquisition_ready'])
            r.execute(c,DB,out,'unused',download=True)
            self.assertEqual(len(c.calls),17)
if __name__=='__main__':unittest.main()
