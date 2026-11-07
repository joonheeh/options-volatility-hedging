"""Bounded definitions-only discovery. No futures/option quote acquisition."""
from pathlib import Path
from datetime import datetime, timezone
import argparse, fcntl, hashlib, importlib.metadata, json, math, os, shutil, sys, time, zipfile
import pandas as pd
ROOT=Path(__file__).resolve().parent
CAP=4.0
FIELDS=['ts_recv','instrument_id','raw_symbol','expiration','strike_price','instrument_class','cfi','asset','underlying_id','underlying','unit_of_measure_qty','currency','exchange','leg_count','security_type','security_update_action','publisher_id']
def now():return datetime.now(timezone.utc).isoformat()
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def save(p,x):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix(p.suffix+'.tmp')
    with tmp.open('w') as f:json.dump(x,f,indent=2,allow_nan=False,default=str);f.write('\n');f.flush();os.fsync(f.fileno())
    tmp.replace(p)
class Halt(Exception):pass
def validate():
    doc=json.loads((ROOT/'release.json').read_text());m=json.loads((ROOT/'original_manifest.json').read_text())
    if sha(ROOT/'release.json')!=(ROOT/'release.sha256').read_text().strip():raise Halt('Release checksum mismatch')
    if sha(ROOT/'original_manifest.json')!=doc['original_manifest_sha256'] or sha(ROOT/'scoped_preflight.json')!=doc['scoped_report_sha256']:raise Halt('Evidence checksum mismatch')
    blocked=doc['excluded_window']['path_days'];expected=[]
    for b in m['blocks']:
        for day in b['dates']:
            if day in blocked:continue
            q=next(x['query'] for x in m['requests'] if x['kind']=='definitions' and x['query']['start'][:10]==day)
            for kind,symbols,stype in [('future_definition',[b['future']],'raw_symbol'),('option_definitions',m['option_parent_symbols'],'parent')]:
                expected.append(dict(label=day+'_'+kind,kind=kind,block=b['name'],query={**q,'symbols':symbols,'stype_in':stype}))
    if expected!=doc['requests'] or len(expected)!=204 or doc['stage_cap_usd']!=CAP:raise Halt('Release scope changed')
    return doc,m
def error_info(exc):
    # Keep useful typed/status diagnostics, never arbitrary provider strings/URLs.
    status=getattr(exc,'status_code',None)
    if status is None:status=getattr(getattr(exc,'response',None),'status_code',None)
    return dict(error_type=type(exc).__name__,http_status=status if isinstance(status,int) else None)
