"""Offline adaptation: frozen inventories, local clocks and causal execution times."""
from pathlib import Path
import json,math,io,zipfile,shutil
import numpy as np
import pandas as pd
from definitions_reader import sha,save,Halt
from quotes import clocks,read_export
from core.rolling_analysis import calibrate,supported
from core.smile import Surface
from core.black import implied_vol,greeks
from core.historical_pilot import hedge_path
from scoring import MODELS,TARGETS,score
VARIANTS=[('primary',.05,60,'historical_tick'),('age15',.05,15,'historical_tick'),('fixed_tick',.05,60,'fixed_tick'),('rate0',0.,60,'historical_tick'),('rate10',.10,60,'historical_tick')]

def load_quotes(out,report,windows,jobs,receipts,rate,age):
    frames=[];futures={}
    for j in jobs:
        rec=receipts.get(j['node_key'],{})
        p=Path(out)/(j['node_key']+'.compact.zip')
        if rec.get('status')!='processed' or not p.exists() or sha(p)!=rec['export_sha256']:raise Halt('Incomplete/changed option exports')
        s=report['daily_checkpoints'][j['day']]
        q,_=read_export(p,j['query']['symbols'],clocks(j['day'],s));q['date']=j['day'];q['window_id']=j['window_id'];frames.append(q)
    q=pd.concat(frames,ignore_index=True)
    for c in ['decision_time','ts_recv','ts_event']:q[c]=pd.to_datetime(q[c],utc=True,format='mixed')
    if q.duplicated(['date','instrument_id','decision_time']).any():raise Halt('Duplicate option snapshots across batches')
    for day,s in report['daily_checkpoints'].items():
        for delay,x in s['execution_by_delay_seconds'].items():futures[(day,int(delay))]=dict(x['state'],timestamp=pd.Timestamp(x['timestamp']),wait_seconds=x['wait_seconds'])
    inv=pd.DataFrame([dict(row,window_id=wid) for wid,w in windows.items() for row in w['inventory']])
    inv['expiration']=pd.to_datetime(inv.expiration,utc=True,format='mixed')
    q=q.merge(inv,on=['window_id','instrument_id'],validate='many_to_one')
    q['future_mid']=q.date.map({d:report['daily_checkpoints'][d]['execution_by_delay_seconds']['0']['state']['mid'] for d in report['daily_checkpoints']})
    q['future_ts_recv']=pd.to_datetime(q.date.map({d:report['daily_checkpoints'][d]['execution_by_delay_seconds']['0']['state']['ts_recv'] for d in report['daily_checkpoints']}),utc=True,format='mixed')
    q['valid']=q.state_valid&q.both_sides_age_seconds.between(0,age)&q.relative_spread.le(.2)
    q['right']=np.where(q.instrument_class.eq('C'),'call','put')
    q['tau']=(q.expiration-q.decision_time).dt.total_seconds()/(365*86400)
    q['discount']=np.exp(-rate*q.tau)
    intrinsic=q.discount*np.maximum(np.where(q.right.eq('call'),q.future_mid-q.strike_price,q.strike_price-q.future_mid),0)
    upper=q.discount*np.where(q.right.eq('call'),q.future_mid,q.strike_price)
    q['bounds_valid']=q.tau.gt(0)&q.mid.gt(intrinsic)&q.mid.lt(upper)
    q['otm']=np.where(q.strike_price<q.future_mid,q.right.eq('put'),q.right.eq('call'))
    q['calibration']=True;q['heldout']=q.heldout_strike
    q['receive_skew_seconds']=(q.ts_recv-q.future_ts_recv).dt.total_seconds().abs()
    return q,futures

def fit_days(q,out,variant,weight,identity):
    fits={};domains={};metrics=[];failures=[]
    folder=Path(out)/'fits'/variant;folder.mkdir(parents=True,exist_ok=True)
    for day in sorted(q.date.unique()):
        p=folder/(day+'.json')
        if p.exists():
            v=json.loads(p.read_text())
            if v['identity']!=identity:raise Halt('Fit checkpoint source/input changed')
        else:
            if shutil.disk_usage(folder).free<64*1024**2:raise Halt('Low disk before fit checkpoint; existing fits preserved')
            f,d,m,params,preds,failed=calibrate(q,[day],weight)
            v=dict(identity=identity,parameters=params,metrics=m.to_dict('records'),predictions=preds.to_dict('records'),failures=failed.to_dict('records'),domain=d[day].reset_index().to_dict('records') if day in d else None)
            save(p,v)
        metrics.extend(v['metrics']);failures.extend(v['failures'])
        if v['domain'] is not None:
            fits[day]={x['model']:Surface(np.array(x['maturities']),np.array(x['theta']),x['rho'],x['eta']) for x in v['parameters']}
            domains[day]=pd.DataFrame(v['domain']).set_index('tau')
        print(f'{variant}: fit checkpoint {day}',flush=True)
    return fits,domains,metrics,failures

