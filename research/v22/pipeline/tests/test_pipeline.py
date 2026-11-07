import unittest,tempfile,json,sys,math
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from quotes import extract,clocks
from mbp_audit import normalize,snapshots,COLS
from scoring import score,validate,MODELS,TARGETS
from definitions_reader import Halt,sha,save
from run import Session
from replay import replay_paths,load_quotes
from core.smile import Surface
from core.black import price

BASE=pd.Timestamp('2025-05-02T19:45Z')
def row(t,i=1,b=100.,a=101.,bs=2,az=3,flags=128):
    time=BASE+pd.Timedelta(t,'s')
    return dict(ts_recv=time,ts_event=time-pd.Timedelta(1,'ms'),publisher_id=1,instrument_id=i,action='A',flags=flags,sequence=10,bid_px_00=b,ask_px_00=a,bid_sz_00=bs,ask_sz_00=az)

class Quotes(unittest.TestCase):
    def test_all_chunk_splits_equal_whole_file(self):
        data=pd.DataFrame([row(-3),row(-2,i=2),row(-1,b=100.25),row(0,b=100.5,flags=0),row(0,b=100.75),row(0,i=2,b=99.5),row(1,b=100.8),row(2,i=2,b=99.6)])
        times=[BASE,BASE+pd.Timedelta(1,'s'),BASE+pd.Timedelta(4,'s')]
        raw,done=normalize(data);want=snapshots(raw,done,times,[1,2,3]).sort_values(['decision_time','instrument_id']).reset_index(drop=True)
        for split in range(1,len(data)):
            got,_=extract([data.iloc[:split],data.iloc[split:]],[1,2,3],times)
            pd.testing.assert_frame_equal(got,want,check_dtype=False)
    def test_unchanged_side_not_refreshed(self):
        f,_=extract([pd.DataFrame([row(-3),row(-2,b=100.25),row(0,b=100.25)])],[1],[BASE])
        self.assertEqual(f.bid_age_seconds.iloc[0],2);self.assertTrue(pd.isna(f.ask_age_seconds.iloc[0]));self.assertTrue(pd.isna(f.both_sides_age_seconds.iloc[0]))
    def test_empty(self):
        f,s=extract([], [1,2],[BASE]);self.assertFalse(f.state_valid.any());self.assertEqual(s['rows'],0)
    def test_incomplete_at_decision(self):
        f,_=extract([pd.DataFrame([row(-2),row(-1,b=100.5,a=101.5),row(0,flags=0)])],[1],[BASE]);self.assertFalse(f.state_valid.iloc[0]);self.assertTrue(f.incomplete_event.iloc[0])
    def test_invalid_receive_order(self):
        with self.assertRaises(ValueError):extract([pd.DataFrame([row(0),row(-1)])],[1],[BASE])
    def test_unexpected_id(self):
        with self.assertRaises(ValueError):extract([pd.DataFrame([row(0,i=9)])],[1],[BASE])
    def test_no_completed_events(self):
        f,_=extract([pd.DataFrame([row(-1,flags=0),row(0,flags=0)])],[1,2],[BASE]);self.assertFalse(f.state_valid.any())
    def test_dst_and_exact_selected_clock(self):
        s={'execution_by_delay_seconds':{'0':{'timestamp':'2025-11-03T20:45Z'},'60':{'timestamp':'2025-11-03T20:46Z'},'300':{'timestamp':'2025-11-03T20:50:00.000543Z'}}}
        t=clocks('2025-11-03',s);self.assertEqual(t[0],pd.Timestamp('2025-11-03T20:45Z'));self.assertEqual(t[-1],pd.Timestamp(s['execution_by_delay_seconds']['300']['timestamp']))

