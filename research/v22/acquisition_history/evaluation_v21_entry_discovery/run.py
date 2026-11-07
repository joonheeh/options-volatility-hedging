"""V2.1 entry-date futures discovery: 17 paid futures requests; zero option purchases."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,fcntl,hashlib,importlib.metadata,json,math,os,shutil,sys,time,zipfile
from definitions_reader import Session as PreviousSession,Halt,sha,save,now,error_info
from audit_definitions import audit,utc
from events import compact,verify_export
from universe import select_window
ROOT=Path(__file__).resolve().parent
SOURCES=['run.py','events.py','mbp_audit.py','universe.py','selection_rules.py','audit_definitions.py','definitions_reader.py']
EVIDENCE=['original_manifest.json','definitions_release.json','DEFINITIONS_AUDIT.json','evidence/definitions_report.json']

def validate():
    release=json.loads((ROOT/'release.json').read_text())
    if sha(ROOT/'release.json')!=(ROOT/'release.sha256').read_text().strip():raise Halt('Release checksum mismatch')
    manifest=json.loads((ROOT/'INPUT_SHA256.json').read_text())
    if any(sha(ROOT/n)!=v for n,v in manifest.items()):raise Halt('Frozen source/evidence changed')
    if set(manifest)!=set(SOURCES+EVIDENCE):raise Halt('Source manifest inventory mismatch')
    old=json.loads((ROOT/'original_manifest.json').read_text());audit_data=json.loads((ROOT/'DEFINITIONS_AUDIT.json').read_text())
    days={x['day']:x for x in audit_data['days']};entries={w['entry_date'] for w in audit_data['windows']}
    expected=[{**j,'future_id':days[j['query']['start'][:10]]['future_id'],'day':j['query']['start'][:10]} for j in old['requests'] if j['kind']=='future' and j['query']['start'][:10] in days]
    if release['all_existing_sample_future_requests']!=expected or release['entry_requests']!=[j for j in expected if j['day'] in entries]:raise Halt('Request scope changed')
    if len(expected)!=102 or len(release['entry_requests'])!=17 or release['discovery_cap_usd']!=14 or release['planned_total_cap_usd']!=80 or release['hard_total_cap_usd']!=100:raise Halt('Release caps/counts changed')
    if release['windows']!=audit_data['windows'] or abs(release['definitions_reserved_usd']-audit_data['definitions_reserved_usd'])>1e-12:raise Halt('Definition evidence changed')
    return release

class Session(PreviousSession):
    def __init__(self,client,out,sleeper=time.sleep):
        self.client=client;self.out=Path(out);self.out.mkdir(parents=True,exist_ok=True);self.sleeper=sleeper
        self.doc=validate();self.jobs=self.doc['entry_requests'];self.all_jobs=self.doc['all_existing_sample_future_requests'];self.path=self.out/'entry_discovery_report.json'
        identity=dict(release_sha256=sha(ROOT/'release.json'),source_manifest_sha256=sha(ROOT/'INPUT_SHA256.json'))
        self.r=json.loads(self.path.read_text()) if self.path.exists() else dict(**identity,stage='v21_entry_futures_only',receipts={},estimates={},errors=[],conditions={},window_selections={},option_estimates={},complete=False)
        if any(self.r.get(k)!=v for k,v in identity.items()):raise Halt('Output belongs to different release/source; preserve it for review')
        expected={j['label']:j for j in self.jobs}
        for label,r in self.r['receipts'].items():
            if label not in expected or r['query']!=expected[label]['query'] or r['status'] not in ['request_started','downloaded','processed']:raise Halt('Receipt differs from paid entry scope')
            if not math.isfinite(r['estimated_usd']) or r['estimated_usd']<0:raise Halt('Invalid receipt cost')
            if r['status']=='processed' and r['export']!=label+'.compact.zip':raise Halt('Unexpected export path')
        try:self.r['databento_version']=importlib.metadata.version('databento')
        except importlib.metadata.PackageNotFoundError:self.r['databento_version']='test-client'
        self.checkpoint()
    def used(self):return self.doc['definitions_reserved_usd']+sum(r['estimated_usd'] for r in self.r['receipts'].values())
    def checkpoint(self):
        self.r.update(updated_at_utc=now(),definitions_reserved_usd=self.doc['definitions_reserved_usd'],discovery_reserved_or_completed_usd=self.used(),discovery_cap_usd=14.,free_disk_bytes=shutil.disk_usage(self.out).free)
        save(self.path,self.r)
    def fresh(self,e):
        try:return 0<=(datetime.now(timezone.utc)-datetime.fromisoformat(e['time_utc'])).total_seconds()<=21600 and math.isfinite(e['estimated_usd']) and e['estimated_usd']>=0 and e['billable_bytes']>=0
        except (KeyError,TypeError,ValueError):return False
    def projection(self):
        return self.used()+sum(self.r['estimates'][j['label']]['estimated_usd'] for j in self.all_jobs if j['label'] not in self.r['receipts'])
    def get(self,j):
        if j not in self.jobs:raise Halt('Only the 17 entry futures queries may be purchased')
        label=j['label'];r=self.r['receipts'].get(label);raw=self.out/(label+'.partial.dbn')
        if self.verify_processed(j):return None
        if r:
            if r['status']=='request_started':raise Halt(label+': uncertain paid attempt; preserve report/raw for review. No repeat request sent')
            if not raw.exists() or sha(raw)!=r['raw_sha256']:raise Halt('Downloaded file missing/changed; no redownload attempted')
            return raw
        if raw.exists():raise Halt('Unreceipted raw file; preserve for inspection')
        for remaining in self.all_jobs:
            if remaining['label'] not in self.r['receipts'] and not self.fresh(self.r['estimates'].get(remaining['label'],{})):self.estimate(remaining)
        e=self.estimate(j)
        if self.projection()>14:raise Halt('Definitions plus full 102-date futures projection exceeds $14; no request sent')
        need=2*e['billable_bytes']+128*1024**2
        if shutil.disk_usage(self.out).free<need:raise Halt(f'Low disk: {need//1024**2} MiB required; no request sent')
        self.r['receipts'][label]=dict(query=j['query'],status='request_started',estimated_usd=e['estimated_usd'],started_at_utc=now());self.checkpoint()
        try:self.client.timeseries.get_range(**j['query'],path=str(raw))
        except (Exception,KeyboardInterrupt) as exc:
            self.log('timeseries.get_range',label,exc,1);raise Halt('Paid request interrupted; checkpoint and reservation retained, no automatic paid retry') from None
        if not raw.exists() or raw.stat().st_size==0:raise Halt('Empty response; request reservation retained for review')
        self.r['receipts'][label].update(status='downloaded',raw_sha256=sha(raw),raw_bytes=raw.stat().st_size);self.checkpoint();return raw
    def commit(self,j,export):
        raw=self.out/(j['label']+'.partial.dbn');r=self.r['receipts'][j['label']]
        if r['status']!='downloaded' or sha(raw)!=r['raw_sha256']:raise Halt('Cannot commit unverified raw')
        summary=verify_export(export)
        if summary['day']!=j['day'] or summary['future_id']!=j['future_id']:raise Halt('Compact identity mismatch')
        r.update(status='processed',export=export.name,export_sha256=sha(export));self.checkpoint();raw.unlink()
    def bundle(self):
        path=self.out.parent/'evaluation_v21_entry_discovery_review.zip';tmp=path.with_suffix('.tmp.zip')
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
            z.write(self.path,self.path.name)
            for name in SOURCES+EVIDENCE+['release.json','release.sha256','INPUT_SHA256.json','README.md','AMENDMENT.md']:
                z.write(ROOT/name,name)
            for rec in self.r['receipts'].values():
                if rec['status']=='processed':
                    path2=self.out/rec['export']
                    if not path2.exists() or sha(path2)!=rec['export_sha256']:raise Halt('Cannot bundle missing/changed compact export')
                    z.write(path2,path2.name)
        tmp.replace(path);return path

def process_one(s,db,j):
    raw=s.get(j)
    if raw is not None:
        export=s.out/(j['label']+'.compact.zip');compact(db,raw,j['day'],j['future_id'],export);s.commit(j,export)
        print(j['day']+': futures checkpoints saved; completed entry files '+str(sum(r['status']=='processed' for r in s.r['receipts'].values()))+'/17',flush=True)

def inventories(s,definitions):
    for w in s.doc['windows']:
        j=next(j for j in s.jobs if j['day']==w['entry_date']);r=s.r['receipts'].get(j['label'],{})
        if r.get('status')!='processed':continue
        checkpoint=verify_export(s.out/r['export'])
        s.r['window_selections'][w['window_id']]=select_window(definitions,w,checkpoint);s.checkpoint()
    chosen=[v for v in s.r['window_selections'].values() if v['status']=='selected' and v['definition_path_valid']]
    s.r['inventory_summary']=dict(evaluated_windows=len(s.r['window_selections']),definition_valid_windows=len(chosen),minimum_required_per_target=15,
        all_entries_evaluated=len(s.r['window_selections'])==17,note='Definition/anchor feasibility only. Does not establish quote, calibration, execution or hedge coverage.')
    s.checkpoint();return chosen

def option_estimates(s,selected):
    for w in selected:
        for day in w['path_days']:
            label=w['window_id']+'_'+day
            q=dict(dataset='GLBX.MDP3',schema='mbp-1',stype_in='instrument_id',symbols=[str(x) for x in sorted(r['instrument_id'] for r in w['inventory'])],start=utc(day,'15:20').isoformat(),end=utc(day,'16:00').isoformat())
            prior=s.r['option_estimates'].get(label,{})
            if prior.get('query')==q and s.fresh(prior):continue
            cost=float(s.metadata('get_cost',label,**q));size=int(s.metadata('get_billable_size',label,**q))
            if not math.isfinite(cost) or cost<0 or size<0:raise Halt('Invalid option metadata estimate')
            s.r['option_estimates'][label]=dict(query=q,estimated_usd=cost,billable_bytes=size,time_utc=now());s.checkpoint()
    labels={w['window_id']+'_'+d for w in selected for d in w['path_days']}
    total=s.projection()+sum(s.r['option_estimates'][k]['estimated_usd'] for k in labels)
    s.r['cost_screen']=dict(definitions_plus_all_sample_futures_estimate_usd=s.projection(),selected_option_requests=len(labels),planned_total_estimate_usd=total,within_80_planned_cap=total<=80,within_68_reported_credit=total<=68,option_acquisition_ready=False,note='Only successfully selected inventories priced. Expansion and full option/replay implementation remain pending; this stage never buys options.')
    s.checkpoint()

def execute(client,db,out,definitions,download=False,local_only=False,max_days=0,sleeper=time.sleep):
    s=Session(client,out,sleeper);stop=None
    try:
        for j in s.jobs:
            if not s.verify_processed(j) and s.r['receipts'].get(j['label'],{}).get('status')=='request_started':raise Halt('Uncertain prior paid attempt; no automatic repeat')
        for j in s.jobs:
            if s.r['receipts'].get(j['label'],{}).get('status')=='downloaded':process_one(s,db,j)
        if local_only:inventories(s,definitions);print('Local recovery finished; zero API calls.',flush=True);return s
        for j in s.all_jobs:
            if j['label'] not in s.r['receipts'] and not s.fresh(s.r['estimates'].get(j['label'],{})):s.estimate(j)
        s.r['discovery_projection_usd']=s.projection();s.checkpoint()
        if s.projection()>14:raise Halt('Full discovery projection exceeds $14; no new paid request sent')
        if not download:print(f'Metadata check complete: discovery projection ${s.projection():.6f}; no downloads.',flush=True);return s
        count=0
        for j in s.jobs:
            if s.verify_processed(j):continue
            condition=s.metadata('get_dataset_condition',j['day'],dataset='GLBX.MDP3',start_date=j['day'],end_date=j['day'])
            s.r['conditions'][j['day']]=dict(values=condition,checked_at_utc=now());s.checkpoint()
            if not condition or any(x.get('date')!=j['day'] or x.get('condition')!='available' for x in condition):raise Halt('Entry date condition changed; preserve release for review')
            process_one(s,db,j);count+=1
            if max_days and count>=max_days:break
        selected=inventories(s,definitions)
        done=all(s.r['receipts'].get(j['label'],{}).get('status')=='processed' for j in s.jobs)
        s.r['entry_downloads_complete']=done;s.checkpoint()
        if done:
            option_estimates(s,selected);s.r['complete']=True;s.checkpoint()
            print(f'Entry stage complete: {len(selected)}/17 windows pass definition/anchor selection. No option quotes purchased.',flush=True)
        else:print('Run-length limit reached; rerun the same command to continue.',flush=True)
    except (Exception,KeyboardInterrupt) as exc:
        stop=exc;s.log('runner','entry_stage',exc,1)
        s.r['last_stop']=dict(time_utc=now(),reason=str(exc) if isinstance(exc,Halt) else type(exc).__name__);s.checkpoint();print('Stopped: '+s.r['last_stop']['reason'],flush=True)
    finally:print('Return '+str(s.bundle()),flush=True)
    if stop:raise Halt('Stage paused; receipts and review ZIP preserved') from None
    return s

def main():
    p=argparse.ArgumentParser(description=__doc__);m=p.add_mutually_exclusive_group();m.add_argument('--download',action='store_true');m.add_argument('--check',action='store_true');m.add_argument('--process-local',action='store_true')
    p.add_argument('--definitions',type=Path,default=Path('outputs/evaluation_v2_definitions'));p.add_argument('--output',type=Path,default=Path('outputs/evaluation_v21_entry_discovery'));p.add_argument('--max-days',type=int,default=0);a=p.parse_args()
    validate()
    if a.max_days<0:raise Halt('max-days must be nonnegative')
    if not(a.download or a.check or a.process_local):print('Offline release verified: 17 entry futures requests; no option purchases. Use --download to run the bounded entry pilot.');return
    audit(a.definitions)
    if a.output.resolve()==a.definitions.resolve():raise Halt('Use the new entry output directory, not the definitions directory')
    if not a.process_local and not os.environ.get('DATABENTO_API_KEY'):raise Halt('Use your existing private DATABENTO_API_KEY setup')
    import databento as db
    a.output.mkdir(parents=True,exist_ok=True)
    with (a.definitions/'run.lock').open('w') as parent_lock,(a.output/'run.lock').open('w') as lock:
        fcntl.flock(parent_lock,fcntl.LOCK_EX|fcntl.LOCK_NB);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        marker=a.definitions/'v21_entry_discovery_link.json'
        binding=dict(output=str(a.output.resolve()),release_sha256=sha(ROOT/'release.json'))
        if marker.exists():
            if json.loads(marker.read_text())!=binding:raise Halt('This definitions checkpoint is linked to another entry output; do not start a duplicate purchase')
            if not(a.output/'entry_discovery_report.json').exists():raise Halt('Linked entry report missing; recover it before any new requests')
        else:
            # Persist an empty/local session first. No paid request can precede this link.
            Session(None,a.output);save(marker,binding)
        execute(None if a.process_local else db.Historical(),db,a.output,a.definitions,a.download,a.process_local,a.max_days)
if __name__=='__main__':
    try:main()
    except (Halt,OSError,ImportError,ValueError) as exc:
        print(str(exc) if isinstance(exc,Halt) else 'Setup/audit error: '+type(exc).__name__,file=sys.stderr);sys.exit(1)
