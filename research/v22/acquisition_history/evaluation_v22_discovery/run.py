"""Bounded v2.2 discovery: 72 definitions and at most six entry futures, no option quotes."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,fcntl,importlib.metadata,json,math,os,shutil,sys,threading,time,zipfile
import pandas as pd
import check as preflight
from definitions_reader import Halt,sha,save,now,error_info,compact_definitions,check_day
from audit_definitions import eligible,utc
from events import compact,verify_export
from universe import select_window
ROOT=Path(__file__).resolve().parent
SOURCE_FILES=['CALENDAR_REVIEW.md','EXPANSION_PROTOCOL.md','INPUT_SHA256.json','PREFLIGHT_AUDIT.json','REUSE_PROVENANCE.json','audit_definitions.py','check.py','definitions_reader.py','events.py','evidence/entry_discovery_report.json','evidence/entry_release.json','evidence/expansion_preflight.json','evidence/original_manifest.json','mbp_audit.py','plan.json','plan.sha256','run.py','scope.py','selection_rules.py','universe.py']


def validate():
    plan=preflight.validate()
    release=json.loads((ROOT/'release.json').read_text())
    hashes=json.loads((ROOT/'SOURCE_SHA256.json').read_text())
    if sha(ROOT/'release.json')!=(ROOT/'release.sha256').read_text().strip():raise Halt('Release checksum changed')
    if any(sha(ROOT/n)!=h for n,h in hashes.items()):raise Halt('Source or evidence changed')
    if set(hashes)!=set(SOURCE_FILES):raise Halt('Source manifest inventory differs')
    base=json.loads((ROOT/'evidence/expansion_preflight.json').read_text())
    if sha(ROOT/'evidence/expansion_preflight.json')!=release['baseline_preflight_sha256']:raise Halt('Preflight evidence changed')
    if not base['complete'] or base['errors'] or base['condition_flags'] or base['paid_downloads']!=0:raise Halt('Preflight is not the reviewed complete report')
    if base['plan_sha256']!=sha(ROOT/'plan.json') or base['source_manifest_sha256']!=sha(ROOT/'INPUT_SHA256.json'):raise Halt('Preflight scope differs')
    if set(base['estimates'])!={j['label'] for j in plan['requests']}:raise Halt('Preflight request inventory differs')
    for j in plan['requests']:
        if any(base['estimates'][j['label']][k]!=j[k] for k in j):raise Halt('Preflight query differs')
    entries={w['entry_date'] for w in plan['new_windows']}
    jobs=[j for j in plan['requests'] if j['kind'] in ['additional_future_definition','additional_option_definitions'] or j['kind']=='additional_future' and j['day'] in entries]
    if release['paid_requests']!=jobs or len(jobs)!=78 or release['new_windows']!=plan['new_windows']:raise Halt('Paid scope differs')
    if (release['stage_cap_usd'],release['discovery_cap_usd'],release['planned_total_cap_usd'],release['hard_total_cap_usd'])!=(2.5,18,80,100):raise Halt('Caps differ')
    if release['prior_reserved_or_completed_usd']!=plan['prior_reserved_or_completed_usd']:raise Halt('Prior reservations differ')
    return release,plan,base


def fresh(e):
    try:
        age=(datetime.now(timezone.utc)-datetime.fromisoformat(e['time_utc'])).total_seconds()
        return 0<=age<=21600 and math.isfinite(e['estimated_usd']) and e['estimated_usd']>=0 and e['billable_bytes']>=0
    except (KeyError,TypeError,ValueError):return False


class Session(preflight.Preflight):
    def __init__(self,client,out,sleeper=time.sleep,heartbeat_seconds=20):
        self.doc,self.plan,base=validate();self.client=client;self.out=Path(out);self.out.mkdir(parents=True,exist_ok=True)
        self.sleeper=sleeper;self.interval=heartbeat_seconds;self.jobs=self.doc['paid_requests'];self.path=self.out/'expanded_discovery_report.json'
        identity=dict(release_sha256=sha(ROOT/'release.json'),source_manifest_sha256=sha(ROOT/'SOURCE_SHA256.json'))
        self.r=json.loads(self.path.read_text()) if self.path.exists() else dict(**identity,stage='v22_definitions_and_entry_futures',receipts={},estimates=base['estimates'],conditions=base['conditions'],errors=[],daily_checks={},window_selections={},option_estimates={},complete=False,option_acquisition_ready=False)
        if any(self.r.get(k)!=v for k,v in identity.items()):raise Halt('Checkpoint belongs to another release; preserve it for review')
        jobs={j['label']:j for j in self.jobs}
        for label,r in self.r['receipts'].items():
            if label not in jobs or r['query']!=jobs[label]['query'] or r['status'] not in ['request_started','downloaded','processed']:raise Halt('Paid receipt scope/status differs')
            if not math.isfinite(r['estimated_usd']) or r['estimated_usd']<0:raise Halt('Invalid cost reservation')
            if r['status']=='processed' and r['export']!=self.export_path(jobs[label]).name:raise Halt('Unexpected export path')
        specs={j['label']:j for j in self.plan['requests']}
        for label,e in self.r['estimates'].items():
            if label not in specs or any(e.get(k)!=v for k,v in specs[label].items()):raise Halt('Metadata scope mismatch')
            if not math.isfinite(e['estimated_usd']) or e['estimated_usd']<0 or e['billable_bytes']<0:raise Halt('Invalid cached estimate')
        self.stop_event=threading.Event();self.phase='starting';self.phase_start=time.monotonic()
        versions={}
        for n in ['databento','databento-dbn','pandas','numpy']:
            try:versions[n]=importlib.metadata.version(n)
            except importlib.metadata.PackageNotFoundError:versions[n]=None
        self.r['runtime']=dict(python=sys.version,packages=versions);self.checkpoint()
    def stage_used(self):return sum(r['estimated_usd'] for r in self.r['receipts'].values())
    def checkpoint(self):
        self.r.update(updated_at_utc=now(),stage_reserved_or_completed_usd=self.stage_used(),total_reserved_or_completed_usd=self.doc['prior_reserved_or_completed_usd']+self.stage_used(),free_disk_bytes=shutil.disk_usage(self.out).free,processed_paid_requests=sum(r['status']=='processed' for r in self.r['receipts'].values()))
        save(self.path,self.r)
    def heartbeat(self):
        while not self.stop_event.wait(self.interval):
            print(f'Heartbeat: {self.phase}; elapsed {time.monotonic()-self.phase_start:.0f}s; {self.r["processed_paid_requests"]}/78 paid scopes processed; {len(self.r["option_estimates"])}/36 possible new option estimates saved',flush=True)
    def set_phase(self,text):
        self.phase=text;self.phase_start=time.monotonic();print(text,flush=True)
    def export_path(self,j):
        if j['kind']=='additional_future':return self.out/(j['label']+'.compact.zip')
        return self.out/(j['day']+'_'+j['kind'].removeprefix('additional_')+'.csv.gz')
    def raw_path(self,j):return self.out/(j['label']+'.partial.dbn')
    def verify(self,j):
        r=self.r['receipts'].get(j['label'])
        if not r:return False
        if r['status']=='request_started':raise Halt(j['label']+': uncertain paid attempt; no automatic repeat; return review ZIP')
        raw=self.raw_path(j)
        if r['status']=='downloaded':
            if not raw.exists() or sha(raw)!=r['raw_sha256']:raise Halt('Downloaded bytes missing/changed; no redownload')
            return False
        export=self.export_path(j)
        if not export.exists() or sha(export)!=r['export_sha256']:raise Halt('Processed export missing/changed; no redownload')
        if raw.exists():
            if sha(raw)!=r['raw_sha256']:raise Halt('Unexpected raw bytes after commit')
            raw.unlink()
        return True
    def estimate(self,j,force=False):
        old=self.r['estimates'].get(j['label'],{})
        if not force and fresh(old):return old
        cost=float(self.metadata('get_cost',j['label'],**j['query']));size=int(self.metadata('get_billable_size',j['label'],**j['query']))
        if not math.isfinite(cost) or cost<0 or size<0:raise Halt('Invalid metadata estimate')
        e=dict(**j,estimated_usd=cost,billable_bytes=size,time_utc=now());self.r['estimates'][j['label']]=e;self.checkpoint();return e
    def projections(self):
        outstanding=[j for j in self.plan['requests'] if j['label'] not in self.r['receipts']]
        cost=lambda j:self.r['estimates'][j['label']]['estimated_usd']
        used=self.doc['prior_reserved_or_completed_usd']+self.stage_used()
        return dict(stage=self.stage_used()+sum(cost(j) for j in self.jobs if j['label'] not in self.r['receipts']),discovery=used+sum(cost(j) for j in outstanding if j['kind']!='existing_selected_options'),known=used+sum(cost(j) for j in outstanding))
    def budget(self):
        p=self.projections();self.r['budget_projection']=p;self.checkpoint()
        if p['stage']>2.5:raise Halt('Stage projection exceeds $2.50; no request sent')
        if p['discovery']>18:raise Halt('Full discovery projection exceeds $18; no request sent')
        if p['known']>80 or self.doc['prior_reserved_or_completed_usd']+self.stage_used()>100:raise Halt('Study budget gate failed; no request sent')
    def refresh_remaining(self):
        for n,j in enumerate(self.plan['requests'],1):
            if j['label'] not in self.r['receipts']:
                if not fresh(self.r['estimates'].get(j['label'],{})):
                    self.set_phase(f'Refreshing study budget {n}/295: '+j['label']);self.estimate(j)
        self.budget()
    def condition(self,day):
        values=self.metadata('get_dataset_condition',day,dataset='GLBX.MDP3',start_date=day,end_date=day)
        self.r['conditions'][day]=dict(values=values,time_utc=now());self.checkpoint()
        if not values or any(v.get('date')!=day or v.get('condition')!='available' for v in values):raise Halt(day+': dataset condition changed; no silent replacement')
    def get(self,j):
        if j not in self.jobs:raise Halt('Request outside allowed 72 definitions / six entry futures')
        if self.verify(j):return None
        raw=self.raw_path(j);rec=self.r['receipts'].get(j['label'])
        if rec:return raw
        if raw.exists():raise Halt('Unreceipted raw file; preserve for review')
        self.refresh_remaining();self.condition(j['day']);e=self.estimate(j,force=True);self.budget()
        need=2*e['billable_bytes']+128*1024**2
        if shutil.disk_usage(self.out).free<need:raise Halt(f'Low disk: need {need} bytes before request; no request sent')
        self.r['receipts'][j['label']]=dict(query=j['query'],status='request_started',estimated_usd=e['estimated_usd'],started_at_utc=now());self.checkpoint()
        self.set_phase('Downloading '+j['label'])
        try:self.client.timeseries.get_range(**j['query'],path=str(raw))
        except (Exception,KeyboardInterrupt) as exc:
            self.r['errors'].append(dict(time_utc=now(),label=j['label'],endpoint='timeseries.get_range',**error_info(exc)));self.checkpoint()
            raise Halt('Paid request interrupted; reservation and partial bytes retained; no automatic paid retry') from None
        if not raw.exists() or raw.stat().st_size==0:raise Halt('Empty response; paid reservation retained for review')
        self.r['receipts'][j['label']].update(status='downloaded',raw_sha256=sha(raw),raw_bytes=raw.stat().st_size);self.checkpoint();return raw
    def process(self,db,j,local=False):
        if self.verify(j):return
        if local:
            if self.r['receipts'].get(j['label'],{}).get('status')!='downloaded':return
            raw=self.raw_path(j)
        else:raw=self.get(j)
        if raw is None:return
        self.set_phase('Processing '+j['label']);export=self.export_path(j)
        if j['kind']=='additional_future':
            fid=self.r['daily_checks'][j['day']]['future_id'];summary=compact(db,raw,j['day'],fid,export)
            if summary['day']!=j['day'] or summary['future_id']!=fid:raise Halt('Futures export identity differs')
        else:
            d=compact_definitions(db,raw,j['day']);tmp=export.with_suffix('.tmp')
            d.to_csv(tmp,index=False,compression='gzip');pd.read_csv(tmp,compression='gzip',low_memory=False);tmp.replace(export)
        rec=self.r['receipts'][j['label']]
        if sha(raw)!=rec['raw_sha256']:raise Halt('Raw bytes changed during processing')
        rec.update(status='processed',export=export.name,export_sha256=sha(export));self.checkpoint();raw.unlink()
        print(f'Saved {j["label"]}; {self.r["processed_paid_requests"]}/78 paid scopes processed; stage reserved/completed ${self.stage_used():.6f}',flush=True)
    def daily(self):
        for w in self.doc['new_windows']:
            for day in w['path_days']:
                group=[j for j in self.jobs if j['day']==day and j['kind']!='additional_future']
                if all(self.r['receipts'].get(j['label'],{}).get('status')=='processed' for j in group):
                    checked=check_day(self.out,day,w['future'])
                    if day in self.r['daily_checks'] and self.r['daily_checks'][day]!=checked:raise Halt('Daily definition checks changed')
                    self.r['daily_checks'][day]=checked;self.checkpoint()
    def window(self,w):
        if not all(d in self.r['daily_checks'] for d in w['path_days']):return None
        ids={self.r['daily_checks'][d]['future_id'] for d in w['path_days']}
        if len(ids)!=1:raise Halt('Underlying ID changed inside new window')
        fid=ids.pop();d=eligible(self.out,w['entry_date'],fid,w['future']);t=utc(w['entry_date']);end=utc(w['exit_date'],'15:45');chosen=[]
        if d.instrument_id.duplicated().any() or not d.strike_price.gt(0).all():raise Halt('Invalid entry definition identities or strikes')
        for target in [30,14]:
            low,high=(21,45) if target==30 else (7,60)
            pool=[e for e in sorted(d.expiration.unique()) if e not in chosen and low<=(e-t).total_seconds()/86400<=high and (e-end).total_seconds()/86400>=7]
            if not pool:return dict(**w,future_id=fid,status='failed',reason='missing_primary_or_short_expiry',target_days=target)
            chosen.append(min(pool,key=lambda e:(abs((e-t).total_seconds()/86400-target),e)))
        return dict(**w,future_id=fid,primary_expiry=str(chosen[0]),expiry_inventory=[dict(expiry=str(e)) for e in chosen])
    def inventories(self):
        for w in self.doc['new_windows']:
            prepared=self.window(w)
            if prepared is None:continue
            if prepared.get('status')=='failed':result=prepared
            else:
                j=next(j for j in self.jobs if j['kind']=='additional_future' and j['day']==w['entry_date'])
                if not self.verify(j):continue
                result=select_window(self.out,prepared,verify_export(self.export_path(j)))
            previous=self.r['window_selections'].get(w['window_id'])
            # Retain original choices. Only harmless float roundoff may differ after a runtime change.
            if previous is not None:
                def stable(x):
                    if isinstance(x,dict):return {k:stable(v) for k,v in x.items() if k not in ['error','log_moneyness']}
                    if isinstance(x,list):return [stable(v) for v in x]
                    return x
                if stable(previous)!=stable(result):raise Halt('Locked selection changed; preserve for review')
            else:self.r['window_selections'][w['window_id']]=result
            self.checkpoint()
        return [w for w in self.r['window_selections'].values() if w['status']=='selected' and w['definition_path_valid']]
    def price_options(self,selected):
        for w in selected:
            for day in w['path_days']:
                label=w['window_id']+'_'+day
                q=dict(dataset='GLBX.MDP3',schema='mbp-1',stype_in='instrument_id',symbols=[str(x) for x in sorted(r['instrument_id'] for r in w['inventory'])],start=utc(day,'15:20').isoformat(),end=utc(day,'16:00').isoformat())
                prior=self.r['option_estimates'].get(label,{})
                if prior.get('query')==q and fresh(prior):continue
                cost=float(self.metadata('get_cost',label,**q));size=int(self.metadata('get_billable_size',label,**q))
                if not math.isfinite(cost) or cost<0 or size<0:raise Halt('Invalid selected-option metadata')
                self.r['option_estimates'][label]=dict(query=q,estimated_usd=cost,billable_bytes=size,time_utc=now());self.checkpoint()
                print(f'Option metadata saved {len(self.r["option_estimates"])}/36 possible scopes: {label}',flush=True)
    def summarize(self):
        selected=[w for w in self.r['window_selections'].values() if w['status']=='selected' and w['definition_path_valid']]
        labels={w['window_id']+'_'+d for w in selected for d in w['path_days']}
        priced=labels<=self.r['option_estimates'].keys();p=self.projections()
        fresh_base=all(fresh(self.r['estimates'].get(j['label'],{})) for j in self.plan['requests'] if j['label'] not in self.r['receipts'])
        fresh_options=priced and all(fresh(self.r['option_estimates'][k]) for k in labels)
        total=p['known']+sum(self.r['option_estimates'][k]['estimated_usd'] for k in labels if k in self.r['option_estimates'])
        self.r['cost_screen']=dict(expanded_discovery_projection_usd=p['discovery'],known_subtotal_before_new_options_usd=p['known'],new_selected_option_requests=len(labels),new_selected_options_priced=priced,all_estimates_fresh=fresh_base and fresh_options,projected_total_for_selected_windows_usd=total,all_six_new_windows_definition_valid=len(selected)==6,within_80_planned_cap=priced and fresh_base and fresh_options and total<=80,within_68_reported_credit=priced and fresh_base and fresh_options and total<=68,option_acquisition_ready=False)
        self.r['inventory_summary']=dict(new_windows_evaluated=len(self.r['window_selections']),new_definition_valid_windows=len(selected),maximum_potential_windows_including_existing=17+len(selected),minimum_windows_per_target=20,minimum_per_block=3,note='Definition/anchor feasibility only; full quote, fit, execution and P&L coverage still unknown. Failed windows are retained.')
    def bundle(self):
        path=self.out.parent/'evaluation_v22_discovery_review.zip';tmp=path.with_suffix('.tmp.zip')
        sources=json.loads((ROOT/'SOURCE_SHA256.json').read_text())
        exports=[];issues=[]
        for j in self.jobs:
            rec=self.r['receipts'].get(j['label'],{})
            if rec.get('status')=='processed':
                p=self.export_path(j)
                if not p.exists() or sha(p)!=rec['export_sha256']:
                    issues.append(dict(label=j['label'],export=p.name,reason='missing_or_changed_export_omitted'))
                else:exports.append(p)
        self.r['bundle_issues']=issues;self.checkpoint()
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
            z.write(self.path,self.path.name)
            for n in list(sources)+['release.json','release.sha256','SOURCE_SHA256.json','README.md','PROJECT_RECOVERY_BRIEF.md']:z.write(ROOT/n,n)
            for p in exports:z.write(p,p.name)
        tmp.replace(path);return path


def execute(client,db,out,download=False,local_only=False,max_requests=0,sleeper=time.sleep):
    s=Session(client,out,sleeper);s.r.update(complete=False,last_run_outcome='running');s.checkpoint()
    worker=threading.Thread(target=s.heartbeat,daemon=True);worker.start();count=0
    try:
        # Reconcile every receipt before any network or new paid dispatch.
        for j in s.jobs:s.verify(j)
        for j in s.jobs:
            if j['kind']!='additional_future':s.process(db,j,local=True)
        s.daily()
        for j in s.jobs:
            if j['kind']=='additional_future':s.process(db,j,local=True)
        s.inventories()
        if local_only:s.r['last_run_outcome']='local_processing_finished';return s
        s.refresh_remaining()
        if not download:s.r['last_run_outcome']='metadata_check_finished';return s
        for j in s.jobs:
            if j['kind']=='additional_future' or s.verify(j):continue
            s.process(db,j);count+=1
            if max_requests and count>=max_requests:s.r['last_run_outcome']='requested_limit';return s
        s.daily()
        for w in s.doc['new_windows']:
            prepared=s.window(w)
            if prepared is None:raise Halt('Definitions unexpectedly incomplete')
            if prepared.get('status')=='failed':continue
            j=next(j for j in s.jobs if j['kind']=='additional_future' and j['day']==w['entry_date'])
            if s.verify(j):continue
            s.process(db,j);count+=1
            if max_requests and count>=max_requests:s.r['last_run_outcome']='requested_limit';return s
        selected=s.inventories();s.refresh_remaining();s.price_options(selected)
        s.r['complete']=len(s.r['daily_checks'])==36 and len(s.r['window_selections'])==6
        s.r['last_run_outcome']='complete' if s.r['complete'] else 'incomplete'
    except (Exception,KeyboardInterrupt) as exc:
        s.r['errors'].append(dict(time_utc=now(),endpoint='runner',**error_info(exc)))
        s.r['last_stop']=dict(time_utc=now(),reason=str(exc) if isinstance(exc,Halt) else type(exc).__name__,phase=s.phase)
        s.r['last_run_outcome']='paused';print('Stopped: '+s.r['last_stop']['reason'],flush=True)
    finally:
        s.stop_event.set();worker.join(timeout=2);s.r['current_operation']=None;s.summarize();s.checkpoint()
        print(f'Complete={s.r["complete"]}; definitions checked {len(s.r["daily_checks"])}/36; windows resolved {len(s.r["window_selections"])}/6; option quotes purchased=0',flush=True)
        print('Return '+str(s.bundle()),flush=True)
    return s


def verify_parent(parent):
    path=Path(parent);r=json.loads((path/'entry_discovery_report.json').read_text());base=json.loads((ROOT/'evidence/entry_discovery_report.json').read_text())
    for k in ['release_sha256','source_manifest_sha256','receipts','definitions_reserved_usd','window_selections']:
        if r.get(k)!=base.get(k):raise Halt('Existing entry checkpoint differs from reviewed baseline: '+k)
    if not r.get('complete'):raise Halt('Existing entry stage incomplete')
    for rec in r['receipts'].values():
        if Path(rec['export']).name!=rec['export'] or sha(path/rec['export'])!=rec['export_sha256']:raise Halt('Prior entry export missing/changed')
    return path


def bind(parent,out):
    marker=parent/'v22_discovery_link.json';binding=dict(output=str(out.resolve()),release_sha256=sha(ROOT/'release.json'))
    if marker.exists():
        if json.loads(marker.read_text())!=binding:raise Halt('Existing entry checkpoint linked to another expansion output; no duplicate purchase')
        if not (out/'expanded_discovery_report.json').exists():raise Halt('Linked expansion report missing; restore it before resuming')
    else:
        Session(None,out);save(marker,binding)


def main():
    p=argparse.ArgumentParser(description=__doc__);m=p.add_mutually_exclusive_group();m.add_argument('--download',action='store_true');m.add_argument('--check',action='store_true');m.add_argument('--process-local',action='store_true')
    p.add_argument('--parent-entry',type=Path,default=Path('outputs/evaluation_v21_entry_discovery'));p.add_argument('--output',type=Path,default=Path('outputs/evaluation_v22_discovery'));p.add_argument('--max-requests',type=int,default=0);a=p.parse_args();validate()
    if a.max_requests<0:raise Halt('max-requests must be nonnegative')
    if not(a.download or a.check or a.process_local):print('Offline release verified: 72 definitions + at most six entry futures; stage cap $2.50; no option quote purchases.');return
    parent=verify_parent(a.parent_entry)
    if parent.resolve()==a.output.resolve():raise Halt('Use the new expansion output directory')
    if not a.process_local and not os.environ.get('DATABENTO_API_KEY'):raise Halt('Use existing private DATABENTO_API_KEY setup')
    import databento as db
    a.output.mkdir(parents=True,exist_ok=True)
    with (parent/'run.lock').open('w') as p_lock,(a.output/'run.lock').open('w') as lock:
        fcntl.flock(p_lock,fcntl.LOCK_EX|fcntl.LOCK_NB);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);bind(parent,a.output)
        s=execute(None if a.process_local else db.Historical(),db,a.output,a.download,a.process_local,a.max_requests)
    if s.r['last_run_outcome']=='paused' or a.download and not s.r['complete']:sys.exit(1)
if __name__=='__main__':
    try:main()
    except (Halt,OSError,ValueError,ImportError) as exc:
        print(str(exc) if isinstance(exc,Halt) else 'Setup/lock/audit error: '+type(exc).__name__,file=sys.stderr);sys.exit(1)