class Session:
    def __init__(self,client,out,sleeper=time.sleep):
        self.client=client;self.out=Path(out);self.out.mkdir(parents=True,exist_ok=True);self.sleeper=sleeper
        self.doc,self.manifest=validate();self.jobs=self.doc['requests'];self.path=self.out/'definitions_report.json'
        identity=dict(release_sha256=sha(ROOT/'release.json'),code_sha256=sha(ROOT/'run.py'))
        self.r=json.loads(self.path.read_text()) if self.path.exists() else dict(**identity,stage='definitions_only',receipts={},errors=[],estimates={},daily_checks={},complete=False)
        if any(self.r.get(k)!=v for k,v in identity.items()):raise Halt('Output belongs to different code/release; preserve it for review')
        expected={j['label']:j for j in self.jobs}
        for label,rec in self.r['receipts'].items():
            if label not in expected or rec['query']!=expected[label]['query'] or rec['status'] not in ['request_started','downloaded','processed']:raise Halt('Receipt differs from release')
            if not math.isfinite(rec['estimated_usd']) or rec['estimated_usd']<0:raise Halt('Invalid receipt cost')
        try:self.r['databento_version']=importlib.metadata.version('databento')
        except importlib.metadata.PackageNotFoundError:self.r['databento_version']='test-client'
        for reserve in self.r.get('interrupted_attempt_reserves',[]):
            if not math.isfinite(reserve['estimated_usd']) or reserve['estimated_usd']<0:raise Halt('Invalid interrupted-attempt reserve')
        self.checkpoint()
    def checkpoint(self):
        self.r['updated_at_utc']=now();self.r['reserved_or_completed_estimate_usd']=self.used();self.r['stage_cap_usd']=CAP
        self.r['free_disk_bytes']=shutil.disk_usage(self.out).free
        save(self.path,self.r)
    def used(self):return sum(r['estimated_usd'] for r in self.r['receipts'].values())+sum(r['estimated_usd'] for r in self.r.get('interrupted_attempt_reserves',[]))
    def log(self,endpoint,label,exc,attempt):
        self.r['errors'].append(dict(time_utc=now(),endpoint=endpoint,label=label,attempt=attempt,**error_info(exc)));self.checkpoint()
    def metadata(self,endpoint,label,**q):
        for attempt in range(1,6):
            try:return getattr(self.client.metadata,endpoint)(**q)
            except Exception as exc:
                self.log(endpoint,label,exc,attempt);e=error_info(exc)
                transient=e['error_type'] in ['BentoServerError','TimeoutError','ConnectionError','ReadTimeout','ConnectTimeout','ReadTimeoutError','ConnectTimeoutError','ClientConnectionError','ServerDisconnectedError'] or e['http_status'] in [408,429,500,502,503,504]
                if not transient or attempt==5:raise Halt(f'Metadata stopped at {label}: {e["error_type"]}; progress saved') from None
                delay=[2,5,15,30][attempt-1];print(f'{label}: temporary metadata failure; retry {attempt+1}/5 in {delay}s',flush=True);self.sleeper(delay)
    def estimate(self,j):
        q=j['query'];cost=float(self.metadata('get_cost',j['label'],**q));size=int(self.metadata('get_billable_size',j['label'],**q))
        if not math.isfinite(cost) or cost<0 or size<0:raise Halt('Invalid metadata estimate')
        e=dict(estimated_usd=cost,billable_bytes=size,time_utc=now());self.r['estimates'][j['label']]=e;self.checkpoint();return e
    def verify_processed(self,j):
        r=self.r['receipts'].get(j['label'])
        if not r or r['status']!='processed':return False
        path=self.out/r['export']
        if not path.exists() or sha(path)!=r['export_sha256']:raise Halt('Completed output missing/changed; no redownload attempted')
        raw=self.out/(j['label']+'.partial.dbn')
        if raw.exists():
            if sha(raw)!=r['raw_sha256']:raise Halt('Unexpected raw file hash')
            raw.unlink()
        return True
    def get(self,j):
        label=j['label'];r=self.r['receipts'].get(label);raw=self.out/(label+'.partial.dbn')
        if self.verify_processed(j):return None
        if r:
            if r['status']=='request_started':raise Halt(f'{label}: uncertain paid attempt; return report for reconciliation. No repeat request sent')
            if not raw.exists() or sha(raw)!=r['raw_sha256']:raise Halt('Downloaded checkpoint missing or corrupt')
            return raw
        if raw.exists():raise Halt('Unreceipted raw file; preserve for inspection')
        e=self.estimate(j)
        # Protect the remaining full stage as well as this immediate request.
        remaining=sum(self.r['estimates'][x['label']]['estimated_usd'] for x in self.jobs if x['label'] not in self.r['receipts'])
        if self.used()+remaining>CAP:raise Halt('Fresh stage estimate exceeds $4 cap; no request sent')
        need=2*e['billable_bytes']+128*1024**2
        if shutil.disk_usage(self.out).free<need:raise Halt(f'Low disk: {need//1024**2} MiB required before {label}; no request sent')
        r=dict(query=j['query'],status='request_started',estimated_usd=e['estimated_usd'],started_at_utc=now())
        self.r['receipts'][label]=r;self.checkpoint()
        try:self.client.timeseries.get_range(**j['query'],path=str(raw))
        except Exception as exc:
            self.log('timeseries.get_range',label,exc,1);raise Halt(f'Paid request interrupted at {label}; receipt and partial file retained, no automatic paid retry') from None
        if not raw.exists() or raw.stat().st_size==0:raise Halt('Empty paid response; retained reservation requires review')
        r.update(status='downloaded',raw_sha256=sha(raw),raw_bytes=raw.stat().st_size);self.checkpoint();return raw
    def commit(self,j,export):
        raw=self.out/(j['label']+'.partial.dbn');r=self.r['receipts'][j['label']]
        if r['status']!='downloaded' or sha(raw)!=r['raw_sha256']:raise Halt('Cannot commit unverified download')
        pd.read_csv(export,low_memory=False)
        r.update(status='processed',export=export.name,export_sha256=sha(export));self.checkpoint();raw.unlink()
    def bundle(self):
        p=self.out.parent/'evaluation_v2_definitions_review.zip';tmp=p.with_suffix('.tmp.zip')
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
            z.write(self.path,self.path.name)
            for name in ['release.json','original_manifest.json','README.md','run.py']:z.write(ROOT/name,name)
            for r in self.r['receipts'].values():
                if r['status']=='processed':
                    f=self.out/r['export']
                    if not f.exists() or sha(f)!=r['export_sha256']:raise Halt('Refusing to bundle changed/missing export')
                    z.write(f,f.name)
        tmp.replace(p);return p

