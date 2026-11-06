from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os
import pandas as pd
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

def error_info(exc):
    # Keep useful typed/status diagnostics, never arbitrary provider strings/URLs.
    status=getattr(exc,'status_code',None)
    if status is None:status=getattr(getattr(exc,'response',None),'status_code',None)
    return dict(error_type=type(exc).__name__,http_status=status if isinstance(status,int) else None)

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
