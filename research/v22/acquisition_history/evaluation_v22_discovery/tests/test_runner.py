import contextlib,io,json,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import run as r
from test_events import normal


def definitions(q):
    day=q['start'][:10];w=next(w for w in r.validate()[0]['new_windows'] if day in w['path_days'])
    base=dict(ts_recv=day+'T12:00:00Z',unit_of_measure_qty=50,currency='USD',exchange='XCME',leg_count=0,security_update_action='A',publisher_id=1,underlying_id=100,underlying=w['future'])
    if q['stype_in']=='raw_symbol':return [dict(**base,instrument_id=100,raw_symbol=w['future'],expiration='2027-01-01T21:00:00Z',strike_price=0,instrument_class='F',cfi='FXXXXX',asset='ES',security_type='FUT')]
    rows=[]
    for days in [14,28,42]:
        expiry=str(pd.Timestamp(w['entry_date']+'T21:00Z')+pd.Timedelta(days=days))
        for k in range(4400,5601,10):
            for right in ['C','P']:
                iid=1000+len(rows)
                rows.append(dict(**base,instrument_id=iid,raw_symbol=str(iid),expiration=expiry,strike_price=k,instrument_class=right,cfi='OCEFPS' if right=='C' else 'OPEFPS',asset='EW',security_type='OOF'))
    return rows

class Meta:
    def __init__(self):self.cost=.001;self.calls=[];self.degraded=None;self.fail=0
    def get_cost(self,**q):
        self.calls.append(('cost',q))
        if self.fail:self.fail-=1;raise TimeoutError('PRIVATE_SECRET')
        return self.cost
    def get_billable_size(self,**q):self.calls.append(('size',q));return 1000
    def get_dataset_condition(self,**q):
        self.calls.append(('condition',q));return [dict(date=q['start_date'],condition='degraded' if q['start_date']==self.degraded else 'available')]
class Client:
    def __init__(self):self.metadata=Meta();self.timeseries=self;self.calls=[];self.fail=None
    def get_range(self,**q):
        assert q['schema']=='definition' or q['schema']=='mbp-1' and q['stype_in']=='raw_symbol'
        self.calls.append(q)
        if self.fail:raise self.fail('PRIVATE_SECRET')
        rows=definitions(q) if q['schema']=='definition' else normal(q['start'][:10],100)
        Path(q['path']).write_text(json.dumps(rows,default=str))
class DB:
    class DBNStore:
        @staticmethod
        def from_file(path):return SimpleNamespace(to_df=lambda **kw:iter([pd.DataFrame(json.loads(Path(path).read_text()))]))
class NoNetwork:
    def __getattr__(self,n):raise AssertionError('Unexpected network '+n)

