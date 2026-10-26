"""Guarded local migration for the reviewed zero-request option checkpoint."""
from pathlib import Path
import hashlib,json,fcntl,os
ROOT=Path(__file__).resolve().parent
def digest(b):return hashlib.sha256(b).hexdigest()
def encode(d):return (json.dumps(d,indent=2)+'\n').encode()
def write(p,data):
    tmp=p.with_name(p.name+'.fix-tmp')
    with tmp.open('wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
    tmp.replace(p)
def install(home):
    home=Path(home).resolve();source=home/'evaluation_v22_options';out=home/'outputs/evaluation_v22_options';parent=home/'outputs/evaluation_v22_futures'
    identity=json.loads((ROOT/'FIX_IDENTITY.json').read_text());fixed=(ROOT/'run_fixed.py').read_bytes()
    assert digest(fixed)==identity['new_run_sha256'],'Fix payload changed'
    paths={'run.py':source/'run.py','manifest.json':source/'SOURCE_SHA256.json','report.json':out/'options_report.json','link.json':parent/'v22_options_link.json'}
    with (parent/'v22_options.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        backup=out/'freshness_fix_backup'
        if not (backup/'ready.json').exists():
            old={k:p.read_bytes() for k,p in paths.items()};m=json.loads(old['manifest.json']);r=json.loads(old['report.json']);link=json.loads(old['link.json'])
            assert digest(old['manifest.json'])==identity['old_source_sha256'],'Expected reviewed source version'
            assert all(digest((source/k).read_bytes())==v for k,v in m.items()),'Source/evidence changed'
            assert digest(old['run.py'])==identity['old_run_sha256'],'Runner changed'
            assert r['source_sha256']==identity['old_source_sha256'] and r['receipts']=={},'Fix requires reviewed zero-request checkpoint; return updated review ZIP'
            assert link==dict(output=str(out),source_sha256=identity['old_source_sha256']),'Stage link differs'
            backup.mkdir(exist_ok=True)
            for k,b in old.items():
                if (backup/k).exists():assert (backup/k).read_bytes()==b,'Incomplete backup differs'
                else:write(backup/k,b)
            write(backup/'ready.json',encode({k:digest(b) for k,b in old.items()}))
        old={k:(backup/k).read_bytes() for k in paths};checks=json.loads((backup/'ready.json').read_text())
        assert all(digest(b)==checks[k] for k,b in old.items()),'Backup changed'
        m=json.loads(old['manifest.json']);m['run.py']=digest(fixed);manifest=encode(m);new_id=digest(manifest)
        r=json.loads(old['report.json']);r['source_sha256']=new_id;r['freshness_fix']=dict(original_source=identity['old_source_sha256'],reason='Refresh estimates ten minutes early and recheck up to three sweeps; six-hour purchase limit unchanged')
        link=json.loads(old['link.json']);link['source_sha256']=new_id
        desired={'run.py':fixed,'manifest.json':manifest,'report.json':encode(r),'link.json':encode(link)}
        current={k:p.read_bytes() for k,p in paths.items()}
        if current['run.py']==fixed and current['manifest.json']==manifest and current['link.json']==desired['link.json'] and json.loads(current['report.json'])['source_sha256']==new_id:
            print('Fix already installed; current receipts left unchanged.');return
        assert all(current[k] in (old[k],desired[k]) for k in paths),'Files changed during migration; preserved for review'
        for k,p in paths.items():write(p,desired[k])
        assert all(p.read_bytes()==desired[k] for k,p in paths.items())
        print('Freshness fix installed. Existing estimates and zero-request ledger preserved. No API calls.')
        print('Original files backed up under outputs/evaluation_v22_options/freshness_fix_backup')
if __name__=='__main__':
    try:install(Path.cwd())
    except Exception as e:raise SystemExit('Installation stopped: '+str(e))