def replay_paths(q,futures,windows,fits,domains,rate):
    index=q.set_index(['date','decision_time','instrument_id']);out=[];exclusions=[];traces=[];deltarows=[]
    for wid,w in windows.items():
        # Six fixed observations; secondary one-session paths retain the same locked target.
        paths=[(5,w['path_days'])]+[(1,w['path_days'][i:i+2]) for i in range(5)]
        for target in w['targets']:
            for horizon,days in paths:
                meta=dict(window_id=wid,block=w['block'],target_k=target['target'],instrument_id=target['instrument_id'],entry_date=days[0],exit_date=days[-1],horizon=horizon,strike=target['strike'],right='put' if target['right']=='P' else 'call')
                obs=[index.loc[(day,pd.Timestamp(day+' 15:45',tz='America/New_York').tz_convert('UTC'),target['instrument_id'])] for day in days]
                meta.update(expiration=str(obs[0].expiration),raw_symbol=obs[0].raw_symbol)
                reason=''
                if not all(o.valid and o.bounds_valid for o in obs):reason='invalid_held_decision'
                elif any(day not in fits for day in days):reason='surface_unavailable'
                elif any(not supported(domains[day],o.strike_price,o.tau) for day,o in zip(days,obs)):reason='held_contract_outside_surface_domain'
                deltas={}
                if not reason:
                    try:
                        for model in MODELS:
                            vals=[]
                            for day,o in zip(days[:-1],obs[:-1]):
                                if model=='own_iv':
                                    iv=implied_vol(o.mid,o.future_mid,o.strike_price,o.tau,o.discount,o.right)
                                    delta=float(greeks(o.future_mid,o.strike_price,o.tau,iv,o.discount,o.right)['delta'])
                                else:delta=float(fits[day]['flat' if model=='flat' else 'ssvi'].delta(o.future_mid,o.strike_price,o.tau,o.discount,o.right,'sticky_moneyness' if model=='ssvi_moneyness' else 'sticky_strike'))
                                if not math.isfinite(delta):raise ValueError('Nonfinite delta')
                                vals.append(delta)
                            deltas[model]=vals
                    except (ValueError,RuntimeError,FloatingPointError):reason='delta_failed'
                for delay in [0,60,300]:
                    if reason:exclusions.append(dict(**meta,delay_seconds=delay,reason=reason));continue
                    fs=[futures[(day,delay)] for day in days];times=[f['timestamp'] for f in fs]
                    opts=[index.loc[(day,t,target['instrument_id'])] for day,t in zip(days,times)]
                    if not opts[0].valid or not opts[-1].valid:
                        exclusions.append(dict(**meta,delay_seconds=delay,reason='invalid_option_execution'));continue
                    enough=min(opts[0].bid_sz_00,opts[-1].ask_sz_00)>=1
                    for vals in deltas.values():
                        for integer in [False,True]:
                            changes=np.diff(np.r_[0,np.round(vals) if integer else vals,0])
                            enough &= all(abs(c)<=f['ask_sz_00' if c>0 else 'bid_sz_00'] for c,f in zip(changes,fs))
                    if not enough:exclusions.append(dict(**meta,delay_seconds=delay,reason='insufficient_displayed_size'));continue
                    for model,vals in deltas.items():
                        for integer in [False,True]:
                            for fee in [0.,2.5,5.]:
                                result,trace,_=hedge_path(times,[o.bid_px_00 for o in opts],[o.ask_px_00 for o in opts],[f['bid_px_00'] for f in fs],[f['ask_px_00'] for f in fs],vals,future_fee=fee,option_fee=fee,integer=integer)
                                out.append(dict(**meta,model=model,delay_seconds=delay,fee_per_side=fee,entry_observed_k=float(np.log(obs[0].strike_price/obs[0].future_mid)),fixed_clock=all(f['wait_seconds']==0 for f in fs),**result))
                                if horizon==5 and delay==60 and not integer and fee==2.5:traces.extend(dict(**meta,model=model,**r) for r in trace)
                        if horizon==5 and delay==60:deltarows.extend(dict(**meta,model=model,date=day,delta=d) for day,d in zip(days[:-1],vals))
    columns=['window_id','block','target_k','instrument_id','entry_date','exit_date','horizon','model','delay_seconds','fee_per_side','integer','net_error','gross_error','turnover','option_spread_cost','futures_spread_cost','fee_cost','reconciliation_error','fixed_clock']
    return pd.DataFrame(out) if out else pd.DataFrame(columns=columns),pd.DataFrame(exclusions),pd.DataFrame(traces),pd.DataFrame(deltarows)

