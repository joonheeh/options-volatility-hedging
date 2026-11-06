import contextlib,importlib.util,io,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pandas as pd
R=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('stage',R/'run.py');p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)

def row(symbol='ESM5',iid=100,stamp='2025-04-07T00:00:00Z',action='A',option=False):
    return dict(ts_recv=stamp,instrument_id=iid,raw_symbol='EW TEST' if option else symbol,expiration='2025-06-01T20:00:00Z',strike_price=5000.,instrument_class='C' if option else 'F',cfi='OCEFPS' if option else 'FXXXXX',asset='EW' if option else 'ES',underlying_id=100,underlying=symbol,unit_of_measure_qty=50,currency='USD',exchange='XCME',leg_count=0,security_type='OOF' if option else 'FUT',security_update_action=action,publisher_id=1)
class Meta:
    def __init__(self):self.calls=0;self.cost=.001
    def get_cost(self,**q):self.calls+=1;return self.cost
    def get_billable_size(self,**q):return 1000
    def get_dataset_condition(self,**q):return [{'date':q['start_date'],'condition':'available'}]
class Client:
    def __init__(self):self.metadata=Meta();self.timeseries=self;self.calls=[];self.fail=False
    def get_range(self,**q):
        assert q['schema']=='definition';self.calls.append(q)
        if self.fail:raise TimeoutError('PRIVATE_SECRET')
        day=q['start'][:10];symbol=q['symbols'][0] if q['stype_in']=='raw_symbol' else 'ESM5'
        data=[row(symbol=symbol,stamp=day+'T00:00:00Z',iid=101 if q['stype_in']=='parent' else 100,option=q['stype_in']=='parent')]
        Path(q['path']).write_text(json.dumps(data))
class DBN:
    @staticmethod
    def from_file(raw):return SimpleNamespace(to_df=lambda **kw:iter([pd.DataFrame(json.loads(Path(raw).read_text()))]))
DB=SimpleNamespace(DBNStore=DBN)

class Tests(unittest.TestCase):
    def test_scope(self):
        d,m=p.validate();self.assertEqual(len(d['requests']),204)
        self.assertTrue(all(j['query']['schema']=='definition' for j in d['requests']))
        self.assertFalse(set(d['excluded_window']['path_days'])&{j['query']['start'][:10] for j in d['requests']})
    def session(self,t,c=None):
        s=p.Session(c or Client(),Path(t),sleeper=lambda _:None)
        for j in s.jobs:s.r['estimates'][j['label']]=dict(estimated_usd=.001,billable_bytes=1000,time_utc=p.now())
        return s
    def test_budget_and_disk_prevent_paid_call(self):
        with tempfile.TemporaryDirectory() as t:
            s=self.session(t);s.client.metadata.cost=5
            with self.assertRaises(p.Halt):s.get(s.jobs[0])
            self.assertEqual(s.client.calls,[])
            s.client.metadata.cost=.001
            with patch.object(p.shutil,'disk_usage',return_value=SimpleNamespace(free=1)):
                with self.assertRaises(p.Halt):s.get(s.jobs[0])
            self.assertEqual(s.client.calls,[])
    def test_uncertain_download_never_retried(self):
        with tempfile.TemporaryDirectory() as t:
            s=self.session(t);s.client.fail=True
            with self.assertRaises(p.Halt):s.get(s.jobs[0])
            self.assertAlmostEqual(s.used(),.001)
            s2=p.Session(s.client,t,sleeper=lambda _:None)
            with self.assertRaises(p.Halt):s2.get(s2.jobs[0])
            self.assertEqual(len(s.client.calls),1)
            self.assertNotIn('PRIVATE_SECRET',s.path.read_text())
    def test_downloaded_resume_and_commit(self):
        with tempfile.TemporaryDirectory() as t:
            s=self.session(t);j=s.jobs[0];raw=s.get(j)
            s2=p.Session(s.client,t,sleeper=lambda _:None);self.assertEqual(s2.get(j),raw)
            export=Path(t)/'test.csv.gz';pd.DataFrame({'a':[1]}).to_csv(export,index=False)
            s2.commit(j,export);self.assertFalse(raw.exists());self.assertIsNone(s2.get(j));self.assertEqual(len(s.client.calls),1)
            export.write_bytes(b'changed')
            with self.assertRaises(p.Halt):s2.get(j)
    def test_metadata_backoff_and_persistent_errors(self):
        with tempfile.TemporaryDirectory() as t:
            s=self.session(t);calls=[]
            def unstable(**q):
                calls.append(1)
                if len(calls)<3:raise TimeoutError('PRIVATE_SECRET')
                return .01
            s.client.metadata.get_cost=unstable
            self.assertEqual(s.metadata('get_cost','test'),.01)
            s2=p.Session(s.client,t);self.assertEqual(len(s2.r['errors']),2)
            self.assertNotIn('PRIVATE_SECRET',s.path.read_text())
    def test_asof_delete_and_chunk_boundary(self):
        chunks=[pd.DataFrame([row(iid=1),row(iid=2)]),pd.DataFrame([row(iid=1,stamp='2025-04-07T19:20:00Z',action='D'),row(iid=2,stamp='2025-04-07T19:31:00Z',action='D')])]
        db=SimpleNamespace(DBNStore=SimpleNamespace(from_file=lambda _:SimpleNamespace(to_df=lambda **kw:iter(chunks))))
        d=p.compact_definitions(db,'unused','2025-04-07').set_index('instrument_id')
        self.assertEqual(d.loc[1,'security_update_action'],'D');self.assertEqual(d.loc[2,'security_update_action'],'A')
    def test_incremental_runner_no_duplicate_downloads(self):
        with tempfile.TemporaryDirectory() as t,contextlib.redirect_stdout(io.StringIO()):
            c=Client();out=Path(t)/'out'
            s=p.execute(c,DB,out,download=True,max_days=1,sleeper=lambda _:None)
            self.assertEqual(len(c.calls),2);self.assertEqual(len(s.r['daily_checks']),1)
            s=p.execute(c,DB,out,download=True,max_days=1,sleeper=lambda _:None)
            self.assertEqual(len(c.calls),4);self.assertEqual(len(s.r['daily_checks']),2)
            self.assertTrue((Path(t)/'evaluation_v2_definitions_review.zip').exists())
    def test_wrong_future_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            out=Path(t);pd.DataFrame([row(symbol='ESU5')]).to_csv(out/'2025-04-07_future_definition.csv.gz',index=False)
            pd.DataFrame([row(option=True)]).to_csv(out/'2025-04-07_option_definitions.csv.gz',index=False)
            with self.assertRaises(p.Halt):p.check_day(out,'2025-04-07','ESM5')
if __name__=='__main__':unittest.main()
