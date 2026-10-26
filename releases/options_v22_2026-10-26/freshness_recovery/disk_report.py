"""Read-only size/hash inventory of project outputs and installation archives."""
from pathlib import Path
import os,json,shutil,hashlib
home=Path.cwd().resolve()
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def size(p):
    if p.is_symlink():return None
    if p.is_file():return p.stat().st_size
    total=0
    for root,dirs,files in os.walk(p,followlinks=False):
        for n in files:
            f=Path(root)/n
            if not f.is_symlink():
                try:total+=f.stat().st_size
                except OSError:pass
    return total
out=home/'outputs';archives=[]
for folder in [home,out]:
    if folder.exists():
        for p in sorted(folder.glob('*.zip')):
            if p.is_file() and not p.is_symlink():archives.append(dict(path=str(p.relative_to(home)),bytes=p.stat().st_size,sha256=sha(p)))
folders={str(p.relative_to(home)):size(p) for p in sorted(out.iterdir()) if p.is_dir() and not p.is_symlink()} if out.exists() else {}
cache=Path.home()/'.cache/pip'
d=shutil.disk_usage(home)
report=dict(project_home=str(home),free_bytes=d.free,total_bytes=d.total,output_directory_bytes=folders,zip_archives=archives,pip_cache_bytes=size(cache) if cache.exists() else 0,note='Read-only inventory. No files deleted and no API calls.')
out.mkdir(exist_ok=True);path=out/'evaluation_v22_disk_report.json';path.write_text(json.dumps(report,indent=2)+'\n')
print(f'Free space: {d.free/1024**2:.2f} MiB');print('Return '+str(path))
