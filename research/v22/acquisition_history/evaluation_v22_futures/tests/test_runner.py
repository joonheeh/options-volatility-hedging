import contextlib,io,json,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import run as r
from test_events import normal
from events import compact
class Meta:
    def __init__(self):self.calls=[];self.override=None;self.degraded=None;self.fail=0
    def get_cost(self,**q):
        self.calls.append(('cost',q))
        if self.fail:self.fail-=1;raise TimeoutError('PRIVATE_SECRET')
        return self.override if self.override is not None else .01+.001*len(q['symbols'])
    def get_billable_size(self,**q):self.calls.append(('size',q));return len(q['symbols'])*300000
    def get_dataset_condition(self,**q):self.calls.append(('condition',q));return [dict(date=q['start_date'],condition='degraded' if q['start_date']==self.degraded else 'available')]
class Client:
    def __init__(self):self.metadata=Meta();self.timeseries=self;self.calls=[];self.fail=None
    def get_range(self,**q):
        assert q['schema']=='mbp-1' and q['stype_in']=='raw_symbol'
        self.calls.append(q)
        if self.fail:raise self.fail('PRIVATE_SECRET')
        j=next(j for j in r.validate()[0]['paid_requests'] if j['query']['start']==q['start'])
        Path(q['path']).write_text(json.dumps(normal(j['day'],j['future_id']),default=str))
class DB:
    class DBNStore:
        @staticmethod
        def from_file(path):return SimpleNamespace(to_df=lambda **kw:iter([pd.DataFrame(json.loads(Path(path).read_text()))]))
class NoNetwork:
    def __getattr__(self,k):raise AssertionError('Unexpected network '+k)