def compact_definitions(db,raw,day):
    cutoff=pd.Timestamp(day+'T15:30',tz='America/New_York').tz_convert('UTC');latest=None
    for chunk in db.DBNStore.from_file(raw).to_df(count=25000):
        if 'ts_recv' not in chunk.columns:chunk=chunk.reset_index()
        if not set(FIELDS)<=set(chunk):raise Halt('Required definition fields missing; preserve raw data')
        d=chunk[FIELDS].copy();d['ts_recv']=pd.to_datetime(d.ts_recv,utc=True,format='mixed')
        d=d[d.ts_recv<=cutoff]
        unknown=d.loc[~d.security_update_action.isin(['A','M','D']),'security_update_action']
        if not unknown.empty:raise Halt(f'Unknown definition action in {day}: {unknown.astype(str).value_counts().to_dict()}; raw retained for review')
        latest=pd.concat([latest,d],ignore_index=True) if latest is not None else d
        latest=latest.sort_values('ts_recv',kind='stable').drop_duplicates('instrument_id',keep='last')
    if latest is None or latest.empty:raise Halt('No definitions received by selection cutoff')
    # A/M are active definition snapshots, D is inactive. Keep D for audit.
    # Composite leg rows collapse here; this is NOT a composite-leg inventory.
    # check_day excludes all composites (leg_count != 0 and non-outright class).
    return latest.sort_values('instrument_id').reset_index(drop=True)

def check_day(out,day,future):
    f=pd.read_csv(out/(day+'_future_definition.csv.gz'));o=pd.read_csv(out/(day+'_option_definitions.csv.gz'))
    f=f[f.security_update_action.isin(['A','M'])&f.raw_symbol.eq(future)]
    if len(f)!=1 or not (f.unit_of_measure_qty.eq(50)&f.instrument_class.eq('F')&f.currency.eq('USD')&f.exchange.eq('XCME')&f.leg_count.eq(0)&f.publisher_id.eq(1)).all():raise Halt('Future definition identity mismatch')
    cutoff=pd.Timestamp(day+'T15:30',tz='America/New_York').tz_convert('UTC')
    o['expiration']=pd.to_datetime(o.expiration,utc=True,format='mixed')
    eligible=o[o.security_update_action.isin(['A','M'])&o.asset.isin(['EW','EW1','EW2','EW3','EW4'])&o.underlying_id.eq(int(f.iloc[0].instrument_id))&o.underlying.eq(future)&o.unit_of_measure_qty.eq(50)&o.currency.eq('USD')&o.exchange.eq('XCME')&o.leg_count.eq(0)&o.security_type.eq('OOF')&o.publisher_id.eq(1)&o.expiration.gt(cutoff)&((o.instrument_class.eq('C')&o.cfi.eq('OCEFPS'))|(o.instrument_class.eq('P')&o.cfi.eq('OPEFPS')))]
    if eligible.empty or eligible.duplicated(['expiration','strike_price','instrument_class']).any():raise Halt('Missing or ambiguous eligible European options')
    return dict(future=future,future_id=int(f.iloc[0].instrument_id),asof_rows=len(o),eligible_rows=len(eligible),roots=eligible.asset.value_counts().to_dict(),expiries=eligible.groupby('expiration').size().rename_axis('expiration').reset_index(name='contracts').astype({'expiration':str}).to_dict('records'),note='Inventory evidence only; strike selection, full universe completeness and expiry feasibility still require review')

