"""Bounded, receipted option acquisition and resumable offline replay."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,fcntl,json,math,os,shutil,sys,threading,time,zipfile,importlib.metadata
from definitions_reader import Halt,sha,save,now,error_info
from quotes import compact,read_export,clocks
from spec import ROOT,load

class Session:
    def __init__(self,out,client=None):
        self.baseline,self.release,self.windows,self.jobs=load();self.out=Path(out);self.out.mkdir(parents=True,exist_ok=True);self.client=client
        self.identity=sha(ROOT/'SOURCE_SHA256.json');self.path=self.out/'options_report.json';self.phase='starting';self.stop=threading.Event()
        self.r=json.loads(self.path.read_text()) if self.path.exists() else dict(source_sha256=self.identity,receipts={},estimates={},conditions={},errors=[],complete=False,analysis_complete=False)
        if self.r['source_sha256']!=self.identity:raise Halt('Checkpoint source differs; no reset or repurchase')
        self.bykey={j['node_key']:j for j in self.jobs}
        for key,rec in self.r['receipts'].items():
            if key not in self.bykey or rec['query']!=self.bykey[key]['query'] or rec['status'] not in ['request_started','downloaded','processed'] or not math.isfinite(rec['estimated_usd']) or rec['estimated_usd']<0:raise Halt('Receipt identity/status/value invalid')
        for j in self.jobs:
            self.r['estimates'].setdefault(j['node_key'],{k:j[k] for k in ['query','estimated_usd','billable_bytes','time_utc']})
        if set(self.r['estimates'])!=set(self.bykey):raise Halt('Estimate scope differs')
        for k,e in self.r['estimates'].items():
            if e['query']!=self.bykey[k]['query'] or not math.isfinite(e['estimated_usd']) or e['estimated_usd']<0 or not isinstance(e['billable_bytes'],int) or e['billable_bytes']<0:raise Halt('Invalid estimate')
        self.checkpoint()
    def used(self):return sum(x['estimated_usd'] for x in self.r['receipts'].values())
    def checkpoint(self):
        self.r.update(updated_at_utc=now(),current_phase=self.phase,processed_batches=sum(v['status']=='processed' for v in self.r['receipts'].values()),option_reserved_or_completed_usd=self.used(),total_reserved_or_completed_usd=self.baseline['total_reserved_or_completed_usd']+self.used(),free_disk_bytes=shutil.disk_usage(self.out).free)
        save(self.path,self.r)
    def heartbeat(self):
        while not self.stop.wait(20):print(f'Heartbeat: {self.phase}; {self.r["processed_batches"]}/775 batches saved; total reserved/completed ${self.r["total_reserved_or_completed_usd"]:.4f}',flush=True)
    def message(self,t):self.phase=t;print(t,flush=True)
    def fresh(self,e,max_age_seconds=21600):
        age=(datetime.now(timezone.utc)-datetime.fromisoformat(e['time_utc'])).total_seconds()
        return 0<=age<=max_age_seconds
    def metadata(self,endpoint,key,**kwargs):
        if self.client is None:raise Halt('This command cannot access metadata')
        for attempt in range(5):
            self.message(f'{key}: {endpoint} ({attempt+1}/5)')
            try:return getattr(self.client.metadata,endpoint)(**kwargs)
            except Exception as exc:
                info=error_info(exc);self.r['errors'].append(dict(time_utc=now(),key=key,endpoint=endpoint,**info));self.checkpoint()
                retry=info['error_type'] in ['BentoServerError','TimeoutError','ConnectionError','ReadTimeout','ConnectTimeout','ReadTimeoutError','ConnectTimeoutError','ClientConnectionError','ServerDisconnectedError'] or info['http_status'] in [408,429,500,502,503,504]
                if not retry or attempt==4:raise Halt('Metadata unavailable; progress preserved') from None
                time.sleep([2,5,15,30][attempt])
    def estimate(self,j,force=False):
        k=j['node_key'];e=self.r['estimates'][k]
        if not force and self.fresh(e):return e
        c=float(self.metadata('get_cost',k,**j['query']));b=int(self.metadata('get_billable_size',k,**j['query']))
        if not math.isfinite(c) or c<0 or b<0:raise Halt('Invalid provider estimate')
        e=dict(query=j['query'],estimated_usd=c,billable_bytes=b,time_utc=now());self.r['estimates'][k]=e;self.checkpoint()
        return e
    def price_all(self):
        # Refresh ten minutes early. A sequential sweep may itself age a
        # previously accepted quote, so recheck the entire remaining plan.
        for sweep in range(3):
            pending=[j for j in self.jobs if j['node_key'] not in self.r['receipts']]
            for j in pending:
                if not self.fresh(self.r['estimates'][j['node_key']],21000):
                    self.estimate(j,force=True)
            if all(self.fresh(self.r['estimates'][j['node_key']],21000) for j in pending):
                self.budget();return
            self.message(f'Estimate refresh sweep {sweep+1}/3: rechecking advancing timestamps')
        raise Halt('Cannot obtain a fresh remaining plan within three sweeps; metadata saved; no new paid request')
    def budget(self):
        remaining=[self.r['estimates'][j['node_key']] for j in self.jobs if j['node_key'] not in self.r['receipts']]
        if any(not self.fresh(e) for e in remaining):raise Halt('Full remaining plan needs fresh estimates')
        if any(e['billable_bytes']>32*1024**2 for e in remaining):raise Halt('Batch grew above 32 MiB; no automatic scope change or purchase')
        total=self.baseline['total_reserved_or_completed_usd']+self.used()+sum(e['estimated_usd'] for e in remaining)
        self.r['projected_total_usd']=total;self.checkpoint()
        if total>80 or self.baseline['total_reserved_or_completed_usd']+self.used()>100:raise Halt('Budget limit exceeded')
    def paths(self,j):return self.out/(j['node_key']+'.partial.dbn'),self.out/(j['node_key']+'.compact.zip')
    def verify(self,j):
        rec=self.r['receipts'].get(j['node_key']);raw,export=self.paths(j)
        if rec is None:
            if raw.exists() or export.exists():raise Halt('Unreceipted files; preserve for review')
            return False
        if rec['status']=='request_started':raise Halt('Uncertain paid attempt '+j['node_key']+'; no automatic retry. Return review ZIP.')
        if rec['status']=='downloaded':
            if not raw.exists() or sha(raw)!=rec['raw_sha256']:raise Halt('Downloaded bytes missing/changed; no repurchase')
            return False
        if not export.exists() or sha(export)!=rec['export_sha256']:raise Halt('Processed export missing/changed; no repurchase')
        if raw.exists():
            if sha(raw)!=rec['raw_sha256']:raise Halt('Unexpected raw bytes')
            raw.unlink()
        return True
    def get(self,j):
        k=j['node_key'];raw,_=self.paths(j)
        if self.verify(j):return None
        if k in self.r['receipts']:return raw
        if any(not self.fresh(e,21000) for key,e in self.r['estimates'].items() if key not in self.r['receipts']):self.price_all()
        condition=self.r['conditions'].get(j['day'])
        if condition is None or not self.fresh(condition):
            values=self.metadata('get_dataset_condition',j['day'],dataset='GLBX.MDP3',start_date=j['day'],end_date=j['day'])
            condition=dict(values=values,time_utc=now());self.r['conditions'][j['day']]=condition;self.checkpoint()
        if not condition['values'] or any(v.get('date')!=j['day'] or v.get('condition')!='available' for v in condition['values']):raise Halt('Dataset condition changed; no date substitution')
        e=self.estimate(j,True);self.budget()
        need=2*e['billable_bytes']+128*1024**2
        if shutil.disk_usage(self.out).free<need:raise Halt(f'Low disk: need {need} free bytes. No new request sent.')
        self.r['receipts'][k]=dict(query=j['query'],status='request_started',estimated_usd=e['estimated_usd'],started_at_utc=now());self.checkpoint()
        self.message('Downloading '+k)
        try:self.client.timeseries.get_range(**j['query'],path=str(raw))
        except (Exception,KeyboardInterrupt) as exc:
            self.r['errors'].append(dict(time_utc=now(),key=k,endpoint='timeseries.get_range',**error_info(exc)));self.checkpoint()
            raise Halt('Paid request interrupted; cost reserved and raw retained. No automatic retry.') from None
        if not raw.exists() or raw.stat().st_size==0:raise Halt('No saved response; reservation retained')
        self.r['receipts'][k].update(status='downloaded',raw_sha256=sha(raw),raw_bytes=raw.stat().st_size);self.checkpoint();return raw
    def process(self,db,j,local=False):
        if self.verify(j):return
        k=j['node_key'];raw,export=self.paths(j)
        if local and self.r['receipts'].get(k,{}).get('status')!='downloaded':return
        if not local:raw=self.get(j)
        if raw is None:return
        self.message('Compacting '+k)
        summary=compact(db,raw,j['query']['symbols'],clocks(j['day'],self.baseline['daily_checkpoints'][j['day']]),export)
        rec=self.r['receipts'][k]
        if sha(raw)!=rec['raw_sha256']:raise Halt('Raw changed while processing')
        rec.update(status='processed',export_sha256=sha(export),rows=summary['rows']);self.checkpoint();raw.unlink()
        print(f'Saved {self.r["processed_batches"]}/775 batches',flush=True)
    def bundle(self):
        self.message('Writing review ZIP');self.checkpoint()
        target=self.out.parent/'evaluation_v22_options_review.zip';temp=target.with_suffix('.tmp.zip')
        with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as z:
            z.write(self.path,'options_report.json')
            for p in sorted(ROOT.rglob('*')):
                if p.is_file() and '__pycache__' not in p.parts:z.write(p,'source/'+str(p.relative_to(ROOT)))
            for j in self.jobs:
                rec=self.r['receipts'].get(j['node_key'],{});_,p=self.paths(j)
                if rec.get('status')=='processed' and p.exists() and sha(p)==rec['export_sha256']:z.write(p,'options/'+p.name)
            for p in sorted((self.out/'analysis').rglob('*')) if (self.out/'analysis').exists() else []:
                if p.is_file():z.write(p,str(p.relative_to(self.out)))
        temp.replace(target);print('Review ZIP: '+str(target),flush=True)
        return target

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--download',action='store_true');parser.add_argument('--check',action='store_true');parser.add_argument('--process-local',action='store_true');parser.add_argument('--replay',action='store_true');parser.add_argument('--max-requests',type=int)
    args=parser.parse_args()
    if not any([args.download,args.check,args.process_local,args.replay]):parser.error('Choose --check, --download, --process-local or --replay')
    if args.check and (args.download or args.process_local or args.replay):parser.error('--check must be used alone')
    if args.max_requests is not None and args.max_requests<1:parser.error('Positive request limit required')
    parent=Path('outputs/evaluation_v22_futures').resolve();out=parent.parent/'evaluation_v22_options'
    if not (parent/'futures_and_batches_report.json').exists():raise Halt('Run from the existing project home containing outputs/evaluation_v22_futures')
    baseline,_,_,_=load();current=json.loads((parent/'futures_and_batches_report.json').read_text())
    for key in ['release_sha256','source_manifest_sha256','receipts','interrupted_attempt_reserves','daily_checkpoints','complete']:
        if current.get(key)!=baseline[key]:raise Halt('Parent futures evidence differs')
    with (parent/'v22_options.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise Halt('Another option runner is active') from None
        marker=parent/'v22_options_link.json';expected=dict(output=str(out),source_sha256=sha(ROOT/'SOURCE_SHA256.json'))
        if marker.exists():
            if json.loads(marker.read_text())!=expected:raise Halt('Existing option stage differs; no second acquisition')
            if not (out/'options_report.json').exists():raise Halt('Linked checkpoint missing; no reset')
        s=Session(out)
        if not marker.exists():save(marker,expected)
        thread=threading.Thread(target=s.heartbeat,daemon=True);thread.start()
        try:
            for j in s.jobs:s.verify(j)
            db=None
            if args.download or args.process_local:
                import databento as db
                for j in s.jobs:s.process(db,j,local=True)
            if args.download or args.check:
                import databento as db
                s.client=db.Historical();s.r['runtime']={n:importlib.metadata.version(n) for n in ['databento','databento-dbn','numpy','pandas','scipy']};s.price_all()
            if args.download:
                n=0
                for j in s.jobs:
                    if s.verify(j):continue
                    if args.max_requests is not None and n>=args.max_requests:break
                    s.process(db,j);n+=1
            s.r['complete']=all(s.r['receipts'].get(j['node_key'],{}).get('status')=='processed' for j in s.jobs);s.checkpoint()
            if args.replay:
                if not s.r['complete']:raise Halt('Options not complete; replay waits for all 775 batches')
                s.r['analysis_complete']=False;s.checkpoint()
                s.message('Offline replay and calibration; per-day fit checkpoints enabled')
                from replay import run
                run(out,s.baseline,s.windows,s.jobs,s.r['receipts'],s.identity);s.r['analysis_complete']=True
            s.r['last_run_outcome']='complete' if s.r['complete'] else 'checked' if args.check else 'paused';s.checkpoint()
        except (Exception,KeyboardInterrupt) as exc:
            s.r['last_run_outcome']='paused';s.r['last_stop']=dict(time_utc=now(),phase=s.phase,reason=str(exc) if isinstance(exc,Halt) else type(exc).__name__);s.checkpoint();print('Paused: '+s.r['last_stop']['reason'],flush=True)
        finally:
            s.stop.set();thread.join(timeout=1);s.bundle()
        print(f'Options complete: {s.r["complete"]}; analysis complete: {s.r["analysis_complete"]}',flush=True)

if __name__=='__main__':
    try:main()
    except Halt as exc:print('Stopped before acquisition: '+str(exc),flush=True);sys.exit(1)
