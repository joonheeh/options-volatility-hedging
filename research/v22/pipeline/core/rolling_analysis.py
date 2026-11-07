"""Offline, paired rolling-universe development study. No acquisition calls.

P&L is the residual on a short option plus signed futures delta, in USD.
It is not a pure replication error or an investable strategy return.
"""
from pathlib import Path
import hashlib
import json
import math
import numpy as np
import pandas as pd
from .black import price, implied_vol, greeks
from .smile import fit_surface
from .historical_pilot import hedge_path

MODELS=['flat','ssvi_strike','ssvi_moneyness','own_iv']
SCENARIO=['horizon','delay','integer','fee_per_side']
BLOCKED_DATES=['2024-01-15']
TARGETS=[-.05,-.025,0,.025,.05]


def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write_json(p,obj):Path(p).write_text(json.dumps(obj,indent=2,default=str,allow_nan=False)+'\n')


def planned_paths(days,horizon):
    """Calendar exclusions fixed before inspecting quote availability."""
    if days!=sorted(set(days)):raise ValueError('Dates must be sorted and unique')
    rows=[]
    for i,day in enumerate(days):
        end=i+horizon
        reason='end_of_sample' if end>=len(days) else ('holiday_gap' if any(day<b<=days[end] for b in BLOCKED_DATES) else '')
        rows.append(dict(entry_date=day,exit_date=days[end] if end<len(days) else '',horizon=horizon,calendar_eligible=not reason,reason=reason,path_days=days[i:end+1]))
    return rows


def snapshot_gate(frame,day,ids,max_age,relative_spread=None):
    # Import here so the established validator remains the single parsing implementation.
    import sys
    scripts=str(Path(__file__).resolve().parents[1]/'scripts')
    if scripts not in sys.path:sys.path.insert(0,scripts)
    from analyze_followup import validate_snapshot
    if not pd.api.types.is_bool_dtype(frame.incomplete_event.dtype) or frame.incomplete_event.isna().any():raise ValueError('Invalid incomplete-event flags')
    d=validate_snapshot(frame,day,list(ids))
    event_age=(d.decision_time-d.ts_recv).dt.total_seconds()
    if not np.allclose(event_age,d.event_age_seconds,equal_nan=True):raise ValueError('Event age mismatch')
    d['valid']=d.state_valid & d.both_sides_age_seconds.between(0,max_age)
    if relative_spread is not None:d['valid'] &= d.relative_spread.le(relative_spread)
    return d