def process_local(s,db):
    """Finish receipted downloads before any network access; never buy data."""
    pending=[j for j in s.jobs if s.r['receipts'].get(j['label'],{}).get('status')=='downloaded']
    # Verify all pending bytes before committing any of them.
    for j in pending:s.get(j)
    for j in pending:
        raw=s.get(j);day=j['query']['start'][:10]
        d=compact_definitions(db,raw,day);export=s.out/(j['label']+'.csv.gz');tmp=export.with_suffix('.tmp')
        d.to_csv(tmp,index=False,compression='gzip');tmp.replace(export);s.commit(j,export)
        print(j['label']+': existing download processed locally; no download request',flush=True)
    for day in sorted({j['query']['start'][:10] for j in s.jobs}):
        group=[j for j in s.jobs if j['query']['start'][:10]==day]
        if day in s.r['daily_checks'] or not all(s.r['receipts'].get(j['label'],{}).get('status')=='processed' for j in group):continue
        condition=s.r.get('conditions',{}).get(day,{}).get('values',[])
        if not condition or any(x.get('date')!=day or x.get('condition')!='available' for x in condition):continue
        s.r['daily_checks'][day]=check_day(s.out,day,group[0]['query']['symbols'][0]);s.checkpoint()
    s.r['complete']=len(s.r['daily_checks'])==102;s.checkpoint()

def execute(client,db,out,download=False,max_days=0,sleeper=time.sleep,local_only=False):
    s=Session(client,out,sleeper);stop=None
    try:
        # Reconcile all prior receipts before making more paid requests.
        for j in s.jobs:
            if not s.verify_processed(j) and s.r['receipts'].get(j['label'],{}).get('status')=='request_started':raise Halt('Uncertain prior paid request. Return the existing report; no automatic repeat')
        if download or local_only:process_local(s,db)
        if local_only:
            print(f'Local processing complete: {len(s.r["daily_checks"])}/102 checked dates; reserved/completed estimate ${s.used():.6f}. No API requests.',flush=True)
            return s
        for j in s.jobs:
            if j['label'] not in s.r['receipts']:
                cached=s.r['estimates'].get(j['label'],{})
                try:
                    age=(datetime.now(timezone.utc)-datetime.fromisoformat(cached['time_utc'])).total_seconds()
                    fresh=0<=age<=21600 and math.isfinite(cached['estimated_usd']) and cached['estimated_usd']>=0 and cached['billable_bytes']>=0
                except (KeyError,ValueError,TypeError):fresh=False
                if not fresh:s.estimate(j)
        total=s.used()+sum(s.r['estimates'][j['label']]['estimated_usd'] for j in s.jobs if j['label'] not in s.r['receipts'])
        s.r['fresh_stage_projection_usd']=total;s.checkpoint()
        if total>CAP:raise Halt('Stage projection exceeds $4; no new paid request sent')
        if not download:print(f'Metadata check complete: stage projection ${total:.4f}. No downloads.');return s
        days=sorted({j['query']['start'][:10] for j in s.jobs});done_this_run=0
        for day in days:
            group=[j for j in s.jobs if j['query']['start'][:10]==day]
            if all(s.verify_processed(j) for j in group) and day in s.r['daily_checks']:continue
            condition=s.metadata('get_dataset_condition',day,dataset='GLBX.MDP3',start_date=day,end_date=day)
            s.r.setdefault('conditions',{})[day]=dict(checked_at_utc=now(),values=condition);s.checkpoint()
            if not condition or any(x.get('date')!=day or x.get('condition')!='available' for x in condition):raise Halt(f'{day}: dataset condition changed; no silent date substitution')
            for j in group:
                raw=s.get(j)
                if raw is not None:
                    d=compact_definitions(db,raw,day);export=s.out/(j['label']+'.csv.gz');tmp=export.with_suffix('.tmp')
                    d.to_csv(tmp,index=False,compression='gzip');tmp.replace(export);s.commit(j,export)
            future=group[0]['query']['symbols'][0]
            s.r['daily_checks'][day]=check_day(s.out,day,future);s.checkpoint();done_this_run+=1
            print(f'{day}: checked and saved; reserved/completed estimate ${s.used():.4f}',flush=True)
            if max_days and done_this_run>=max_days:print('Requested run-length limit reached; rerun the same command to resume.');break
        s.r['complete']=len(s.r['daily_checks'])==102;s.checkpoint()
    except (Exception,KeyboardInterrupt) as exc:
        stop=exc;s.log('runner','stage',exc,1)
        s.r['last_stop']=dict(time_utc=now(),reason=str(exc) if isinstance(exc,Halt) else type(exc).__name__);s.checkpoint()
        print('Stopped: '+s.r['last_stop']['reason'],flush=True)
    finally:
        print('Return '+str(s.bundle()),flush=True)
    if stop:raise Halt('Stage paused; preserved progress and review ZIP are ready') from None
    return s