def score_fixture():
    windows={};rows=[]
    for block in ['2025q2','2025q3','2025q4','2026q1','2026q2','2026q3']:
        for i in range(1,5):
            wid=block+'_w'+str(i)
            if wid=='2026q2_w1':continue
            windows[wid]=dict(block=block,path_days=['entry'+wid,'exit'+wid],targets=[dict(target=t,instrument_id=k+1) for k,t in enumerate(TARGETS)])
            for k,t in enumerate(TARGETS):
                for n,m in enumerate(MODELS):rows.append(dict(window_id=wid,block=block,target_k=t,instrument_id=k+1,model=m,entry_date='entry'+wid,exit_date='exit'+wid,net_error=(i+k)*(n+1),gross_error=(i+k)*(n+1)+1,turnover=1.,option_spread_cost=.2,futures_spread_cost=.3,fee_cost=.5,reconciliation_error=0.))
    return windows,pd.DataFrame(rows)

class Scoring(unittest.TestCase):
    def test_pass_and_equal_target_variance(self):
        w,d=score_fixture();s=score(d,w);self.assertEqual(s['status'],'scored')
        expected=d[d.model.eq('ssvi_strike')].groupby('target_k').net_error.var(ddof=1).mean()
        self.assertAlmostEqual(s['primary_contrasts'][0]['candidate_variance'],expected)
    def test_missing_one_model_rejected(self):
        w,d=score_fixture()
        with self.assertRaises(ValueError):score(d.iloc[1:],w)
    def test_wrong_contract_rejected(self):
        w,d=score_fixture();d.loc[0,'instrument_id']=999
        with self.assertRaises(ValueError):score(d,w)
    def test_single_target_failure_does_not_discard_others(self):
        w,d=score_fixture();d=d[~(d.target_k.eq(-.05)&d.window_id.eq('2026q2_w2'))];s=score(d,w)
        self.assertEqual(s['status'],'insufficient_coverage');self.assertIsNone(s['primary_contrasts']);self.assertEqual(s['coverage'][0]['valid_windows'],22);self.assertEqual(s['coverage'][1]['valid_windows'],23)
    def test_duplicate_rejected(self):
        w,d=score_fixture()
        with self.assertRaises(ValueError):score(pd.concat([d,d.iloc[:1]]),w)
    def test_nonfinite_rejected(self):
        w,d=score_fixture();d['net_error']=d.net_error.astype(float);d.loc[0,'net_error']=np.inf
        with self.assertRaises(ValueError):score(d,w)
    def test_empty(self):
        w,d=score_fixture();s=score(d.iloc[:0],w);self.assertIsNone(s['primary_contrasts'])