def load_inputs(root,expected_days,rate=.05,option_max_age=60):
    report=json.loads((root/'rolling_quotes_report.json').read_text())
    days=[x['date'] for x in report['days']]
    if days!=expected_days:raise ValueError('Input dates do not match the declared sample')
    receipts=report.get('acquisition_receipts',[])
    if any(x.get('status')!='complete' for x in receipts):raise ValueError('Incomplete acquisition receipt')
    if not np.isclose(sum(x['estimated_usd'] for x in receipts)+report.get('interrupted_attempt_estimated_usd',0),report.get('new_batch_estimated_usd',0)):raise ValueError('Acquisition estimate total mismatch')
    qs=[];fs=[];cals={};hashes={};identity={}
    fields=['instrument_id','raw_symbol','expiration','strike_price','instrument_class','underlying_id','unit_of_measure_qty']
    for rec in report['days']:
        day=rec['date'];paths={k:root/(day+s) for k,s in dict(defs='_requested_definitions.csv',cal='_calibration_contracts.csv',q='_options_snapshots.csv.gz',f='_esh4_snapshots.csv').items()}
        for p in paths.values():hashes[p.name]=digest(p)
        d=pd.read_csv(paths['defs']);cal=pd.read_csv(paths['cal'])
        for x in [d,cal]:
            x['expiration']=pd.to_datetime(x.expiration,utc=True,format='mixed')
            if x.instrument_id.duplicated().any():raise ValueError('Duplicate daily contract definition')
            if not (x.underlying_id.eq(17077)&x.unit_of_measure_qty.eq(50)&x.cfi.isin(['OCEFPS','OPEFPS'])&x.instrument_class.isin(['C','P'])&x.asset.isin(['EW','EW1','EW2','EW3','EW4'])&x.underlying.eq('ESH4')&x.currency.eq('USD')&x.exchange.eq('XCME')&x.security_type.eq('OOF')&x.leg_count.eq(0)).all():raise ValueError('Contract terms mismatch')
            if (pd.to_datetime(x.ts_recv,utc=True,format='mixed')>pd.Timestamp(day+'T20:30Z')).any():raise ValueError('Look-ahead definition')
        if len(d)!=rec['total_option_ids'] or len(cal)!=rec['calibration_ids'] or not set(cal.instrument_id)<=set(d.instrument_id):raise ValueError('Contract inventory differs from report')
        if not pd.api.types.is_bool_dtype(cal.primary_expiry.dtype) or cal.primary_expiry.isna().any() or cal.loc[cal.primary_expiry,'expiration'].nunique()!=1:raise ValueError('Invalid primary expiration')
        if str(cal.loc[cal.primary_expiry,'expiration'].iloc[0])!=rec['primary_expiry']:raise ValueError('Primary expiration differs from report')
        if cal.expiration.nunique()!=3:raise ValueError('Expected three calibration expirations')
        if not cal.set_index('instrument_id')[fields[1:]].equals(d.set_index('instrument_id').loc[cal.instrument_id,fields[1:]]):raise ValueError('Calibration/request definitions differ')
        for row in d[fields].itertuples(index=False,name=None):
            if row[0] in identity and identity[row[0]]!=row[1:]:raise ValueError('Contract identity changed across dates')
            identity[row[0]]=row[1:]
        f=snapshot_gate(pd.read_csv(paths['f']),day,[17077],1)
        q=snapshot_gate(pd.read_csv(paths['q']),day,d.instrument_id,option_max_age,.2)
        q=q.merge(d[fields],on='instrument_id',validate='many_to_one')
        q=q.merge(f[['decision_time','mid','valid','ts_recv']].rename(columns={'mid':'future_mid','valid':'future_valid','ts_recv':'future_ts_recv'}),on='decision_time',validate='many_to_one')
        q['valid'] &= q.future_valid
        q['right']=np.where(q.instrument_class.eq('C'),'call','put')
        q['tau']=(q.expiration-q.decision_time).dt.total_seconds()/(365*86400)
        q['discount']=np.exp(-rate*q.tau)
        intrinsic=q.discount*np.maximum(np.where(q.right.eq('call'),q.future_mid-q.strike_price,q.strike_price-q.future_mid),0)
        upper=q.discount*np.where(q.right.eq('call'),q.future_mid,q.strike_price)
        q['bounds_valid']=q.tau.gt(0)&q.mid.gt(intrinsic)&q.mid.lt(upper)
        q['otm']=np.where(q.strike_price<q.future_mid,q.right.eq('put'),q.right.eq('call'))
        q['calibration']=q.instrument_id.isin(cal.instrument_id)
        q['receive_skew_seconds']=(q.ts_recv-q.future_ts_recv).dt.total_seconds().abs()
        # Fixed strike-rank split is assigned before current quote filtering.
        strike_ranks=cal[['expiration','strike_price']].drop_duplicates().sort_values(['expiration','strike_price'])
        strike_ranks['heldout']=(strike_ranks.groupby('expiration').cumcount()+1)%5==0
        q=q.merge(strike_ranks,on=['expiration','strike_price'],how='left',validate='many_to_one')
        qs.append(q);fs.append(f);cals[day]=cal
    hashes['rolling_quotes_report.json']=digest(root/'rolling_quotes_report.json')
    return pd.concat(qs,ignore_index=True),pd.concat(fs,ignore_index=True),cals,report,hashes


