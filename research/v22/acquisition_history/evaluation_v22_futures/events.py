"""Streaming futures snapshots and bounded causal execution checkpoints.

Preserves the original completed-event and side-change freshness definitions.
All rows tied at one receive timestamp are consumed before evaluating that time.
"""
from pathlib import Path
import json,zipfile,io
import numpy as np
import pandas as pd
from mbp_audit import COLS,normalize,snapshots
from audit_definitions import utc
UPDATES=['bid_update','ask_update','bid_price_update','ask_price_update']

def usable(row):
    age=row.get('both_sides_age_seconds',np.nan)
    return bool(row.get('state_valid',False)) and pd.notna(age) and 0<=float(age)<=1

def clean(value):
    if isinstance(value,dict):return {str(k):clean(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [clean(v) for v in value]
    if isinstance(value,(pd.Timestamp,)):return value.isoformat()
    if value is pd.NaT or value is None:return None
    if isinstance(value,np.generic):value=value.item()
    if isinstance(value,float) and not np.isfinite(value):return None
    return value

def extract(chunks,day,future_id):
    starts=[utc(day,t) for t in ['15:45','15:46','15:50']]
    anchor_time=utc(day)-pd.Timedelta(1,'ns')
    times=[anchor_time]+starts;pending=times.copy();answers=[];strips=[]
    prev=None;prevraw=None;rows=0;last_recv=None;flags={}
    for chunk in chunks:
        if 'ts_recv' not in chunk.columns:chunk=chunk.reset_index()
        chunk=chunk[COLS].copy()
        if chunk.empty:continue
        chunk['ts_recv']=pd.to_datetime(chunk.ts_recv,utc=True,format='mixed')
        if not chunk.instrument_id.eq(future_id).all():raise ValueError('Unexpected futures instrument ID')
        if last_recv is not None and chunk.ts_recv.iloc[0]<last_recv:raise ValueError('Out-of-order chunk boundary')
        last_recv=chunk.ts_recv.iloc[-1]
        for k,v in chunk['flags'].value_counts().items():flags[str(k)]=flags.get(str(k),0)+int(v)
        prefix=prev[COLS].sort_values('ts_recv',kind='stable') if prev is not None else chunk.iloc[:0]
        raw,done=normalize(pd.concat([prefix,chunk],ignore_index=True))
        raw['source_order']=np.arange(len(raw))+rows-len(prefix)
        if prev is not None:
            raw.loc[raw.index[:len(prefix)],'source_order']=prefix.instrument_id.map(prev.set_index('instrument_id').source_order).to_numpy()
        done['source_order']=raw.loc[done.index,'source_order']
        if prev is not None:
            for col in UPDATES:done[col]=done[col].fillna(done.instrument_id.map(prev.set_index('instrument_id')[col]))
        actual=raw.iloc[len(prefix):]
        in_strip=np.zeros(len(actual),dtype=bool)
        for start in starts:in_strip|=(actual.ts_recv.ge(start)&actual.ts_recv.le(start+pd.Timedelta(seconds=5))).to_numpy()
        selected=actual.loc[in_strip]
        if not selected.empty:
            strips.append(selected.merge(done[['source_order']+UPDATES],on='source_order',how='left',validate='one_to_one'))
        view=pd.concat([prevraw,actual],ignore_index=True) if prevraw is not None else raw
        due=[t for t in pending if t<last_recv]
        if due:answers.append(snapshots(view,done,due,[future_id]));pending=[t for t in pending if t>=last_recv]
        prev=done.groupby('instrument_id',sort=False).tail(1).copy()
        prevraw=view.groupby('instrument_id',sort=False).tail(1).copy();rows+=len(chunk)
    if prev is None or prev.empty:raise ValueError('No completed futures states')
    if pending:answers.append(snapshots(prevraw,prev,pending,[future_id]))
    fixed=pd.concat(answers,ignore_index=True).sort_values('decision_time').reset_index(drop=True)
    events=pd.concat(strips,ignore_index=True) if strips else pd.DataFrame(columns=COLS+['source_order']+UPDATES)
    candidates=events.drop_duplicates('ts_recv',keep='last').copy()
    for side in ['bid','ask']:
        candidates[side+'_age_seconds']=(pd.to_datetime(candidates.ts_recv,utc=True)-pd.to_datetime(candidates[side+'_update'],utc=True)).dt.total_seconds()
    candidates['both_sides_age_seconds']=candidates[['bid_age_seconds','ask_age_seconds']].max(axis=1,skipna=False)
    candidates['mid']=(candidates.bid_px_00+candidates.ask_px_00)/2
    candidates['state_valid']=(np.isfinite(candidates[['bid_px_00','ask_px_00']].astype(float)).all(axis=1)&candidates.bid_px_00.gt(0)&candidates.ask_px_00.gt(candidates.bid_px_00)&candidates.bid_sz_00.gt(0)&candidates.ask_sz_00.gt(0)&((candidates['flags'].astype(int)&128)!=0)&((candidates['flags'].astype(int)&32)==0))
    selections={}
    for delay,start in zip([0,60,300],starts):
        at_start=fixed[fixed.decision_time.eq(start)].iloc[0]
        choice=None
        if usable(at_start):choice=dict(timestamp=start,wait_seconds=0.,source='fixed_clock',state=at_start.to_dict())
        else:
            for _,row in candidates[candidates.ts_recv.gt(start)&candidates.ts_recv.le(start+pd.Timedelta(seconds=5))].iterrows():
                if usable(row):
                    choice=dict(timestamp=row.ts_recv,wait_seconds=(row.ts_recv-start).total_seconds(),source='first_eligible_event',state=row.to_dict());break
        selections[str(delay)]=choice
    anchor=fixed[fixed.decision_time.eq(anchor_time)].iloc[0]
    summary=clean(dict(day=day,future_id=future_id,rows=rows,flags=flags,anchor_valid=usable(anchor),anchor_time=anchor_time,anchor_mid=float(anchor['mid']) if usable(anchor) else None,decision_valid=usable(fixed[fixed.decision_time.eq(starts[0])].iloc[0]),execution_by_delay_seconds=selections,
                       policy='All equal receive-time rows consumed; F_LAST required. Unknown side ages fail. Events at deadline included. Futures-only timing; option/depth checks occur later.'))
    return fixed,events,summary

def compact(db,raw,day,future_id,export):
    fixed,events,summary=extract(db.DBNStore.from_file(raw).to_df(count=100000),day,future_id)
    temp=Path(export).with_suffix('.tmp.zip')
    with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('snapshots.csv',fixed.to_csv(index=False))
        z.writestr('execution_events.csv',events.to_csv(index=False))
        z.writestr('checkpoints.json',json.dumps(summary,indent=2,allow_nan=False)+'\n')
    verify_export(temp);temp.replace(export);return summary

def verify_export(path):
    with zipfile.ZipFile(path) as z:
        if set(z.namelist())!={'snapshots.csv','execution_events.csv','checkpoints.json'} or z.testzip() is not None:raise ValueError('Invalid compact ZIP')
        summary=json.loads(z.read('checkpoints.json'))
        f=pd.read_csv(io.BytesIO(z.read('snapshots.csv')));pd.read_csv(io.BytesIO(z.read('execution_events.csv')))
        if len(f)!=4 or int(summary['rows'])<=0:raise ValueError('Incomplete snapshots')
        return summary