def migrate_reviewed_action_checkpoint(out):
    """Migrate the reviewed parser stop; preserve every receipt and cost reserve."""
    out=Path(out);path=out/'definitions_report.json'
    if not path.exists():raise Halt('Existing report required; use the SAME original output directory')
    r=json.loads(path.read_text());new=sha(ROOT/'run.py')
    if r.get('code_sha256')==new:return
    old='a421f9f59488579f1bafb006c4b6bcb11d3eb9ef1567d6186b58784e5902acd6'
    if r.get('code_sha256')!=old or r.get('release_sha256')!=sha(ROOT/'release.json'):raise Halt('Unrecognized source/release; no migration performed')
    doc,_=validate();jobs={j['label']:j for j in doc['requests']}
    label='2025-10-06_option_definitions';prior=r['receipts'].get(label,{})
    if (len(r['receipts'])!=74 or len(r.get('daily_checks',{}))!=36 or
        prior.get('status')!='downloaded' or prior.get('started_at_utc')!='2026-10-11T10:16:06.565004+00:00' or
        prior.get('estimated_usd')!=0.019327536225 or prior.get('raw_bytes')!=661921 or
        prior.get('raw_sha256')!='b28de6b99de2512915a87370b6486fdd5c056207fe6e6b8ec833709106c69d65'):
        raise Halt('Checkpoint differs from reviewed definition-action stop; preserve it for review')
    reserves=r.get('interrupted_attempt_reserves',[])
    if len(reserves)!=1 or reserves[0].get('label')!='2025-04-10_option_definitions' or reserves[0].get('estimated_usd')!=0.060160208493:
        raise Halt('Prior interrupted-attempt reserve differs; no migration performed')
    for key,rec in r['receipts'].items():
        if key not in jobs or rec.get('query')!=jobs[key]['query']:raise Halt('Receipt scope differs')
        if not math.isfinite(rec['estimated_usd']) or rec['estimated_usd']<0:raise Halt('Invalid receipt cost')
        if key==label:
            raw=out/(label+'.partial.dbn')
            if not raw.exists() or raw.stat().st_size!=prior['raw_bytes'] or sha(raw)!=prior['raw_sha256']:
                raise Halt('Reviewed downloaded file missing/changed; restore it to the SAME output directory. No redownload attempted')
        else:
            if rec.get('status')!='processed':raise Halt('Another unfinished request needs review')
            export=out/rec['export']
            if export.name!=rec['export'] or not export.exists() or sha(export)!=rec['export_sha256']:raise Halt('Verified completed export missing or changed')
    backup=out/'definitions_report.before_action_fix_2026-10-11.json'
    if backup.exists():
        if sha(backup)!=sha(path):raise Halt('Migration backup differs; inspect before proceeding')
    else:
        with backup.open('xb') as f:f.write(path.read_bytes());f.flush();os.fsync(f.fileno())
    r.setdefault('code_migrations',[]).append(dict(old_code_sha256=old,new_code_sha256=new,time_utc=now(),backup=backup.name,reason='Accept documented A/M/D actions; reprocess verified local download'))
    r['code_sha256']=new
    save(path,r)
    print('Parser checkpoint migrated: 73 verified exports and the completed raw download retained; all cost reservations unchanged.',flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--download',action='store_true');p.add_argument('--check',action='store_true');p.add_argument('--process-local',action='store_true');p.add_argument('--output',type=Path,default=Path('outputs/evaluation_v2_definitions'));p.add_argument('--max-days',type=int,default=0);a=p.parse_args()
    validate()
    if a.max_days<0:raise Halt('max-days must be nonnegative')
    if sum([a.download,a.check,a.process_local])>1:raise Halt('Choose only one of --download, --check, --process-local')
    if not a.download and not a.check and not a.process_local:print('Offline release verified: 102 dates, 204 definition requests, $4 stage cap. Use --check for metadata or --download for bounded definitions.');return
    if not a.process_local and not os.environ.get('DATABENTO_API_KEY'):raise Halt('Use your existing private DATABENTO_API_KEY setup')
    import databento as db
    a.output.mkdir(parents=True,exist_ok=True)
    with (a.output/'run.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        migrate_reviewed_action_checkpoint(a.output)
        execute(None if a.process_local else db.Historical(),db,a.output,a.download,a.max_days,local_only=a.process_local)
if __name__=='__main__':
    try:main()
    except (Halt,OSError,ImportError) as exc:
        print(str(exc) if isinstance(exc,Halt) else 'Setup/lock error: '+type(exc).__name__,file=sys.stderr);sys.exit(1)