def calibrate(q,days,weight_mode='historical_tick'):
    fits={};domains={};metrics=[];params=[];predictions=[];failures=[]
    for day in days:
        s=q[q.date.eq(day)&q.decision_time.dt.minute.eq(45)&q.calibration&q.valid&q.bounds_valid&q.otm].sort_values(['expiration','strike_price']).copy()
        counts=s.groupby('expiration').size()
        if len(counts)!=3 or (counts<15).any():
            failures.append(dict(date=day,reason='calibration_coverage',detail=str(counts.to_dict())));continue
        s['heldout']=s.heldout.astype(bool)
        if s.groupby('expiration').heldout.sum().min()<2:
            failures.append(dict(date=day,reason='heldout_coverage',detail='Fewer than two held-out strikes on one expiration'));continue
        s['scale']=np.maximum(s.spread/2,np.where(s.mid<=10,.05,.25) if weight_mode=='historical_tick' else .25)
        forward=float(s.future_mid.iloc[0]);dayfits={};dayparams=[];daymetrics=[];daypred=[]
        try:
            for flat in [True,False]:
                key='flat' if flat else 'ssvi'
                for stage in ['train','all']:
                    train=s[~s.heldout] if stage=='train' else s
                    model,diag=fit_surface(forward,train.strike_price,train.tau,train.mid,train.scale,train.discount,right=train.right.to_numpy(),flat=flat)
                    sig=np.asarray(model.volatility(np.log(s.strike_price/forward),s.tau))
                    pred=np.where(s.right.eq('call'),price(forward,s.strike_price,s.tau,sig,s.discount,'call'),price(forward,s.strike_price,s.tau,sig,s.discount,'put'))
                    mask=s.heldout.to_numpy() if stage=='train' else np.ones(len(s),bool)
                    e=(pred-s.mid.to_numpy())[mask];a=s[mask]
                    daymetrics.append(dict(date=day,model=key,sample='heldout' if stage=='train' else 'all',n=len(a),mse_points=float(np.mean(e**2)),rmse_points=float(np.sqrt(np.mean(e**2))),weighted_rmse=float(np.sqrt(np.mean((e/a.scale)**2))),inside_spread_fraction=float(np.mean((pred[mask]>=a.bid_px_00)&(pred[mask]<=a.ask_px_00)))))
                    if stage=='all':
                        dayfits[key]=model
                        dayparams.append(dict(date=day,model=key,rho=model.rho,eta=model.eta,theta=model.theta.tolist(),maturities=model.maturities.tolist(),wing_slack=4-model.eta*np.sqrt(model.theta[-1])*(1+abs(model.rho)),butterfly_slack=4-model.eta**2*(1+abs(model.rho)),**diag))
                    for j,(_,row) in enumerate(s.iterrows()):
                        if mask[j]:daypred.append(dict(date=day,model=key,sample='heldout' if stage=='train' else 'all',instrument_id=int(row.instrument_id),expiration=str(row.expiration),strike=row.strike_price,k=np.log(row.strike_price/forward),mid=row.mid,fitted_price=float(pred[j]),residual=float(pred[j]-row.mid),fitted_iv=float(sig[j])))
        except (ValueError,RuntimeError,FloatingPointError) as exc:
            failures.append(dict(date=day,reason='calibration_failed',detail=str(exc)));continue
        fits[day]=dayfits;domains[day]=s.groupby('tau').agg(low=('strike_price','min'),high=('strike_price','max'))
        metrics.extend(daymetrics);params.extend(dayparams);predictions.extend(daypred)
        print(day+': calibrated flat and SSVI surfaces',flush=True)
    return fits,domains,pd.DataFrame(metrics),params,pd.DataFrame(predictions),pd.DataFrame(failures,columns=['date','reason','detail'])


def supported(domain,strike,tau):
    ts=domain.index.to_numpy(float)
    if tau<ts[0]-1e-12 or tau>ts[-1]+1e-12:return False
    close=np.flatnonzero(np.isclose(ts,tau,atol=1e-12,rtol=0))
    indices=close if len(close) else np.array([np.searchsorted(ts,tau)-1,np.searchsorted(ts,tau)])
    return all(domain.iloc[i].low<=strike<=domain.iloc[i].high for i in indices)


def choose_entries(q,cals,days):
    entries=[];excluded=[]
    for day in days:
        cal=cals[day];primary=cal.loc[cal.primary_expiry,'expiration'].iloc[0]
        # Selection observes only entry-day quotes, never later path survival.
        s=q[q.date.eq(day)&q.decision_time.dt.minute.eq(45)&q.calibration&q.expiration.eq(primary)&q.valid&q.bounds_valid].copy()
        s['k']=np.log(s.strike_price/s.future_mid)
        seen=set()
        for target in TARGETS:
            right='put' if target<0 else 'call';a=s[s.right.eq(right)].copy()
            if a.empty or target<a.k.min() or target>a.k.max():
                excluded.append(dict(entry_date=day,target_k=target,reason='entry_target_not_bracketed'));continue
            a['distance']=abs(a.k-target);o=a.sort_values(['distance','strike_price']).iloc[0]
            if int(o.instrument_id) in seen:
                excluded.append(dict(entry_date=day,target_k=target,reason='duplicate_entry_contract'));continue
            seen.add(int(o.instrument_id))
            entries.append(dict(entry_date=day,target_k=target,instrument_id=int(o.instrument_id),raw_symbol=o.raw_symbol,expiration=str(o.expiration),strike=float(o.strike_price),right=right,entry_observed_k=float(o.k),entry_mid=float(o.mid)))
    return pd.DataFrame(entries,columns=['entry_date','target_k','instrument_id','raw_symbol','expiration','strike','right','entry_observed_k','entry_mid']),pd.DataFrame(excluded,columns=['entry_date','target_k','reason'])


