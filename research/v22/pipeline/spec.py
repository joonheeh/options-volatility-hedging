"""Frozen local scope. No network calls."""
from pathlib import Path
import json,math
from definitions_reader import sha,Halt
from batches import verify_partition
ROOT=Path(__file__).resolve().parent

def load():
    manifest=json.loads((ROOT/'SOURCE_SHA256.json').read_text())
    if any(sha(ROOT/k)!=v for k,v in manifest.items()):raise Halt('Source/evidence changed')
    report=json.loads((ROOT/'evidence/futures_report.json').read_text())
    release=json.loads((ROOT/'evidence/futures_release.json').read_text())
    windows=json.loads((ROOT/'evidence/windows.json').read_text())
    if not report['complete'] or len(report['daily_checkpoints'])!=138 or len(windows)!=23:raise Halt('Incomplete discovery evidence')
    if any(x['status']!='processed' for x in report['receipts'].values()):raise Halt('Unresolved futures receipt')
    jobs=[]
    for parent in release['option_parents']:
        leaves=report['option_partitions'][parent['label']]
        verify_partition(parent,leaves,32*1024**2)
        w=windows[parent['window_id']]
        if not w['definition_path_valid'] or w['daily_definition_issues']:raise Halt('Definition path failed')
        if parent['query']['symbols']!=[str(x) for x in sorted(i['instrument_id'] for i in w['inventory'])]:raise Halt('Inventory changed')
        for leaf in leaves:jobs.append(dict(leaf,day=parent['day'],window_id=parent['window_id']))
    if len(jobs)!=775 or len({x['node_key'] for x in jobs})!=775:raise Halt('Batch scope mismatch')
    for day,s in report['daily_checkpoints'].items():
        zero=s['execution_by_delay_seconds']['0']
        if not s['decision_valid'] or zero['wait_seconds']!=0:raise Halt('Decision state unavailable in frozen summary')
    return report,release,windows,jobs
