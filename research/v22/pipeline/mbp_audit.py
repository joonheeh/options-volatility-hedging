"""Conservative completed-event MBP-1 snapshots; CSV prices already decoded.

Freshness = elapsed receive time since observed price/size change, separately
per side. First observed state has unknown update age. Order-count-only changes
and unchanged trade records do not refresh this clock. This is an operational
freshness definition, not proof a standing quote is unavailable.
"""
import numpy as np
import pandas as pd

COLS=['ts_recv','ts_event','publisher_id','instrument_id','action','flags','sequence',
      'bid_px_00','ask_px_00','bid_sz_00','ask_sz_00']


def normalize(frame):
    d=frame[COLS].copy()
    for c in ['ts_recv','ts_event']:
        d[c]=pd.to_datetime(d[c],utc=True,format='mixed')
    if d[['ts_recv','ts_event']].isna().any().any():
        raise ValueError('Missing timestamps')
    if not d.ts_recv.is_monotonic_increasing:
        raise ValueError('Receive order is not monotonic; inspect source before sorting')
    if not d.publisher_id.eq(1).all():
        raise ValueError('Unexpected publisher')
    if ((d['flags'].astype(int)&12)!=0).any():
        raise ValueError('Data quality flag requires recovery audit before use')
    if (d.ts_event>d.ts_recv).any():
        raise ValueError('Exchange timestamp later than receive timestamp')
    # Input file order preserves ties: sequence may repeat and is not per-symbol consecutive.
    d['source_order']=np.arange(len(d))
    complete=d.loc[(d['flags'].astype(int)&128)!=0].copy()
    for side in ['bid','ask']:
        cols=[side+'_px_00',side+'_sz_00']
        prev=complete.groupby('instrument_id',sort=False)[cols].shift()
        known=complete.groupby('instrument_id',sort=False).cumcount()>0
        changed=(complete[cols].ne(prev)&~(complete[cols].isna()&prev.isna())).any(axis=1)&known
        complete[side+'_update']=complete.ts_recv.where(changed & ((complete['flags'].astype(int)&32)==0))
        complete[side+'_update']=complete.groupby('instrument_id',sort=False)[side+'_update'].ffill()
        price_change=complete[cols[0]].ne(prev[cols[0]]) & known
        complete[side+'_price_update']=complete.ts_recv.where(price_change & ((complete['flags'].astype(int)&32)==0))
        complete[side+'_price_update']=complete.groupby('instrument_id',sort=False)[side+'_price_update'].ffill()
    return d,complete


def snapshots(raw, complete, times, ids):
    pieces=[]
    for time in times:
        t=pd.Timestamp(time)
        if t.tzinfo is None: raise ValueError('Timezone required')
        latest_raw=raw.loc[raw.ts_recv<=t].groupby('instrument_id',sort=False).tail(1)
        last=complete.loc[complete.ts_recv<=t].groupby('instrument_id',sort=False).tail(1)
        last=last.set_index('instrument_id').reindex(ids).reset_index()
        last['decision_time']=t
        last['incomplete_event']=~last.instrument_id.isin(latest_raw.loc[(latest_raw['flags'].astype(int)&128)!=0,'instrument_id'])
        for side in ['bid','ask']:
            last[side+'_age_seconds']=(t-last[side+'_update']).dt.total_seconds()
            last[side+'_price_age_seconds']=(t-last[side+'_price_update']).dt.total_seconds()
        last['both_sides_age_seconds']=last[['bid_age_seconds','ask_age_seconds']].max(axis=1,skipna=False)
        last['last_side_change_age_seconds']=last[['bid_age_seconds','ask_age_seconds']].min(axis=1,skipna=False)
        last['event_age_seconds']=(t-last.ts_recv).dt.total_seconds()
        last['mid']=(last.bid_px_00+last.ask_px_00)/2
        last['spread']=last.ask_px_00-last.bid_px_00
        last['relative_spread']=last.spread/last.mid
        last['state_valid']=(np.isfinite(last[['bid_px_00','ask_px_00']]).all(axis=1)
            &last.bid_px_00.gt(0)&last.spread.gt(0)&last.bid_sz_00.gt(0)&last.ask_sz_00.gt(0)
            &~last.incomplete_event&((last['flags'].fillna(32).astype(int)&32)==0))
        pieces.append(last)
    return pd.concat(pieces,ignore_index=True)


def read_snapshots(path,times,ids):
    frame=pd.read_csv(path,usecols=COLS)
    raw,complete=normalize(frame)
    stats=dict(rows=len(raw),complete_events=len(complete),instruments=int(raw.instrument_id.nunique()),
        flags={str(k):int(v) for k,v in raw['flags'].value_counts().items()},
        actions={str(k):int(v) for k,v in raw.action.value_counts().items()},
        crossed_completed=int((complete.bid_px_00>complete.ask_px_00).sum()),
        locked_completed=int((complete.bid_px_00==complete.ask_px_00).sum()),
        missing_price_completed=int(complete[['bid_px_00','ask_px_00']].isna().any(axis=1).sum()),
        nonpositive_size_completed=int(((complete.bid_sz_00<=0)|(complete.ask_sz_00<=0)).sum()),
        receive_latency_ms= ((raw.ts_recv-raw.ts_event).dt.total_seconds()*1000).quantile([.5,.95,.99,1]).to_dict())
    return snapshots(raw,complete,times,ids),stats