def replay(q,f,entries,days,fits,domains,rate=.05):
    qi=q.set_index(['decision_time','instrument_id']);fi=f.set_index('decision_time')
    outcomes=[];exclusions=[];delta_rows=[];trace=[]
    calendar={(p['entry_date'],p['horizon']):p for h in [1,5] for p in planned_paths(days,h)}
    for entry in entries.to_dict('records'):
        for horizon in [1,5]:
            plan=calendar[entry['entry_date'],horizon]
            if not plan['calendar_eligible']:continue
            pathdays=plan['path_days'];meta={**entry,'exit_date':pathdays[-1],'horizon':horizon}
            try:obs=[qi.loc[(pd.Timestamp(d+'T20:45Z'),entry['instrument_id'])] for d in pathdays[:-1]]
            except KeyError:
                for delay in [0,1,5]:exclusions.append(dict(**meta,delay=delay,reason='missing_held_contract'))
                continue
            reason=''
            if not all(o.valid and o.bounds_valid for o in obs):reason='invalid_held_observation'
            elif any(d not in fits for d in pathdays[:-1]):reason='surface_unavailable'
            elif any(not supported(domains[d],o.strike_price,o.tau) for d,o in zip(pathdays[:-1],obs)):reason='held_contract_outside_surface_domain'
            if reason:
                for delay in [0,1,5]:exclusions.append(dict(**meta,delay=delay,reason=reason))
                continue
            deltas={}
            try:
                for name in MODELS:
                    vals=[]
                    for day,o in zip(pathdays[:-1],obs):
                        disc=np.exp(-rate*o.tau)
                        if name=='own_iv':
                            vol=implied_vol(o.mid,o.future_mid,o.strike_price,o.tau,disc,o.right)
                            delta=float(greeks(o.future_mid,o.strike_price,o.tau,vol,disc,o.right)['delta'])
                        else:delta=float(fits[day]['flat' if name=='flat' else 'ssvi'].delta(o.future_mid,o.strike_price,o.tau,disc,o.right,'sticky_moneyness' if name=='ssvi_moneyness' else 'sticky_strike'))
                        if not math.isfinite(delta):raise ValueError('Nonfinite delta')
                        vals.append(delta)
                    deltas[name]=vals
            except (ValueError,RuntimeError,FloatingPointError):
                for delay in [0,1,5]:exclusions.append(dict(**meta,delay=delay,reason='delta_failed'))
                continue
            for delay in [0,1,5]:
                ts=[pd.Timestamp(f'{d}T20:{45+delay:02d}Z') for d in pathdays]
                try:
                    opts=[qi.loc[(t,entry['instrument_id'])] for t in ts]
                    fut=[fi.loc[t] for t in ts]
                except KeyError:
                    exclusions.append(dict(**meta,delay=delay,reason='missing_execution_quote'));continue
                if not opts[0].valid or not opts[-1].valid or not all(x.valid for x in fut):
                    exclusions.append(dict(**meta,delay=delay,reason='invalid_execution_quote'));continue
                if min(opts[0].bid_sz_00,opts[-1].ask_sz_00)<1:
                    exclusions.append(dict(**meta,delay=delay,reason='insufficient_option_size'));continue
                enough=True
                for vals in deltas.values():
                    for integer in [False,True]:
                        changes=np.diff(np.r_[0,np.round(vals) if integer else vals,0])
                        enough &= all(abs(c)<=(o.ask_sz_00 if c>0 else o.bid_sz_00) for c,o in zip(changes,fut))
                if not enough:
                    exclusions.append(dict(**meta,delay=delay,reason='insufficient_future_size'));continue
                for name,vals in deltas.items():
                    for integer in [False,True]:
                        for fee in [0,2.5,5]:
                            result,rows,_=hedge_path(ts,[o.bid_px_00 for o in opts],[o.ask_px_00 for o in opts],[o.bid_px_00 for o in fut],[o.ask_px_00 for o in fut],vals,future_fee=fee,option_fee=fee,integer=integer)
                            outcomes.append(dict(**meta,delay=delay,model=name,fee_per_side=fee,**result))
                            if delay==1 and not integer and fee==2.5:
                                trace.extend(dict(**meta,model=name,**r) for r in rows)
                    if delay==1:
                        for day,o,delta in zip(pathdays[:-1],obs,vals):delta_rows.append(dict(**meta,date=day,model=name,delta=delta,future_mid=o.future_mid,option_mid=o.mid,receive_skew_seconds=o.receive_skew_seconds))
    return pd.DataFrame(outcomes),pd.DataFrame(exclusions,columns=list(entries.columns)+['exit_date','horizon','delay','reason']),pd.DataFrame(delta_rows),pd.DataFrame(trace),pd.DataFrame(calendar.values())