class Recovery(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.out=Path(self.tmp.name);self.s=Session(self.out);self.j=self.s.jobs[0]
    def tearDown(self):self.tmp.cleanup()
    def test_uncertain_attempt_never_retried(self):
        j=self.j;s=self.s;s.r['receipts'][j['node_key']]=dict(query=j['query'],status='request_started',estimated_usd=.1)
        with self.assertRaises(Halt):s.get(j)
        self.assertAlmostEqual(s.used(),.1)
    def test_downloaded_raw_missing_no_repurchase(self):
        j=self.j;self.s.r['receipts'][j['node_key']]=dict(query=j['query'],status='downloaded',estimated_usd=.1,raw_sha256='x')
        with self.assertRaises(Halt):self.s.get(j)
    def test_processed_compact_hash_then_raw_cleanup(self):
        s=self.s;j=self.j;raw,export=s.paths(j);raw.write_bytes(b'raw');export.write_bytes(b'export')
        s.r['receipts'][j['node_key']]=dict(query=j['query'],status='processed',estimated_usd=.1,raw_sha256=sha(raw),export_sha256=sha(export))
        self.assertTrue(s.verify(j));self.assertFalse(raw.exists());self.assertTrue(s.verify(j))
        export.write_bytes(b'changed')
        with self.assertRaises(Halt):s.verify(j)
    def test_cost_cap_blocks_before_purchase(self):
        s=self.s
        for e in s.r['estimates'].values():e['time_utc']=__import__('definitions_reader').now();e['estimated_usd']=1
        with self.assertRaises(Halt):s.budget()
    def test_oversize_blocks(self):
        s=self.s
        for e in s.r['estimates'].values():e['time_utc']=__import__('definitions_reader').now()
        s.r['estimates'][self.j['node_key']]['billable_bytes']=32*1024**2+1
        with self.assertRaises(Halt):s.budget()
    def test_paid_failure_reserves_once(self):
        s=self.s;j=self.j
        class API:
            def get_range(self,**kwargs):raise TimeoutError()
        class Client:timeseries=API()
        s.client=Client()
        for e in s.r['estimates'].values():e['time_utc']=__import__('definitions_reader').now()
        s.r['conditions'][j['day']]=dict(time_utc=__import__('definitions_reader').now(),values=[dict(date=j['day'],condition='available')])
        with patch.object(s,'estimate',return_value=s.r['estimates'][j['node_key']]):
            with self.assertRaises(Halt):s.get(j)
            with self.assertRaises(Halt):s.get(j)
        self.assertEqual(len(s.r['receipts']),1);self.assertEqual(s.r['receipts'][j['node_key']]['status'],'request_started')


def synthetic_window():
    from spec import load
    report,release,windows,jobs=load();wid=next(iter(windows));w=windows[wid];windows={wid:w};jobs=[j for j in jobs if j['window_id']==wid]
    frames=[];fs={};fits={};domains={}
    for dayno,day in enumerate(w['path_days']):
        t=pd.Timestamp(day+' 15:45',tz='America/New_York').tz_convert('UTC');f=5058.+dayno*2
        inv=pd.DataFrame(w['inventory']);inv['expiration']=pd.to_datetime(inv.expiration,utc=True,format='mixed');inv['tau']=(inv.expiration-t).dt.total_seconds()/(365*86400)
        ts=np.sort(inv.tau.unique());surface=Surface(ts,.04*ts,0.,0.);fits[day]={'flat':surface,'ssvi':surface};domains[day]=inv.groupby('tau').agg(low=('strike_price','min'),high=('strike_price','max'))
        for delay in [0,60,300]:
            stamp=t+pd.Timedelta(delay,'s');fs[(day,delay)]=dict(timestamp=stamp,wait_seconds=0,bid_px_00=f-.125,ask_px_00=f+.125,bid_sz_00=100,ask_sz_00=100)
            for row in inv.to_dict('records'):
                tau=(row['expiration']-stamp).total_seconds()/(365*86400);right='call' if row['instrument_class']=='C' else 'put';mid=float(price(f,row['strike_price'],tau,.2,math.exp(-.05*tau),right))
                frames.append(dict(row,date=day,window_id=wid,decision_time=stamp,ts_recv=stamp-pd.Timedelta(.1,'s'),future_mid=f,future_ts_recv=stamp-pd.Timedelta(.05,'s'),mid=mid,bid_px_00=mid-.005,ask_px_00=mid+.005,bid_sz_00=10,ask_sz_00=10,spread=.01,relative_spread=.01/mid,right=right,tau=tau,discount=math.exp(-.05*tau),valid=True,bounds_valid=True,calibration=True,heldout=row['heldout_strike'],otm=(row['strike_price']<f)==(right=='put'),receive_skew_seconds=.05))
    return pd.DataFrame(frames),fs,windows,fits,domains

class ReplayIntegration(unittest.TestCase):
    def test_four_models_ledger_and_no_reselection(self):
        q,f,w,fits,domains=synthetic_window();r,x,tr,delta=replay_paths(q,f,w,fits,domains,.05)
        self.assertTrue(x.empty);self.assertEqual(len(r),2160);self.assertLess(r.reconciliation_error.abs().max(),1e-7)
        primary=r[r.horizon.eq(5)&r.delay_seconds.eq(60)&~r.integer&r.fee_per_side.eq(2.5)]
        self.assertEqual(len(primary),20);validate(primary,w)
        p=primary.pivot(index='target_k',columns='model',values='net_error');self.assertTrue(np.allclose(p.flat,p.ssvi_strike));self.assertTrue(np.allclose(p.flat,p.own_iv,atol=1e-5))
    def test_bad_target_excludes_jointly_only_that_target(self):
        q,f,w,fits,domains=synthetic_window();target=next(iter(w.values()))['targets'][0]['instrument_id'];q.loc[q.instrument_id.eq(target),'valid']=False
        r,x,_,_=replay_paths(q,f,w,fits,domains,.05)
        self.assertFalse(r.instrument_id.eq(target).any());self.assertEqual(r.instrument_id.nunique(),4);self.assertTrue(x.instrument_id.eq(target).all())
    def test_size_failure_no_later_chasing(self):
        q,f,w,fits,domains=synthetic_window();first=next(iter(w.values()))['path_days'][0];f[(first,60)]['ask_sz_00']=0;f[(first,60)]['bid_sz_00']=0
        r,x,_,_=replay_paths(q,f,w,fits,domains,.05)
        self.assertTrue(r[r.horizon.eq(5)&r.delay_seconds.eq(60)].empty);self.assertFalse(r[r.horizon.eq(5)&r.delay_seconds.eq(0)].empty)
    def test_real_optimizer_and_resumable_fit_cache(self):
        from replay import fit_days
        q,_,w,_,_=synthetic_window();day=next(iter(w.values()))['path_days'][0];q=q[q.date.eq(day)]
        with tempfile.TemporaryDirectory() as out:
            fit,domains,metrics,fail=fit_days(q,out,'synthetic','historical_tick','test-only')
            self.assertIn(day,fit);self.assertFalse(fail);self.assertEqual(len(metrics),4)
            with patch('replay.calibrate',side_effect=AssertionError('cache should skip optimizer')):
                f2,d2,m2,x2=fit_days(q,out,'synthetic','historical_tick','test-only')
            self.assertEqual(len(m2),4)

class EndToEnd(unittest.TestCase):
    def test_compact_load_fit_score_and_restart(self):
        from spec import load
        from quotes import compact
        from replay import run
        from copy import deepcopy
        baseline,release,windows,jobs=load();wid=next(iter(windows));windows={wid:windows[wid]};w=windows[wid];jobs=[j for j in jobs if j['window_id']==wid];baseline=deepcopy(baseline)
        for n,day in enumerate(w['path_days']):
            for sel in baseline['daily_checkpoints'][day]['execution_by_delay_seconds'].values():
                sel['state'].update(mid=5058.+n,bid_px_00=5057.875+n,ask_px_00=5058.125+n,bid_sz_00=100,ask_sz_00=100)
        byid={x['instrument_id']:x for x in w['inventory']}
        class DB:
            class DBNStore:
                @staticmethod
                def from_file(p):return DB.DBNStore()
                def to_df(self,count):return [data.iloc[:3],data.iloc[3:]]
        with tempfile.TemporaryDirectory() as out:
            out=Path(out);receipts={}
            for j in jobs:
                summary=baseline['daily_checkpoints'][j['day']];times=clocks(j['day'],summary);f=summary['execution_by_delay_seconds']['0']['state']['mid'];events=[]
                for t in times:
                    for offset,size in [(-.2,2),(-.1,3)]:
                        for iid in map(int,j['query']['symbols']):
                            item=byid[iid];tau=(pd.Timestamp(item['expiration'])-t).total_seconds()/(365*86400);right='call' if item['instrument_class']=='C' else 'put';mid=float(price(f,item['strike_price'],tau,.2,math.exp(-.05*tau),right));spread=min(.01,mid*.01)
                            event=row(0,i=iid,b=mid-spread/2,a=mid+spread/2,bs=size,az=size);event['ts_recv']=t+pd.Timedelta(offset,'s');event['ts_event']=event['ts_recv']-pd.Timedelta(.001,'s');events.append(event)
                data=pd.DataFrame(events).sort_values('ts_recv',kind='stable').reset_index(drop=True)
                p=out/(j['node_key']+'.compact.zip');compact(DB,Path('synthetic'),j['query']['symbols'],times,p)
                receipts[j['node_key']]=dict(status='processed',export_sha256=sha(p))
            summary=run(out,baseline,windows,jobs,receipts,'synthetic-only')
            d=json.loads(summary.read_text());self.assertEqual(d['status'],'insufficient_coverage');self.assertEqual(len(d['variants']),5)
            self.assertGreater(len(pd.read_csv(out/'analysis/primary_results.csv.gz')),0)
            with patch('replay.calibrate',side_effect=AssertionError('restart refit')):
                run(out,baseline,windows,jobs,receipts,'synthetic-only')

if __name__=='__main__':unittest.main()