class RunnerTests(unittest.TestCase):
    def session(self,out,c=None):
        s=r.Session(c or Client(),out,sleeper=lambda _:None)
        for j in s.plan['requests']:s.r['estimates'][j['label']]=dict(**j,estimated_usd=.001,billable_bytes=1000,time_utc=r.now())
        s.checkpoint();return s
    def test_exact_paid_scope_and_budget_carry(self):
        d,p,b=r.validate();self.assertEqual(len(d['paid_requests']),78)
        self.assertEqual(sum(j['query']['schema']=='definition' for j in d['paid_requests']),72)
        self.assertEqual(sum(j['kind']=='additional_future' for j in d['paid_requests']),6)
        self.assertAlmostEqual(d['expected_stage_cost_usd'],1.876785017545)
        self.assertAlmostEqual(d['prior_reserved_or_completed_usd'],4.672879796454)
        self.assertFalse(set(j['day'] for j in d['paid_requests'])&set(j['day'] for j in p['requests'] if j['kind'].startswith('existing')))
    def test_full_pipeline_and_repeat_without_repurchase(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            c=Client();out=Path(t)/'out';self.session(out,c)
            s=r.execute(c,DB,out,download=True)
            self.assertTrue(s.r['complete']);self.assertEqual(len(c.calls),78)
            self.assertEqual(len(s.r['daily_checks']),36);self.assertEqual(len(s.r['option_estimates']),36)
            self.assertEqual(s.r['inventory_summary']['new_definition_valid_windows'],6)
            self.assertFalse(s.r['cost_screen']['option_acquisition_ready'])
            self.assertAlmostEqual(s.r['cost_screen']['projected_total_for_selected_windows_usd'],4.672879796454+.295+.036)
            count=len(c.metadata.calls);again=r.execute(c,DB,out,download=True)
            self.assertTrue(again.r['complete']);self.assertEqual(len(c.calls),78);self.assertEqual(len(c.metadata.calls),count)
            self.assertFalse(list(out.glob('*.dbn')))
    def test_uncertain_paid_attempt_and_keyboard_interrupt_not_retried(self):
        for exc in [TimeoutError,KeyboardInterrupt]:
            with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
                c=Client();s=self.session(Path(t)/'out',c);c.fail=exc
                with self.assertRaises(r.Halt):s.get(s.jobs[0])
                s2=r.execute(c,DB,s.out,download=True)
                self.assertEqual(len(c.calls),1);self.assertEqual(s2.r['last_run_outcome'],'paused')
                self.assertAlmostEqual(s2.stage_used(),.001);self.assertNotIn('PRIVATE_SECRET',s2.path.read_text())
                self.assertTrue((Path(t)/'evaluation_v22_discovery_review.zip').exists())
    def test_downloaded_local_recovery_no_api_and_no_duplicate(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            c=Client();s=self.session(Path(t)/'out',c);j=s.jobs[0];raw=s.get(j)
            s2=r.execute(NoNetwork(),DB,s.out,local_only=True)
            self.assertFalse(raw.exists());self.assertEqual(s2.r['receipts'][j['label']]['status'],'processed')
            r.execute(c,DB,s.out,download=True,max_requests=1);self.assertEqual(len(c.calls),2)
    def test_budget_disk_condition_and_scope_guards(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            c=Client();s=self.session(t,c);j=s.jobs[0];c.metadata.cost=4
            with self.assertRaises(r.Halt):s.get(j)
            c.metadata.cost=.001;s=self.session(t,c)
            with patch.object(r.shutil,'disk_usage',return_value=SimpleNamespace(free=1)):
                with self.assertRaises(r.Halt):s.get(j)
            c.metadata.degraded=j['day']
            with self.assertRaises(r.Halt):s.get(j)
            bad=next(x for x in s.plan['requests'] if x['kind']=='existing_selected_options')
            with self.assertRaises(r.Halt):s.get(bad)
            self.assertEqual(c.calls,[])
    def test_changed_export_stops_before_network(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            c=Client();s=self.session(Path(t)/'out',c);j=s.jobs[0];s.process(DB,j);s.export_path(j).write_bytes(b'changed')
            count=len(c.metadata.calls);s2=r.execute(c,DB,s.out,download=True)
            self.assertEqual(s2.r['last_run_outcome'],'paused');self.assertEqual(len(c.metadata.calls),count);self.assertEqual(len(c.calls),1)
    def test_parser_error_keeps_raw_reservation(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            c=Client();s=self.session(t,c);j=s.jobs[0];raw=s.get(j)
            with patch.object(r,'compact_definitions',side_effect=r.Halt('Unknown definition action')):
                with self.assertRaises(r.Halt):s.process(DB,j)
            self.assertTrue(raw.exists());self.assertEqual(s.r['receipts'][j['label']]['status'],'downloaded')
            s.process(DB,j);self.assertEqual(len(c.calls),1)
    def test_binding_prevents_output_switch_and_missing_report(self):
        with tempfile.TemporaryDirectory() as t:
            parent=Path(t)/'parent';parent.mkdir();out=Path(t)/'out';r.bind(parent,out)
            with self.assertRaises(r.Halt):r.bind(parent,Path(t)/'other')
            (out/'expanded_discovery_report.json').unlink()
            with self.assertRaises(r.Halt):r.bind(parent,out)
    def test_metadata_retry_redaction_and_stale_refresh(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            c=Client();s=self.session(t,c);j=s.jobs[0];s.r['estimates'][j['label']]['time_utc']='2000-01-01T00:00:00Z';c.metadata.fail=2
            s.refresh_remaining();self.assertEqual(len(s.r['errors']),2);self.assertNotIn('PRIVATE_SECRET',s.path.read_text())
            self.assertTrue(r.fresh(s.r['estimates'][j['label']]))
if __name__=='__main__':unittest.main()