def summarize(results,fit_metrics):
    if results.empty:return pd.DataFrame(),pd.DataFrame(),pd.DataFrame(),pd.DataFrame()
    key=SCENARIO+['entry_date','instrument_id']
    if results.duplicated(key+['model']).any() or not results.groupby(key).model.agg(lambda x:set(x)==set(MODELS)).all():raise ValueError('Models are not paired on identical paths')
    x=results.copy();x['net_mse']=x.net_error**2;x['gross_mse']=x.gross_error**2;x['abs_net']=abs(x.net_error)
    daily=x.groupby(SCENARIO+['entry_date','model'],as_index=False).agg(paths=('net_error','size'),net_mse=('net_mse','mean'),gross_mse=('gross_mse','mean'),mean_net=('net_error','mean'),mean_gross=('gross_error','mean'),mean_abs_net=('abs_net','mean'),mean_turnover=('turnover','mean'),mean_option_spread=('option_spread_cost','mean'),mean_future_spread=('futures_spread_cost','mean'),mean_fees=('fee_cost','mean'))
    summary=daily.groupby(SCENARIO+['model'],as_index=False).agg(entry_dates=('entry_date','size'),paths=('paths','sum'),net_mse=('net_mse','mean'),gross_mse=('gross_mse','mean'),mean_net=('mean_net','mean'),mean_gross=('mean_gross','mean'),mean_abs_net=('mean_abs_net','mean'),mean_turnover=('mean_turnover','mean'),mean_option_spread=('mean_option_spread','mean'),mean_future_spread=('mean_future_spread','mean'),mean_fees=('mean_fees','mean'))
    summary['net_rmse']=np.sqrt(summary.net_mse);summary['gross_rmse']=np.sqrt(summary.gross_mse)
    summary['centered_net_rms']=np.sqrt(np.maximum(summary.net_mse-summary.mean_net**2,0))
    comparisons=[];connections=[]
    fit=fit_metrics[fit_metrics['sample'].eq('heldout')].pivot(index='date',columns='model',values='mse_points') if not fit_metrics.empty else pd.DataFrame()
    for scenario,g in daily.groupby(SCENARIO):
        p=g.pivot(index='entry_date',columns='model',values='net_mse');meta=dict(zip(SCENARIO,scenario))
        for baseline,candidate in [('flat','ssvi_strike'),('flat','ssvi_moneyness'),('flat','own_iv'),('ssvi_strike','ssvi_moneyness')]:
            diff=p[candidate]-p[baseline]
            comparisons.append(dict(**meta,baseline=baseline,candidate=candidate,entry_dates=len(p),baseline_mse=float(p[baseline].mean()),candidate_mse=float(p[candidate].mean()),mse_gain=float(1-p[candidate].mean()/p[baseline].mean()) if p[baseline].mean()>0 else None,mean_mse_difference=float(diff.mean()),fraction_dates_lower_loss=float((diff<0).mean())))
            if baseline=='flat' and candidate.startswith('ssvi') and not fit.empty:
                for day in p.index.intersection(fit.index):connections.append(dict(**meta,entry_date=day,model=candidate,heldout_fit_gain=float(fit.loc[day,'flat']-fit.loc[day,'ssvi']),hedge_mse_gain=float(p.loc[day,'flat']-p.loc[day,candidate])))
    return daily,summary,pd.DataFrame(comparisons),pd.DataFrame(connections)
