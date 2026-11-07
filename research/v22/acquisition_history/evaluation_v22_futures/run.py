"""Finish 115 futures days and price disk-safe option batches. No option purchases."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,fcntl,importlib.metadata,json,math,os,shutil,sys,threading,time,zipfile
from definitions_reader import Halt,sha,save,now,error_info
from events import compact,verify_export
from batches import partition,verify_partition
ROOT=Path(__file__).resolve().parent
SOURCES=['run.py','batches.py','events.py','mbp_audit.py','audit_definitions.py','definitions_reader.py','DISCOVERY_AUDIT.json','CALENDAR_REVIEW.md','EXPANSION_PROTOCOL.md','evidence/entry_discovery_report.json','evidence/expanded_discovery_report.json','evidence/entry_release.json']


def validate():
    doc=json.loads((ROOT/'release.json').read_text());m=json.loads((ROOT/'SOURCE_SHA256.json').read_text())
    if sha(ROOT/'release.json')!=(ROOT/'release.sha256').read_text().strip() or set(m)!=set(SOURCES) or any(sha(ROOT/k)!=v for k,v in m.items()):raise Halt('Frozen source/evidence/scope mismatch')
    old=json.loads((ROOT/'evidence/entry_discovery_report.json').read_text());new=json.loads((ROOT/'evidence/expanded_discovery_report.json').read_text())
    if not old['complete'] or not new['complete'] or new['bundle_issues']:raise Halt('Reviewed baselines incomplete')
    if (doc['stage_cap_usd'],doc['discovery_cap_usd'],doc['planned_total_cap_usd'],doc['hard_total_cap_usd'],doc['option_batch_max_billable_bytes'])!=(11,18,80,100,32*1024**2):raise Halt('Budget or batch cap changed')
    prior=old['definitions_reserved_usd']+sum(x['estimated_usd'] for x in old['receipts'].values())+sum(x['estimated_usd'] for x in new['receipts'].values())
    if abs(prior-doc['prior_reserved_or_completed_usd'])>1e-12:raise Halt('Prior reservation mismatch')
    windows={**old['window_selections'],**new['window_selections']}
    if len(windows)!=23 or len(doc['paid_requests'])!=115 or len(doc['all_future_days'])!=138 or len(doc['option_parents'])!=138 or len(doc['prior_futures'])!=23:raise Halt('Release scope count differs')
    if {w['window_id'] for w in doc['windows']}!=set(windows):raise Halt('Window scope differs')
    for w in doc['windows']:
        if any(w[k]!=windows[w['window_id']][k] for k in w):raise Halt('Locked window identity changed')
    known_queries=[x['query'] for x in new['estimates'].values() if x['kind'] in ['additional_future','existing_remaining_future']]+[x['query'] for x in old['receipts'].values()]
    for j in doc['all_future_days']:
        w=windows[j['window_id']]
        if j['day'] not in w['path_days'] or j['future_id']!=w['future_id'] or j['future']!=w['future'] or j['query'] not in known_queries:raise Halt('Future query/identity differs')
        if j['query']['schema']!='mbp-1' or j['query']['stype_in']!='raw_symbol' or j['query']['symbols']!=[j['future']]:raise Halt('Only explicit futures quotes allowed')
    sizes={e['day']:e['billable_bytes'] for e in new['estimates'].values() if e['kind'] in ['additional_future','existing_remaining_future']}
    expected_paid=sorted([j for j in doc['all_future_days'] if j['day'] not in doc['prior_futures']],key=lambda j:(-sizes[j['day']],j['day']))
    if doc['paid_requests']!=expected_paid:raise Halt('Remaining-futures scope or frozen size order differs')
    for j in doc['option_parents']:
        w=windows[j['window_id']];q=j['query']
        if j['day'] not in w['path_days'] or q['symbols']!=[str(i) for i in sorted(x['instrument_id'] for x in w['inventory'])]:raise Halt('Option parent differs from locked inventory')
        original=(old if j['window_id'] in old['window_selections'] else new)['option_estimates'][j['label']]['query']
        if q!=original:raise Halt('Option query changed')
    return doc,old,new


def fresh(e):
    try:
        age=(datetime.now(timezone.utc)-datetime.fromisoformat(e['time_utc'])).total_seconds()
        return 0<=age<=21600 and math.isfinite(e['estimated_usd']) and e['estimated_usd']>=0 and e['billable_bytes']>=0
    except (KeyError,TypeError,ValueError):return False


def collect_prior(doc,entry,expansion):
    """Verify actual parent reports/exports, then return the 23 reusable samples."""
    roots=dict(entry=Path(entry),expansion=Path(expansion))
    for name,filename in [('entry','entry_discovery_report.json'),('expansion','expanded_discovery_report.json')]:
        current=json.loads((roots[name]/filename).read_text());baseline=json.loads((ROOT/'evidence'/filename).read_text())
        for field in ['release_sha256','source_manifest_sha256','receipts','window_selections']:
            if current.get(field)!=baseline.get(field):raise Halt('Parent checkpoint changed: '+name+'/'+field)
        if not current.get('complete'):raise Halt('Parent incomplete: '+name)
        for rec in current['receipts'].values():
            p=roots[name]/rec['export']
            if p.name!=rec['export'] or not p.exists() or sha(p)!=rec['export_sha256']:raise Halt('Parent export missing/changed: '+name)
    prior={}
    for day,rec in doc['prior_futures'].items():
        p=roots[rec['parent']]/rec['export'];s=verify_export(p)
        j=next(j for j in doc['all_future_days'] if j['day']==day)
        if s['day']!=day or s['future_id']!=j['future_id'] or sha(p)!=rec['export_sha256']:raise Halt('Prior future identity differs')
        prior[day]=dict(path=p,sha256=rec['export_sha256'],summary=s)
    return prior


class Session:
    def __init__(self,client,out,prior,sleeper=time.sleep,heartbeat_seconds=20):
        self.doc,self.old,self.new=validate();self.client=client;self.out=Path(out);self.out.mkdir(parents=True,exist_ok=True);self.prior=prior
        self.sleeper=sleeper;self.interval=heartbeat_seconds;self.jobs=self.doc['paid_requests'];self.path=self.out/'futures_and_batches_report.json'
        if set(prior)!=set(self.doc['prior_futures']):raise Halt('All 23 verified prior futures required')
        identity=dict(release_sha256=sha(ROOT/'release.json'),source_manifest_sha256=sha(ROOT/'SOURCE_SHA256.json'))
        self.r=json.loads(self.path.read_text()) if self.path.exists() else dict(**identity,stage='remaining_futures_and_option_batch_prices',receipts={},future_estimates={},option_nodes={},option_partitions={},conditions={},errors=[],complete=False,option_acquisition_ready=False)
        if any(self.r.get(k)!=v for k,v in identity.items()):raise Halt('Output belongs to different source/release')
        expected={j['label']:j for j in self.jobs}
        for label,rec in self.r['receipts'].items():
            if label not in expected or rec['query']!=expected[label]['query'] or rec['status'] not in ['request_started','downloaded','processed'] or not math.isfinite(rec['estimated_usd']) or rec['estimated_usd']<0:raise Halt('Receipt scope/status/cost differs')
            if rec['status']=='processed' and rec['export']!=label+'.compact.zip':raise Halt('Unexpected export name')
        for j in self.jobs:
            if j['label'] not in self.r['future_estimates']:
                e=next(e for e in self.new['estimates'].values() if e['query']==j['query']);self.r['future_estimates'][j['label']]={k:e[k] for k in ['query','estimated_usd','billable_bytes','time_utc']}
        for label,e in self.r['future_estimates'].items():
            if label not in expected or e['query']!=expected[label]['query']:raise Halt('Future metadata scope differs')
        for j in self.doc['option_parents']:
            key=j['label']+'__r'
            if key not in self.r['option_nodes']:
                e=next((e for e in self.new['estimates'].values() if e['query']==j['query']),None)
                if e is None:e=self.new['option_estimates'][j['label']]
                self.r['option_nodes'][key]={k:e[k] for k in ['query','estimated_usd','billable_bytes','time_utc']}
        for e in list(self.r['future_estimates'].values())+list(self.r['option_nodes'].values()):
            if not math.isfinite(e['estimated_usd']) or e['estimated_usd']<0 or e['billable_bytes']<0:raise Halt('Invalid cached estimate')
        versions={}
        for n in ['databento','databento-dbn','pandas','numpy']:
            try:versions[n]=importlib.metadata.version(n)
            except importlib.metadata.PackageNotFoundError:versions[n]=None
        self.r['runtime']=dict(python=sys.version,packages=versions);self.stop_event=threading.Event();self.phase='starting';self.phase_start=time.monotonic();self.checkpoint()
    def used(self):return sum(x['estimated_usd'] for x in self.r['receipts'].values())
    def checkpoint(self):
        self.r.update(updated_at_utc=now(),stage_reserved_or_completed_usd=self.used(),total_reserved_or_completed_usd=self.doc['prior_reserved_or_completed_usd']+self.used(),free_disk_bytes=shutil.disk_usage(self.out).free,processed_futures=sum(x['status']=='processed' for x in self.r['receipts'].values()))
        save(self.path,self.r)
    def phase_message(self,message):self.phase=message;self.phase_start=time.monotonic();print(message,flush=True)
    def heartbeat(self):
        while not self.stop_event.wait(self.interval):print(f'Heartbeat: {self.phase}; elapsed {time.monotonic()-self.phase_start:.0f}s; {self.r["processed_futures"]}/115 new futures saved; {len(self.r["option_partitions"])}/138 option date scopes partitioned',flush=True)
    def metadata(self,endpoint,label,**query):
        for attempt in range(1,6):
            self.r['current_operation']=dict(label=label,endpoint=endpoint,attempt=attempt,time_utc=now());self.checkpoint();self.phase_message(f'{label}: {endpoint}, attempt {attempt}/5')
            try:return getattr(self.client.metadata,endpoint)(**query)
            except Exception as exc:
                info=error_info(exc);self.r['errors'].append(dict(time_utc=now(),label=label,endpoint=endpoint,attempt=attempt,**info));self.checkpoint()
                retry=info['error_type'] in ['BentoServerError','TimeoutError','ConnectionError','ReadTimeout','ConnectTimeout','ReadTimeoutError','ConnectTimeoutError','ClientConnectionError','ServerDisconnectedError'] or info['http_status'] in [408,429,500,502,503,504]
                if not retry or attempt==5:raise Halt('Metadata paused; typed diagnostics saved') from None
                wait=[2,5,15,30][attempt-1];self.phase_message(f'Metadata retry backoff {wait}s');self.sleeper(wait)
    def estimate(self,collection,label,query,force=False):
        cached=self.r[collection].get(label,{})
        if cached and cached['query']!=query:raise Halt('Cached query mismatch')
        if not force and fresh(cached):return cached
        cost=float(self.metadata('get_cost',label,**query));size=int(self.metadata('get_billable_size',label,**query))
        if not math.isfinite(cost) or cost<0 or size<0:raise Halt('Invalid provider estimate')
        result=dict(query=query,estimated_usd=cost,billable_bytes=size,time_utc=now());self.r[collection][label]=result;self.checkpoint();return result
    def price_all(self):
        for j in self.jobs:
            if j['label'] not in self.r['receipts']:self.estimate('future_estimates',j['label'],j['query'])
        for n,parent in enumerate(self.doc['option_parents'],1):
            leaves=partition(parent,lambda key,q:self.estimate('option_nodes',key,q),self.doc['option_batch_max_billable_bytes'])
            self.r['option_partitions'][parent['label']]=leaves;self.checkpoint()
            print(f'Option batches {n}/138: {parent["label"]}, {len(leaves)} leaf requests, ${sum(x["estimated_usd"] for x in leaves):.6f}',flush=True)
        self.budget()
    def prices_ready(self):
        if any(not fresh(self.r['future_estimates'].get(j['label'],{})) for j in self.jobs if j['label'] not in self.r['receipts']):return False
        for p in self.doc['option_parents']:
            leaves=self.r['option_partitions'].get(p['label'])
            if not leaves:return False
            verify_partition(p,leaves,self.doc['option_batch_max_billable_bytes'])
            if any(not fresh(e) or self.r['option_nodes'].get(e['node_key'],{}).get('query')!=e['query'] or any(self.r['option_nodes'][e['node_key']][k]!=e[k] for k in ['estimated_usd','billable_bytes','time_utc']) for e in leaves):return False
        return True
    def budget(self):
        if not self.prices_ready():raise Halt('Complete fresh batch and futures prices required before paid request')
        stage=self.used()+sum(self.r['future_estimates'][j['label']]['estimated_usd'] for j in self.jobs if j['label'] not in self.r['receipts'])
        discovery=self.doc['prior_reserved_or_completed_usd']+stage
        options=sum(x['estimated_usd'] for leaves in self.r['option_partitions'].values() for x in leaves)
        total=discovery+options
        self.r['cost_screen']=dict(stage_projection_usd=stage,full_discovery_projection_usd=discovery,exact_option_batch_projection_usd=options,study_projection_usd=total,option_batch_requests=sum(map(len,self.r['option_partitions'].values())),within_68_reported_credit=total<=68,within_80_planned_cap=total<=80,option_acquisition_ready=False);self.checkpoint()
        if stage>11 or discovery>18 or total>80 or self.doc['prior_reserved_or_completed_usd']+self.used()>100:raise Halt('Stage/discovery/study cost limit exceeded; no new request sent')
    def export_path(self,j):return self.out/(j['label']+'.compact.zip')
    def raw_path(self,j):return self.out/(j['label']+'.partial.dbn')
    def verify(self,j):
        rec=self.r['receipts'].get(j['label'])
        if not rec:return False
        if rec['status']=='request_started':raise Halt('Uncertain paid attempt: '+j['label']+'; no automatic retry')
        raw=self.raw_path(j)
        if rec['status']=='downloaded':
            if not raw.exists() or sha(raw)!=rec['raw_sha256']:raise Halt('Downloaded bytes missing/changed; no repurchase')
            return False
        out=self.export_path(j)
        if not out.exists() or sha(out)!=rec['export_sha256']:raise Halt('Processed export missing/changed; no repurchase')
        if raw.exists():
            if sha(raw)!=rec['raw_sha256']:raise Halt('Unexpected raw bytes after commit')
            raw.unlink()
        return True
    def get(self,j):
        if j not in self.jobs:raise Halt('Only the 115 remaining futures queries may be purchased')
        if self.verify(j):return None
        raw=self.raw_path(j)
        if j['label'] in self.r['receipts']:return raw
        if raw.exists():raise Halt('Unreceipted raw file; preserve for review')
        if not self.prices_ready():self.price_all()
        values=self.metadata('get_dataset_condition',j['day'],dataset='GLBX.MDP3',start_date=j['day'],end_date=j['day'])
        self.r['conditions'][j['day']]=dict(values=values,time_utc=now());self.checkpoint()
        if not values or any(v.get('date')!=j['day'] or v.get('condition')!='available' for v in values):raise Halt('Dataset condition changed; no date substitution')
        e=self.estimate('future_estimates',j['label'],j['query'],force=True);self.budget()
        need=2*e['billable_bytes']+128*1024**2
        if shutil.disk_usage(self.out).free<need:raise Halt(f'Low disk: need {need} bytes before request; no request sent')
        self.r['receipts'][j['label']]=dict(query=j['query'],status='request_started',estimated_usd=e['estimated_usd'],started_at_utc=now());self.checkpoint();self.phase_message('Downloading '+j['label'])
        try:self.client.timeseries.get_range(**j['query'],path=str(raw))
        except (Exception,KeyboardInterrupt) as exc:
            self.r['errors'].append(dict(time_utc=now(),label=j['label'],endpoint='timeseries.get_range',**error_info(exc)));self.checkpoint()
            raise Halt('Paid download interrupted; reservation and raw file retained; no automatic paid retry') from None
        if not raw.exists() or raw.stat().st_size==0:raise Halt('Empty paid response; preserve reservation for review')
        self.r['receipts'][j['label']].update(status='downloaded',raw_sha256=sha(raw),raw_bytes=raw.stat().st_size);self.checkpoint();return raw
    def process(self,db,j,local=False):
        if self.verify(j):return
        if local:
            if self.r['receipts'].get(j['label'],{}).get('status')!='downloaded':return
            raw=self.raw_path(j)
        else:raw=self.get(j)
        if raw is None:return
        self.phase_message('Processing '+j['label']);out=self.export_path(j);s=compact(db,raw,j['day'],j['future_id'],out)
        if s['day']!=j['day'] or s['future_id']!=j['future_id']:raise Halt('Futures identity mismatch')
        rec=self.r['receipts'][j['label']]
        if sha(raw)!=rec['raw_sha256']:raise Halt('Raw changed while processing')
        rec.update(status='processed',export=out.name,export_sha256=sha(out));self.checkpoint();raw.unlink();print(f'Saved {self.r["processed_futures"]}/115 new futures dates; stage reserved/completed ${self.used():.6f}',flush=True)
    def coverage(self):
        daily={d:v['summary'] for d,v in self.prior.items()}
        for j in self.jobs:
            if self.r['receipts'].get(j['label'],{}).get('status')=='processed':
                p=self.export_path(j);rec=self.r['receipts'][j['label']]
                if p.exists() and sha(p)==rec['export_sha256']:daily[j['day']]=verify_export(p)
        windows={}
        for w in self.doc['windows']:
            delays={}
            for delay in ['0','60','300']:
                issues=[]
                for day in w['path_days']:
                    s=daily.get(day)
                    if s is None:issues.append(dict(day=day,reason='future_sample_not_processed'))
                    elif not s['decision_valid']:issues.append(dict(day=day,reason='invalid_decision_future'))
                    elif s['execution_by_delay_seconds'][delay] is None:issues.append(dict(day=day,reason='no_eligible_future_execution'))
                delays[delay]=dict(valid=not issues,issues=issues)
            windows[w['window_id']]=dict(block=w['block'],by_delay_seconds=delays)
        blocks=sorted({w['block'] for w in self.doc['windows']})
        counts={b:sum(w['block']==b and w['by_delay_seconds']['60']['valid'] for w in windows.values()) for b in blocks}
        valid=sum(counts.values());complete=len(daily)==138
        self.r['future_coverage']=dict(processed_dates=len(daily),all_138_dates_processed=complete,windows=windows,primary_60_second_valid_windows=valid,primary_valid_by_block=counts,future_only_gate_satisfied=complete and valid>=20 and all(n>=3 for n in counts.values()),excluded_original_window='2026q2_w1',note='Futures prerequisites only. Does not establish option availability, surface fits, hedging coverage or fills.')
        self.r['daily_checkpoints']=daily
    def bundle(self):
        exports=[];issues=[]
        for day,item in self.prior.items():
            p=item['path']
            if not p.exists() or sha(p)!=item['sha256']:issues.append(dict(day=day,reason='prior_future_export_missing_or_changed'))
            else:exports.append((p,'futures/'+day+'.compact.zip'))
        for j in self.jobs:
            rec=self.r['receipts'].get(j['label'],{})
            if rec.get('status')=='processed':
                p=self.export_path(j)
                if not p.exists() or sha(p)!=rec['export_sha256']:issues.append(dict(day=j['day'],reason='new_future_export_missing_or_changed'))
                else:exports.append((p,'futures/'+j['day']+'.compact.zip'))
        self.r['bundle_issues']=issues;self.checkpoint()
        path=self.out.parent/'evaluation_v22_futures_review.zip';tmp=path.with_suffix('.tmp.zip')
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
            z.write(self.path,self.path.name)
            for n in SOURCES+['release.json','release.sha256','SOURCE_SHA256.json','README.md','PROJECT_RECOVERY_BRIEF.md']:z.write(ROOT/n,n)
            for p,n in exports:z.write(p,n)
        tmp.replace(path);return path


def execute(client,db,out,prior,download=False,local_only=False,max_requests=0,sleeper=time.sleep):
    s=Session(client,out,prior,sleeper);s.r.update(complete=False,last_run_outcome='running');s.checkpoint();worker=threading.Thread(target=s.heartbeat,daemon=True);worker.start()
    try:
        for j in s.jobs:s.verify(j)
        for j in s.jobs:s.process(db,j,local=True)
        if local_only:s.r['last_run_outcome']='local_processing_finished';return s
        s.price_all()
        if not download:s.r['last_run_outcome']='batch_and_futures_metadata_finished';return s
        count=0
        for j in s.jobs:
            if s.verify(j):continue
            s.process(db,j);count+=1
            if max_requests and count>=max_requests:s.r['last_run_outcome']='requested_limit';return s
        if not s.prices_ready():s.price_all()
        s.budget();s.r['complete']=all(s.r['receipts'].get(j['label'],{}).get('status')=='processed' for j in s.jobs);s.r['last_run_outcome']='complete'
    except (Exception,KeyboardInterrupt) as exc:
        s.r['errors'].append(dict(endpoint='runner',time_utc=now(),**error_info(exc)));s.r['last_stop']=dict(time_utc=now(),phase=s.phase,reason=str(exc) if isinstance(exc,Halt) else type(exc).__name__);s.r['last_run_outcome']='paused';print('Stopped: '+s.r['last_stop']['reason'],flush=True)
    finally:
        s.stop_event.set();worker.join(timeout=2);s.r['current_operation']=None;s.coverage();s.r['batch_prices_complete_and_fresh']=s.prices_ready();s.checkpoint()
        print(f'Complete={s.r["complete"]}; new futures {s.r["processed_futures"]}/115; all futures {s.r["future_coverage"]["processed_dates"]}/138; option quotes purchased=0',flush=True)
        print('Return '+str(s.bundle()),flush=True)
    return s


def bind(parent,out):
    path=parent/'v22_futures_link.json';binding=dict(output=str(out.resolve()),release_sha256=sha(ROOT/'release.json'))
    if path.exists():
        if json.loads(path.read_text())!=binding:raise Halt('Expansion already linked to another futures output; no duplicate purchase')
        if not (out/'futures_and_batches_report.json').exists():raise Halt('Linked report missing; restore it before any requests')
    else:save(path,binding)


def main():
    p=argparse.ArgumentParser(description=__doc__);m=p.add_mutually_exclusive_group();m.add_argument('--download',action='store_true');m.add_argument('--check',action='store_true');m.add_argument('--process-local',action='store_true')
    p.add_argument('--entry',type=Path,default=Path('outputs/evaluation_v21_entry_discovery'));p.add_argument('--expansion',type=Path,default=Path('outputs/evaluation_v22_discovery'));p.add_argument('--output',type=Path,default=Path('outputs/evaluation_v22_futures'));p.add_argument('--max-requests',type=int,default=0);a=p.parse_args();doc,_,_=validate()
    if a.max_requests<0:raise Halt('max-requests must be nonnegative')
    if not(a.download or a.check or a.process_local):print('Offline release verified: 115 remaining futures requests; $11 estimated stage cap; option batches are metadata-only.');return
    if len({a.entry.resolve(),a.expansion.resolve(),a.output.resolve()})!=3:raise Halt('Use separate existing entry, expansion and new futures directories')
    if not a.process_local and not os.environ.get('DATABENTO_API_KEY'):raise Halt('Use the existing private DATABENTO_API_KEY setup')
    import databento as db
    a.output.mkdir(parents=True,exist_ok=True)
    with (a.entry/'run.lock').open('w') as e,(a.expansion/'run.lock').open('w') as x,(a.output/'run.lock').open('w') as o:
        for f in [e,x,o]:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        prior=collect_prior(doc,a.entry,a.expansion)
        marker=a.expansion/'v22_futures_link.json'
        if marker.exists():bind(a.expansion,a.output)
        else:Session(None,a.output,prior);bind(a.expansion,a.output)
        s=execute(None if a.process_local else db.Historical(),db,a.output,prior,a.download,a.process_local,a.max_requests)
    if s.r['last_run_outcome']=='paused' or a.download and not s.r['complete']:sys.exit(1)
if __name__=='__main__':
    try:main()
    except (Halt,OSError,ValueError,ImportError) as exc:
        print(str(exc) if isinstance(exc,Halt) else 'Setup/lock/audit error: '+type(exc).__name__,file=sys.stderr);sys.exit(1)