class RunnerTests(unittest.TestCase):
    def prior(self,base):
        # Dependency injection for verified parent I/O; actual parent verification is checked separately against supplied files.
        out=Path(base)/'prior';out.mkdir();prior={};doc=r.validate()[0]
        for j in doc['all_future_days']:
            if j['day'] not in doc['prior_futures']:continue
            raw=out/(j['day']+'.json');raw.write_text(json.dumps(normal(j['day'],j['future_id']),default=str));p=out/(j['day']+'.zip')
            summary=compact(DB,raw,j['day'],j['future_id'],p);prior[j['day']]=dict(path=p,sha256=r.sha(p),summary=summary);raw.unlink()
        return prior
    def session(self,out,prior,c=None,price=True):
        c=c or Client();s=r.Session(c,out,prior,sleeper=lambda _:None)
        for j in s.jobs:s.r['future_estimates'][j['label']]=dict(query=j['query'],estimated_usd=.011,billable_bytes=300000,time_utc=r.now())
        for p in s.doc['option_parents']:
            q=p['query'];s.r['option_nodes'][p['label']+'__r']=dict(query=q,estimated_usd=.01+.001*len(q['symbols']),billable_bytes=len(q['symbols'])*300000,time_utc=r.now())
        s.checkpoint()
        if price:s.price_all()
        return s
    def test_exact_scope_excludes_existing_and_never_buys_options(self):
        d,old,new=r.validate();self.assertEqual(len(d['paid_requests']),115)
        self.assertFalse({j['day'] for j in d['paid_requests']}&set(d['prior_futures']))
        self.assertEqual(len(d['option_parents']),138);self.assertEqual(d['prior_reserved_or_completed_usd'],6.549664813999)
    def test_full_stage_resume_and_futures_coverage(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            prior=self.prior(t);c=Client();out=Path(t)/'out';self.session(out,prior,c)
            s=r.execute(c,DB,out,prior,download=True)
            self.assertTrue(s.r['complete']);self.assertEqual(len(c.calls),115);self.assertEqual(s.r['future_coverage']['processed_dates'],138)
            self.assertEqual(s.r['future_coverage']['primary_60_second_valid_windows'],23);self.assertTrue(s.r['future_coverage']['future_only_gate_satisfied'])
            self.assertEqual(s.r['future_coverage']['primary_valid_by_block']['2026q2'],3);self.assertTrue(s.r['batch_prices_complete_and_fresh'])
            self.assertGreater(s.r['cost_screen']['option_batch_requests'],138);self.assertFalse(s.r['option_acquisition_ready'])
            count=len(c.metadata.calls);again=r.execute(c,DB,out,prior,download=True)
            self.assertTrue(again.r['complete']);self.assertEqual(len(c.calls),115);self.assertEqual(len(c.metadata.calls),count)
            self.assertFalse(list(out.glob('*.dbn')))
            # A missing future execution affects the whole window, without inventing an alternative date.
            prior[next(iter(prior))]['summary']['execution_by_delay_seconds']['60']=None;s.coverage()
            self.assertEqual(s.r['future_coverage']['primary_60_second_valid_windows'],22)
    def test_uncertain_paid_timeout_and_interrupt_no_retry(self):
        for exc in [TimeoutError,KeyboardInterrupt]:
            with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
                prior=self.prior(t);c=Client();s=self.session(Path(t)/'out',prior,c);c.fail=exc
                with self.assertRaises(r.Halt):s.get(s.jobs[0])
                calls=len(c.metadata.calls);s2=r.execute(c,DB,s.out,prior,download=True)
                self.assertEqual(len(c.calls),1);self.assertEqual(len(c.metadata.calls),calls);self.assertAlmostEqual(s2.used(),.011)
                self.assertNotIn('PRIVATE_SECRET',s2.path.read_text());self.assertEqual(s2.r['last_run_outcome'],'paused')
    def test_local_recovery_limit_and_corrupt_export_diagnostic(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            prior=self.prior(t);c=Client();s=self.session(Path(t)/'out',prior,c);j=s.jobs[0];raw=s.get(j)
            s2=r.execute(NoNetwork(),DB,s.out,prior,local_only=True);self.assertFalse(raw.exists());self.assertEqual(s2.r['processed_futures'],1)
            r.execute(c,DB,s.out,prior,download=True,max_requests=1);self.assertEqual(len(c.calls),2)
            s.export_path(j).write_bytes(b'corrupted');count=len(c.metadata.calls);s3=r.execute(c,DB,s.out,prior,download=True)
            self.assertEqual(s3.r['last_run_outcome'],'paused');self.assertEqual(len(c.metadata.calls),count);self.assertTrue(s3.r['bundle_issues'])
    def test_budget_disk_condition_scope_and_retry_guards(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            prior=self.prior(t);c=Client();s=self.session(Path(t)/'out',prior,c);j=s.jobs[0];c.metadata.override=20
            with self.assertRaises(r.Halt):s.get(j)
            c.metadata.override=None;s=self.session(s.out,prior,c)
            with patch.object(r.shutil,'disk_usage',return_value=SimpleNamespace(free=1)):
                with self.assertRaises(r.Halt):s.get(j)
            c.metadata.degraded=j['day']
            with self.assertRaises(r.Halt):s.get(j)
            with self.assertRaises(r.Halt):s.get(s.doc['option_parents'][0])
            self.assertEqual(c.calls,[])
            c.metadata.fail=2;c.metadata.degraded=None;s.r['future_estimates'][j['label']]['time_utc']='2000-01-01T00:00:00Z'
            s.estimate('future_estimates',j['label'],j['query']);self.assertEqual(len(s.r['errors']),2);self.assertNotIn('PRIVATE_SECRET',s.path.read_text())
    def test_binding_prevents_duplicate_output_or_missing_report(self):
        with tempfile.TemporaryDirectory() as t:
            parent=Path(t)/'parent';parent.mkdir();out=Path(t)/'out';out.mkdir();r.bind(parent,out)
            with self.assertRaises(r.Halt):r.bind(parent,Path(t)/'other')
            with self.assertRaises(r.Halt):r.bind(parent,out)
    def test_metadata_only_and_stale_leaf_refresh(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            prior=self.prior(t);c=Client();s=self.session(Path(t)/'out',prior,c)
            key=next(iter(s.r['option_partitions']));node=s.r['option_partitions'][key][0]['node_key'];s.r['option_nodes'][node]['time_utc']='2000-01-01T00:00:00Z';s.checkpoint()
            s2=r.execute(c,DB,s.out,prior,download=False)
            self.assertTrue(s2.r['batch_prices_complete_and_fresh']);self.assertEqual(c.calls,[]);self.assertFalse(s2.r['complete'])
if __name__=='__main__':unittest.main()