def run(out,report,windows,jobs,receipts,source_identity):
    out=Path(out);output=out/'analysis';output.mkdir(exist_ok=True)
    primary_frames={};scores={}
    identity=source_identity+':'+__import__('hashlib').sha256(json.dumps({k:v['export_sha256'] for k,v in receipts.items()},sort_keys=True).encode()).hexdigest()
    for variant,rate,age,weight in VARIANTS:
        checkpoint=output/(variant+'_done.json')
        if checkpoint.exists():
            v=json.loads(checkpoint.read_text())
            if v['identity']!=identity or any(sha(output/k)!=h for k,h in v['exports'].items()):raise Halt('Analysis checkpoint changed')
            result=pd.read_csv(output/(variant+'_results.csv.gz'));scores[variant]=v['score']
        else:
            q,f=load_quotes(out,report,windows,jobs,receipts,rate,age)
            fits,domains,metrics,failed=fit_days(q,output,variant,weight,identity)
            result,exclusions,traces,deltas=replay_paths(q,f,windows,fits,domains,rate)
            for name,frame in [('results',result),('exclusions',exclusions),('trace',traces),('deltas',deltas),('fit_metrics',pd.DataFrame(metrics)),('fit_failures',pd.DataFrame(failed))]:frame.to_csv(output/(variant+'_'+name+'.csv.gz'),index=False)
            primary=result[result.horizon.eq(5)&result.delay_seconds.eq(60)&~result.integer&result.fee_per_side.eq(2.5)]
            scores[variant]=score(primary,windows)
            cells=[]
            for wid in sorted(set(windows)|{'2026q2_w1'}):
                for target in TARGETS:
                    survived=bool((primary.window_id.eq(wid)&primary.target_k.eq(target)).any())
                    reasons=[]
                    if wid=='2026q2_w1':reasons=['excluded_definition_window']
                    elif not exclusions.empty:reasons=sorted(set(exclusions.loc[exclusions.window_id.eq(wid)&exclusions.target_k.eq(target)&exclusions.horizon.eq(5)&exclusions.delay_seconds.eq(60),'reason']))
                    cells.append(dict(window_id=wid,block=wid.split('_')[0],target_k=target,survived=survived,reason=';'.join(reasons) if not survived else ''))
            pd.DataFrame(cells).to_csv(output/(variant+'_coverage.csv.gz'),index=False)
            save(checkpoint,dict(identity=identity,score=scores[variant],exports={p.name:sha(p) for p in output.glob(variant+'_*.csv.gz')}))
        primary_frames[variant]=result[result.horizon.eq(5)&result.delay_seconds.eq(60)&~result.integer&result.fee_per_side.eq(2.5)]
    paired={};base=primary_frames['primary'];keys=['window_id','target_k','instrument_id','model']
    for variant,frame in primary_frames.items():
        if variant=='primary':continue
        a=base.merge(frame[keys],on=keys,validate='one_to_one');b=frame.merge(base[keys],on=keys,validate='one_to_one')
        paired[variant]=dict(primary_on_common=score(a,windows),sensitivity_on_common=score(b,windows))
    # All pre-specified execution scenarios remain descriptive, with paired comparisons.
    scenarios={};scenario_pairs={}
    result=pd.read_csv(output/'primary_results.csv.gz')
    five=result[result.horizon.eq(5)]
    for (delay,integer,fee),g in five.groupby(['delay_seconds','integer','fee_per_side']):
        name=f'delay{delay}_integer{integer}_fee{fee}'
        scenarios[name]=score(g,windows)
        a=base.merge(g[keys],on=keys,validate='one_to_one');b=g.merge(base[keys],on=keys,validate='one_to_one')
        scenario_pairs[name]=dict(primary_on_common=score(a,windows),scenario_on_common=score(b,windows))
    fixed=base[base.fixed_clock]
    strict_clock=score(fixed,windows)
    original=base[~base.window_id.str.endswith('_w4')]
    original_counts={str(t):dict(windows=int(original[original.target_k.eq(t)].window_id.nunique()),by_block=original[original.target_k.eq(t)].groupby('block').window_id.nunique().to_dict()) for t in TARGETS}
    from scoring import measures,contrasts
    original_summary=dict(counts=original_counts,contrasts=contrasts(original),target_metrics=measures(original),note='Original 17 retained windows out of 18 intended; descriptive sensitivity, never substitutes for the expanded primary gate.')
    one=result[result.horizon.eq(1)]
    one=one.assign(net_mse=one.net_error**2,gross_mse=one.gross_error**2)
    one.groupby(['delay_seconds','integer','fee_per_side','model','target_k']).agg(paths=('net_error','size'),mean_net=('net_error','mean'),mean_gross=('gross_error','mean'),net_mse=('net_mse','mean'),gross_mse=('gross_mse','mean'),turnover=('turnover','mean'),fees=('fee_cost','mean'),option_spread=('option_spread_cost','mean'),future_spread=('futures_spread_cost','mean')).to_csv(output/'one_session_summary.csv')
    save(output/'study_summary.json',dict(identity=identity,execution_scenarios=scenarios,paired_execution_scenarios=scenario_pairs,strict_fixed_clock=strict_clock,original_sample=original_summary,variants=scores,paired_sensitivities=paired,status=scores['primary']['status'],note='No causal claim that better fit improves hedging; quote availability is not proof of a fill.'))
    return output/'study_summary.json'
