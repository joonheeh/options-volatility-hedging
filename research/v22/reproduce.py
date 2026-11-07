"""Restore reviewed inputs and reproduce offline; never invokes acquisition."""
from pathlib import Path
import argparse,hashlib,json,zipfile,sys

def main():
 p=argparse.ArgumentParser();p.add_argument('review_zip',type=Path);p.add_argument('--workdir',type=Path,default=Path('work/v22'));p.add_argument('--prepare-only',action='store_true');a=p.parse_args()
 root=Path(__file__).resolve().parent;manifest=json.loads((root/'DATA_MANIFEST.json').read_text())
 if hashlib.sha256(a.review_zip.read_bytes()).hexdigest()!=manifest['sha256']:raise SystemExit('ZIP differs from completed audited input')
 if a.workdir.exists():raise SystemExit('Choose a new work directory; existing data will not be overwritten')
 a.workdir.mkdir(parents=True);out=a.workdir/'data';source=a.workdir/'source'
 with zipfile.ZipFile(a.review_zip) as z:
  for n in z.namelist():
   if n.startswith('source/'):dest=source/n[7:]
   elif n.startswith('options/'):dest=out/n[8:]
   elif n=='options_report.json':dest=out/n
   else:continue
   if not dest.resolve().is_relative_to(a.workdir.resolve()):raise SystemExit('Unsafe archive path')
   dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(z.read(n))
 for f in (root/'pipeline').rglob('*'):
  if f.is_file() and '__pycache__' not in f.parts:
   if f.read_bytes()!=(source/f.relative_to(root/'pipeline')).read_bytes():raise SystemExit('Repository pipeline differs: '+str(f))
 sys.path.insert(0,str(source.resolve()))
 from spec import load
 baseline,_,windows,jobs=load()
 r=json.loads((out/'options_report.json').read_text())
 for key,rec in r['receipts'].items():
  if rec['status']!='processed' or hashlib.sha256((out/(key+'.compact.zip')).read_bytes()).hexdigest()!=rec['export_sha256']:raise SystemExit('Incomplete or changed export')
 print('Validated frozen source, scope and all 775 compact exports. No API calls.')
 if not a.prepare_only:
  from replay import run
  run(out,baseline,windows,jobs,r['receipts'],r['source_sha256'])
  print('Reproduced outputs:',out/'analysis')
if __name__=='__main__':main()
