"""Run offline compatibility tests, then resume authorized acquisition/replay."""
from pathlib import Path
import subprocess,sys
root=Path(__file__).resolve().parent
if __name__=='__main__':
    print('Offline tests first. No API calls until both test commands pass.',flush=True)
    for command in [[sys.executable,'-m','unittest','discover','-s',str(root/'tests'),'-v'],[sys.executable,str(root/'tests/verify_sdk.py')]]:
        result=subprocess.run(command)
        if result.returncode:
            print('Environment test failed; no download started. Return the error output.',flush=True);sys.exit(result.returncode)
    print('Tests passed. Starting/resuming the frozen 775-batch option stage.',flush=True)
    sys.exit(subprocess.call([sys.executable,'-u',str(root/'run.py'),'--download','--replay']))
