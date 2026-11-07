"""Streaming multi-instrument as-of states; no market-data requests."""
from pathlib import Path
import io,json,os,zipfile
import numpy as np
import pandas as pd
from mbp_audit import COLS,normalize,snapshots
UPDATES=['bid_update','ask_update','bid_price_update','ask_price_update']

def clocks(day,checkpoint):
    decision=pd.Timestamp(day+' 15:45',tz='America/New_York').tz_convert('UTC')
    return sorted({decision,*[pd.Timestamp(x['timestamp']) for x in checkpoint['execution_by_delay_seconds'].values() if x is not None]})

def extract(chunks,ids,times):
    ids=list(map(int,ids));times=sorted(set(pd.Timestamp(t) for t in times))
    if len(ids)!=len(set(ids)) or not ids or not times or any(t.tzinfo is None for t in times):raise ValueError('Invalid IDs or clocks')
    pending=times.copy();previous=None;previous_raw=None;last_time=None;answers=[];rows=0;flags={}
    empty=pd.DataFrame({c:pd.Series(dtype='object' if c in ['ts_recv','ts_event','action'] else 'float64') for c in COLS})
    for chunk in chunks:
        if 'ts_recv' not in chunk:chunk=chunk.reset_index()
        chunk=chunk[COLS].copy()
        if chunk.empty:continue
        chunk['ts_recv']=pd.to_datetime(chunk.ts_recv,utc=True,format='mixed')
        if not chunk.instrument_id.isin(ids).all():raise ValueError('Unrequested option ID')
        if last_time is not None and chunk.ts_recv.iloc[0]<last_time:raise ValueError('Out-of-order boundary')
        last_time=chunk.ts_recv.iloc[-1]
        prefix=previous[COLS].sort_values('ts_recv',kind='stable') if previous is not None else empty
        raw,done=normalize(pd.concat([prefix,chunk],ignore_index=True) if not prefix.empty else chunk.reset_index(drop=True))
        raw['source_order']=np.arange(len(raw))+rows-len(prefix)
        if previous is not None:
            raw.loc[raw.index[:len(prefix)],'source_order']=prefix.instrument_id.map(previous.set_index('instrument_id').source_order).to_numpy()
        done['source_order']=raw.loc[done.index,'source_order']
        if previous is not None:
            for c in UPDATES:done[c]=done[c].fillna(done.instrument_id.map(previous.set_index('instrument_id')[c]))
        actual=raw.iloc[len(prefix):]
        view=pd.concat([previous_raw,actual],ignore_index=True) if previous_raw is not None else raw
        # Strict inequality postpones all ties across chunk boundaries.
        due=[t for t in pending if t<last_time]
        if due:answers.append(snapshots(view,done,due,ids));pending=[t for t in pending if t>=last_time]
        previous=done.groupby('instrument_id',sort=False).tail(1).copy()
        previous_raw=view.groupby('instrument_id',sort=False).tail(1).copy()
        rows+=len(chunk)
        for k,v in chunk['flags'].value_counts().items():flags[str(k)]=flags.get(str(k),0)+int(v)
    if previous is None:
        # Empty responses are valid missing-data evidence, never a reason to repurchase.
        raw,done=normalize(empty)
        answers=[snapshots(raw,done,times,ids)]
    elif pending:answers.append(snapshots(previous_raw,previous,pending,ids))
    frame=pd.concat(answers,ignore_index=True).sort_values(['decision_time','instrument_id']).reset_index(drop=True)
    validate(frame,ids,times)
    return frame,dict(rows=rows,flags=flags,ids=ids,times=[t.isoformat() for t in times])

def validate(frame,ids,times):
    expected={(pd.Timestamp(t),int(i)) for t in times for i in ids}
    actual=list(zip(pd.to_datetime(frame.decision_time,utc=True,format='mixed'),frame.instrument_id.astype(int)))
    if len(actual)!=len(set(actual)) or set(actual)!=expected:raise ValueError('Snapshot scope mismatch')
    for c in ['state_valid','incomplete_event']:
        if not pd.api.types.is_bool_dtype(frame[c]) or frame[c].isna().any():raise ValueError('Invalid Boolean state')
    t=pd.to_datetime(frame.decision_time,utc=True,format='mixed')
    recv=pd.to_datetime(frame.ts_recv,utc=True,format='mixed')
    if (recv>t).any():raise ValueError('Future quote in snapshot')
    ages=[]
    for side in ['bid','ask']:
        age=(t-pd.to_datetime(frame[side+'_update'],utc=True,format='mixed')).dt.total_seconds()
        if (age<0).any() or not np.allclose(age,frame[side+'_age_seconds'],equal_nan=True):raise ValueError('Side age mismatch')
        ages.append(age)
    older=pd.concat(ages,axis=1).max(axis=1,skipna=False)
    if not np.allclose(older,frame.both_sides_age_seconds,equal_nan=True):raise ValueError('Older-side age mismatch')
    valid=(np.isfinite(frame[['bid_px_00','ask_px_00']].to_numpy(float)).all(axis=1)&frame.bid_px_00.gt(0)&frame.ask_px_00.gt(frame.bid_px_00)&frame.bid_sz_00.gt(0)&frame.ask_sz_00.gt(0)&~frame.incomplete_event&((frame['flags'].fillna(32).astype(int)&32)==0))
    if not np.array_equal(valid,frame.state_valid):raise ValueError('Validity mismatch')

def read_export(path,ids,times):
    with zipfile.ZipFile(path) as z:
        if set(z.namelist())!={'snapshots.csv','summary.json'} or z.testzip():raise ValueError('Bad compact export')
        frame=pd.read_csv(io.BytesIO(z.read('snapshots.csv')))
        summary=json.loads(z.read('summary.json'))
    validate(frame,ids,times)
    if summary['ids']!=list(map(int,ids)) or [pd.Timestamp(t) for t in summary['times']]!=list(times):raise ValueError('Export summary identity mismatch')
    return frame,summary

def compact(db,raw,ids,times,path):
    frame,summary=extract(db.DBNStore.from_file(raw).to_df(count=50000),ids,times)
    path=Path(path);tmp=path.with_suffix('.tmp.zip')
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('snapshots.csv',frame.to_csv(index=False))
        z.writestr('summary.json',json.dumps(summary,indent=2))
    read_export(tmp,ids,times)
    with tmp.open('rb') as f:os.fsync(f.fileno())
    tmp.replace(path)
    return summary
