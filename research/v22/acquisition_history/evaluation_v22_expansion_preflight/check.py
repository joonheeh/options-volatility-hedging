"""V2.2 metadata-only expansion preflight. No timeseries or paid-data methods."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,fcntl,hashlib,importlib.metadata,json,math,os,shutil,sys,threading,time,zipfile
from scope import requests,extension_windows
ROOT=Path(__file__).resolve().parent
SOURCE_FILES=['check.py','scope.py','evidence/original_manifest.json','evidence/entry_release.json','evidence/entry_discovery_report.json']
def now():return datetime.now(timezone.utc).isoformat()
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,x):
    p=Path(p);tmp=p.with_suffix(p.suffix+'.tmp')
    with tmp.open('w') as f:json.dump(x,f,indent=2,allow_nan=False);f.write('\n');f.flush();os.fsync(f.fileno())
    tmp.replace(p)
def fresh(stamp):
    try:return 0<=(datetime.now(timezone.utc)-datetime.fromisoformat(stamp)).total_seconds()<=86400
    except (TypeError,ValueError):return False

def validate():
    p=json.loads((ROOT/'plan.json').read_text());m=json.loads((ROOT/'INPUT_SHA256.json').read_text())
    if sha(ROOT/'plan.json')!=(ROOT/'plan.sha256').read_text().strip() or set(m)!=set(SOURCE_FILES) or any(sha(ROOT/k)!=v for k,v in m.items()):raise ValueError('Frozen plan/source/evidence mismatch')
    old=json.loads((ROOT/'evidence/original_manifest.json').read_text());entry=json.loads((ROOT/'evidence/entry_release.json').read_text());completed=json.loads((ROOT/'evidence/entry_discovery_report.json').read_text())
    if not completed['complete'] or len(completed['receipts'])!=17 or any(x['status']!='processed' for x in completed['receipts'].values()):raise ValueError('Entry stage is not completed')
    used=completed['definitions_reserved_usd']+sum(x['estimated_usd'] for x in completed['receipts'].values())
    if abs(used-p['prior_reserved_or_completed_usd'])>1e-12:raise ValueError('Baseline cost mismatch')
    if p['new_windows']!=extension_windows(old) or p['requests']!=requests(old,entry,completed) or len(p['requests'])!=295:raise ValueError('Scope mismatch')
    if (p['planned_windows'],p['currently_potential_windows'],p['total_retained_dates'],p['minimum_windows_per_target'],p['minimum_windows_per_target_per_block'])!=(24,23,138,20,3):raise ValueError('Research scope changed')
    if (p['discovery_planning_cap_usd'],p['planned_total_cap_usd'],p['hard_total_cap_usd'])!=(18,80,100):raise ValueError('Budget changed')
    return p

class Preflight:
    def __init__(self,client,out,sleeper=time.sleep,heartbeat_seconds=20):
        self.client=client;self.out=Path(out);self.out.mkdir(parents=True,exist_ok=True);self.sleeper=sleeper;self.interval=heartbeat_seconds
        self.plan=validate();self.path=self.out/'expansion_preflight.json'
        identity=dict(plan_sha256=sha(ROOT/'plan.json'),source_manifest_sha256=sha(ROOT/'INPUT_SHA256.json'))
        self.r=json.loads(self.path.read_text()) if self.path.exists() else dict(**identity,mode='metadata_only',paid_downloads=0,estimates={},conditions={},errors=[],complete=False,acquisition_ready=False)
        if any(self.r.get(k)!=v for k,v in identity.items()):raise ValueError('Output belongs to a different preflight release')
        versions={}
        for package in ['databento','databento-dbn','pandas']:
            try:versions[package]=importlib.metadata.version(package)
            except importlib.metadata.PackageNotFoundError:versions[package]=None
        self.r['runtime']=dict(python=sys.version,packages=versions)
        jobs={j['label']:j for j in self.plan['requests']}
        for label,e in self.r['estimates'].items():
            if label not in jobs or any(e[k]!=jobs[label][k] for k in ['query','kind','block','day']):raise ValueError('Cached query scope mismatch')
            if not math.isfinite(e['estimated_usd']) or e['estimated_usd']<0 or e['billable_bytes']<0:raise ValueError('Invalid cached estimate')
        self.stop_event=threading.Event();self.phase='starting';self.phase_start=time.monotonic()
    def checkpoint(self):
        self.r.update(updated_at_utc=now(),completed_estimate_scopes=len(self.r['estimates']),total_estimate_scopes=295,free_disk_bytes=shutil.disk_usage(self.out).free)
        save(self.path,self.r)
    def heartbeat(self):
        while not self.stop_event.wait(self.interval):
            print(f'Heartbeat: {self.phase}; waiting {time.monotonic()-self.phase_start:.0f}s; {len(self.r["estimates"])}/295 estimate scopes saved',flush=True)
    def metadata(self,endpoint,label,**q):
        for attempt in range(1,6):
            self.phase=f'{label}: {endpoint}, attempt {attempt}/5';self.phase_start=time.monotonic()
            self.r['current_operation']=dict(label=label,endpoint=endpoint,attempt=attempt,started_at_utc=now());self.checkpoint()
            print('  '+self.phase,flush=True)
            try:return getattr(self.client.metadata,endpoint)(**q)
            except Exception as exc:
                status=getattr(exc,'status_code',None)
                if status is None:status=getattr(getattr(exc,'response',None),'status_code',None)
                status=status if isinstance(status,int) else None;kind=type(exc).__name__
                self.r['errors'].append(dict(time_utc=now(),label=label,endpoint=endpoint,attempt=attempt,error_type=kind,http_status=status));self.checkpoint()
                retry=kind in ['BentoServerError','TimeoutError','ConnectionError','ReadTimeout','ConnectTimeout','ReadTimeoutError','ConnectTimeoutError','ClientConnectionError','ServerDisconnectedError'] or status in [408,429,500,502,503,504]
                if not retry or attempt==5:raise RuntimeError('Metadata attempt stopped; saved typed diagnostics') from None
                delay=[2,5,15,30][attempt-1];self.phase=f'{label}: retry backoff {delay}s';self.phase_start=time.monotonic();self.sleeper(delay)
    def summarize(self):
        r=self.r;p=self.plan;kinds=sorted({x['kind'] for x in p['requests']})
        r['totals_by_kind']={k:dict(requests=sum(e['kind']==k for e in r['estimates'].values()),estimated_usd=sum(e['estimated_usd'] for e in r['estimates'].values() if e['kind']==k),billable_bytes=sum(e['billable_bytes'] for e in r['estimates'].values() if e['kind']==k)) for k in kinds}
        r['condition_flags']={d:x['values'] for d,x in r['conditions'].items() if not x['values'] or any(y.get('date')!=d or y.get('condition')!='available' for y in x['values'])}
        discovery=p['prior_reserved_or_completed_usd']+sum(v['estimated_usd'] for k,v in r['totals_by_kind'].items() if k!='existing_selected_options')
        known=discovery+r['totals_by_kind']['existing_selected_options']['estimated_usd']
        r['budget_screen']=dict(prior_reserved_or_completed_usd=p['prior_reserved_or_completed_usd'],expanded_discovery_projection_usd=discovery,known_total_excluding_new_window_options_usd=known,new_window_option_cost_unknown=True,headroom_to_80_before_new_options_usd=80-known,discovery_within_18=r['complete'] and discovery<=18,known_subtotal_within_80=r['complete'] and known<=80,totals_complete=r['complete'],acquisition_ready=False)
    def bundle(self):
        path=self.out.parent/'evaluation_v22_expansion_preflight_review.zip';tmp=path.with_suffix('.tmp.zip')
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
            z.write(self.path,self.path.name)
            for name in SOURCE_FILES+['plan.json','plan.sha256','INPUT_SHA256.json','README.md','EXPANSION_PROTOCOL.md','PROJECT_RECOVERY_BRIEF.md','PILOT_AUDIT.json']:z.write(ROOT/name,name)
        tmp.replace(path);return path
    def run(self,max_requests=0):
        self.r['last_run_outcome']='running';self.r['complete']=False;self.checkpoint()
        worker=threading.Thread(target=self.heartbeat,daemon=True);worker.start();count=0
        try:
            for n,j in enumerate(self.plan['requests'],1):
                day=j['day'];condition=self.r['conditions'].get(day,{})
                if not fresh(condition.get('time_utc')):
                    values=self.metadata('get_dataset_condition',day,dataset='GLBX.MDP3',start_date=day,end_date=day)
                    self.r['conditions'][day]=dict(values=values,time_utc=now());self.checkpoint()
                cached=self.r['estimates'].get(j['label'],{})
                if fresh(cached.get('time_utc')):continue
                cost=float(self.metadata('get_cost',j['label'],**j['query']))
                size=int(self.metadata('get_billable_size',j['label'],**j['query']))
                if not math.isfinite(cost) or cost<0 or size<0:raise ValueError('Invalid metadata estimate')
                self.r['estimates'][j['label']]=dict(**j,estimated_usd=cost,billable_bytes=size,time_utc=now());self.checkpoint();count+=1
                print(f'[{n}/295] saved {j["label"]}: ${cost:.6f}',flush=True)
                if max_requests and count>=max_requests:break
            self.r['complete']=len(self.r['estimates'])==295 and all(fresh(x['time_utc']) for x in self.r['estimates'].values()) and len(self.r['conditions'])==138 and all(fresh(x['time_utc']) for x in self.r['conditions'].values())
            self.r['last_run_outcome']='complete' if self.r['complete'] else 'paused_at_requested_limit_or_refresh_needed'
        except (Exception,KeyboardInterrupt) as exc:
            self.r['errors'].append(dict(time_utc=now(),endpoint='runner',error_type=type(exc).__name__))
            self.r['last_stop']=dict(time_utc=now(),error_type=type(exc).__name__,operation=self.r.get('current_operation'))
            self.r['last_run_outcome']='interrupted';print('Stopped: '+type(exc).__name__+'; progress preserved.',flush=True)
        finally:
            self.stop_event.set();worker.join(timeout=2);self.r['current_operation']=None
            self.summarize();self.checkpoint();bundle=self.bundle()
            print(f'Complete={self.r["complete"]}; {len(self.r["estimates"])}/295 scopes saved; paid downloads=0; acquisition_ready=False',flush=True)
            print('Return '+str(bundle),flush=True)
        return self.r

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--query',action='store_true');a.add_argument('--output',type=Path,default=Path('outputs/evaluation_v22_expansion_preflight'));a.add_argument('--max-requests',type=int,default=0);args=a.parse_args()
    validate()
    if args.max_requests<0:raise ValueError('Negative max requests')
    if not args.query:print('Offline scope verified: 36 new dates; 295 metadata estimate scopes including existing-cost refresh; zero paid downloads.');return
    if not os.environ.get('DATABENTO_API_KEY'):raise ValueError('Use existing private DATABENTO_API_KEY setup')
    import databento as db
    args.output.mkdir(parents=True,exist_ok=True)
    with (args.output/'preflight.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        r=Preflight(db.Historical(),args.output).run(args.max_requests)
    if not r['complete']:sys.exit(1)
if __name__=='__main__':
    try:main()
    except (ValueError,OSError,ImportError) as exc:
        print('Setup/lock error: '+type(exc).__name__,file=sys.stderr);sys.exit(1)
