"""Read-only audit of the completed, reviewed definitions inventory."""
from pathlib import Path
import json, hashlib
import pandas as pd
from definitions_reader import check_day
ROOT=Path(__file__).resolve().parent

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def utc(day,time='15:30'):return pd.Timestamp(day+'T'+time,tz='America/New_York').tz_convert('UTC')
def eligible(out,day,future_id,future):
    d=pd.read_csv(Path(out)/(day+'_option_definitions.csv.gz'))
    d['expiration']=pd.to_datetime(d.expiration,utc=True,format='mixed')
    return d[d.security_update_action.isin(['A','M'])&d.asset.isin(['EW','EW1','EW2','EW3','EW4'])&d.underlying_id.eq(future_id)&d.underlying.eq(future)&d.unit_of_measure_qty.eq(50)&d.currency.eq('USD')&d.exchange.eq('XCME')&d.leg_count.eq(0)&d.security_type.eq('OOF')&d.publisher_id.eq(1)&d.expiration.gt(utc(day))&((d.instrument_class.eq('C')&d.cfi.eq('OCEFPS'))|(d.instrument_class.eq('P')&d.cfi.eq('OPEFPS')))].copy()

def audit(out):
    out=Path(out);r=json.loads((out/'definitions_report.json').read_text())
    baseline=json.loads((ROOT/'evidence/definitions_report.json').read_text())
    for k in ['release_sha256','code_sha256','receipts','interrupted_attempt_reserves','daily_checks']:
        if r[k]!=baseline[k]:raise ValueError('Definitions checkpoint differs from reviewed inventory: '+k)
    if not r['complete'] or len(r['daily_checks'])!=102 or len(r['receipts'])!=204:raise ValueError('Definitions stage incomplete')
    release=json.loads((ROOT/'definitions_release.json').read_text());m=json.loads((ROOT/'original_manifest.json').read_text())
    jobs={x['label']:x for x in release['requests']}
    if set(jobs)!=set(r['receipts']):raise ValueError('Request coverage mismatch')
    for label,rec in r['receipts'].items():
        if rec['status']!='processed' or rec['query']!=jobs[label]['query']:raise ValueError('Bad receipt '+label)
        if Path(rec['export']).name!=rec['export'] or sha(out/rec['export'])!=rec['export_sha256']:raise ValueError('Export checksum mismatch '+label)
    data={};days=[]
    for day,saved in sorted(r['daily_checks'].items()):
        computed=check_day(out,day,saved['future'])
        if computed!=saved:raise ValueError('Daily eligibility mismatch '+day)
        d=eligible(out,day,saved['future_id'],saved['future'])
        if not d.strike_price.gt(0).all() or d.instrument_id.duplicated().any():raise ValueError('Bad outright terms '+day)
        data[day]=d;days.append(dict(day=day,**computed))
    windows=[]
    for block in m['blocks']:
        for w in block['primary_windows']:
            if w['window_id']==release['excluded_window']['window_id']:continue
            d=data[w['entry_date']];t=utc(w['entry_date']);exit_time=utc(w['exit_date'],'15:45');chosen=[]
            for target in [30,14,45]:
                low,high=(21,45) if target==30 else (7,60)
                pool=[e for e in sorted(d.expiration.unique()) if e not in chosen and low<=(e-t).total_seconds()/86400<=high and (e-exit_time).total_seconds()/86400>=7]
                if not pool:raise ValueError('Missing expiry triplet '+w['window_id'])
                chosen.append(min(pool,key=lambda e:(abs((e-t).total_seconds()/86400-target),e)))
            rows=[]
            for e in chosen:
                sets=[]
                for day in w['path_days']:
                    sub=data[day];sub=sub[sub.expiration.eq(e)]
                    pairs=sub.groupby('strike_price').instrument_class.agg(lambda v:set(v)=={'C','P'})
                    sets.append(set(pairs[pairs].index))
                rows.append(dict(expiry=str(e),entry_paired_strikes=len(sets[0]),minimum_daily_paired_strikes=min(map(len,sets)),paired_strikes_present_every_day=len(set.intersection(*sets))))
            ids={r['daily_checks'][day]['future_id'] for day in w['path_days']}
            if len(ids)!=1:raise ValueError('Underlying ID changes inside window '+w['window_id'])
            windows.append(dict(**w,block=block['name'],future=block['future'],future_id=ids.pop(),primary_expiry=str(chosen[0]),expiry_inventory=rows))
    cost=sum(x['estimated_usd'] for x in r['receipts'].values())+sum(x['estimated_usd'] for x in r['interrupted_attempt_reserves'])
    if abs(cost-r['reserved_or_completed_estimate_usd'])>1e-10:raise ValueError('Cost reconciliation failed')
    return dict(complete=True,verified_exports=204,verified_days=102,available_windows=len(windows),definitions_reserved_usd=cost,windows=windows,days=days,
                note='Expiry selection uses entry-day definitions only. Later-day counts are diagnostics, never selection inputs. Strike-grid/target feasibility awaits observed entry futures anchors. Historical last_stop is retained error history.')
if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser();a.add_argument('definitions',type=Path);a.add_argument('--output',type=Path);args=a.parse_args()
    result=audit(args.definitions)
    if args.output:args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ['days','windows']},indent=2))
