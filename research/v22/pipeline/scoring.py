"""Matched target-wise scoring; no pooling repeated targets as independent paths."""
import numpy as np
import pandas as pd
MODELS=['flat','ssvi_strike','ssvi_moneyness','own_iv']
TARGETS=[-.05,-.025,0.,.025,.05]
PAIRS=[('own_iv','ssvi_strike'),('flat','ssvi_strike'),('ssvi_strike','ssvi_moneyness')]

def validate(data,windows):
    if data.empty:return
    keys=['window_id','target_k']
    required=keys+['model','instrument_id','entry_date','exit_date','block','net_error','gross_error','turnover','option_spread_cost','futures_spread_cost','fee_cost','reconciliation_error']
    if not set(required)<=set(data) or data[required].isna().any().any():raise ValueError('Missing outcome identity/value')
    if not data.model.isin(MODELS).all() or not data.target_k.isin(TARGETS).all():raise ValueError('Unknown model/target')
    if data.duplicated(keys+['model']).any():raise ValueError('Duplicate outcome')
    if not np.isfinite(data[required[7:]].to_numpy(float)).all():raise ValueError('Nonfinite outcome')
    if data.reconciliation_error.abs().max()>1e-7:raise ValueError('Ledger mismatch')
    for (wid,target),g in data.groupby(keys):
        if set(g.model)!=set(MODELS):raise ValueError('Unpaired models')
        if wid not in windows:raise ValueError('Unknown window')
        w=windows[wid];t=next(t for t in w['targets'] if t['target']==target)
        for k,v in dict(instrument_id=t['instrument_id'],entry_date=w['path_days'][0],exit_date=w['path_days'][-1],block=w['block']).items():
            if not g[k].eq(v).all():raise ValueError('Changed contract or path: '+k)

def measures(data):
    rows=[]
    for (target,model),g in data.groupby(['target_k','model']):
        rows.append(dict(target_k=target,model=model,n=len(g),variance=float(g.net_error.var(ddof=1)) if len(g)>1 else None,net_mse=float((g.net_error**2).mean()),gross_mse=float((g.gross_error**2).mean()),mean_net=float(g.net_error.mean()),mean_gross=float(g.gross_error.mean()),turnover=float(g.turnover.mean()),option_spread_cost=float(g.option_spread_cost.mean()),futures_spread_cost=float(g.futures_spread_cost.mean()),fee_cost=float(g.fee_cost.mean())))
    return rows

def contrasts(data):
    m=measures(data);table=pd.DataFrame(m)
    if table.empty or len(table)!=20 or table.variance.isna().any():return None
    means=table.groupby('model').mean(numeric_only=True)
    return [dict(baseline=a,candidate=b,baseline_variance=float(means.loc[a,'variance']),candidate_variance=float(means.loc[b,'variance']),variance_difference=float(means.loc[b,'variance']-means.loc[a,'variance']),fraction_variance_reduction=float(1-means.loc[b,'variance']/means.loc[a,'variance']) if means.loc[a,'variance']>0 else None,net_mse_difference=float(means.loc[b,'net_mse']-means.loc[a,'net_mse'])) for a,b in PAIRS]

def score(data,windows,excluded='2026q2_w1'):
    validate(data,windows)
    blocks=sorted({w['block'] for w in windows.values()});coverage=[];gate=True
    for target in TARGETS:
        g=data[data.target_k.eq(target)] if not data.empty else data
        present=set(g.window_id) if not g.empty else set()
        counts={b:sum(windows[w]['block']==b for w in present) for b in blocks}
        passed=len(present)>=20 and all(n>=3 for n in counts.values());gate &= passed
        coverage.append(dict(target_k=target,valid_windows=len(present),intended_windows=24,by_block=counts,passed=passed,missing_windows=sorted(set(windows)-present|{excluded})))
    common=set.intersection(*[set(data.loc[data.target_k.eq(t),'window_id']) for t in TARGETS]) if not data.empty else set()
    primary=contrasts(data) if gate else None
    influences=[]
    if gate:
        for key in ['window_id','block']:
            for value in sorted(data[key].unique()):
                influences.append(dict(omitted_kind=key,omitted=value,contrasts=contrasts(data[~data[key].eq(value)]),note='Influence diagnostic; reduced sample does not re-pass the primary coverage gate.'))
    return dict(status='scored' if gate else 'insufficient_coverage',coverage=coverage,primary_contrasts=primary,target_metrics=measures(data) if not data.empty else [],block_target_metrics={b:measures(g) for b,g in data.groupby('block')} if not data.empty else {},all_target_complete_windows=len(common),common_window_contrasts=contrasts(data[data.window_id.isin(common)]) if not data.empty else None,influence=influences,note='Equal target weight; sample-centered variance with n-1 divisor; matched models per target. Six blocks, not independent scenario rows.')
