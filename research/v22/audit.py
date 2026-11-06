"""Offline audit. Usage: python audit.py /path/to/evaluation_v22_options_review.zip"""
import sys,zipfile,tempfile,json,io,math
from pathlib import Path
import numpy as np,pandas as pd
z=zipfile.ZipFile(sys.argv[1]);scratch=tempfile.TemporaryDirectory();root=Path(scratch.name)
for n in z.namelist():
 if n.startswith('source/'):
  p=root/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(z.read(n))
sys.path.insert(0,str(root/'source'))
from core.smile import Surface
from scoring import contrasts
read=lambda f:pd.read_csv(io.BytesIO(z.read('analysis/'+f+'.csv.gz')),compression='gzip')
d=read('primary_results');d=d[(d.horizon==5)&(d.delay_seconds==60)&(~d.integer)&(d.fee_per_side==2.5)]
trace=read('primary_trace');delta=read('primary_deltas')
futures=json.loads(z.read('source/evidence/futures_report.json'))['daily_checkpoints']
params={day:json.loads(z.read('analysis/fits/primary/'+day+'.json'))['parameters'] for day in futures}
N=lambda x:(1+math.erf(x/math.sqrt(2)))/2
# Independent scalar discounted Black expression; fixed tau/discount during bumps.
def black(f,k,t,s,disc,right):
 v=s*math.sqrt(t);d1=(math.log(f/k)+.5*v*v)/v;d2=d1-v
 return disc*(f*N(d1)-k*N(d2)) if right=='call' else disc*(k*N(-d2)-f*N(-d1))
checks=[]
for _,row in delta[delta.model.isin(['ssvi_strike','ssvi_moneyness'])].iterrows():
 day=row.date;fp=next(x for x in params[day] if x['model']=='ssvi');s=Surface(np.array(fp['maturities']),np.array(fp['theta']),fp['rho'],fp['eta'])
 F=futures[day]['execution_by_delay_seconds']['0']['state']['mid'];t=(pd.Timestamp(row.expiration)-pd.Timestamp(day+' 15:45',tz='America/New_York').tz_convert('UTC')).total_seconds()/(365*86400);disc=math.exp(-.05*t);K=row.strike
 sig=float(s.volatility(math.log(K/F),t));conv='sticky_strike' if row.model=='ssvi_strike' else 'sticky_moneyness'
 h=F*1e-5
 def bumped(f):
  vol=sig if conv=='sticky_strike' else float(s.volatility(math.log(K/f),t))
  return black(f,K,t,vol,disc,row.right)
 fd=(bumped(F+h)-bumped(F-h))/(2*h)
 checks.append(dict(model=row.model,date=day,window_id=row.window_id,target_k=row.target_k,analytic=float(s.delta(F,K,t,disc,row.right,conv)),recorded=row.delta,finite_difference=fd))
checks=pd.DataFrame(checks);checks.to_csv('delta_checks.csv',index=False)
pair=d.pivot(index=['window_id','target_k'],columns='model',values='net_error');pair['difference']=pair.ssvi_moneyness-pair.ssvi_strike
# Difference of gross errors must equal different delta holdings times subsequent futures moves.
reconc=[];intervals=[]
for (wid,t),g in trace.groupby(['window_id','target_k']):
 a=g[g.model=='ssvi_strike'].sort_values('time');b=g[g.model=='ssvi_moneyness'].sort_values('time')
 if len(a)!=6 or len(b)!=6:raise ValueError('Unexpected trace length')
 F=a.future_mid.to_numpy();corr=b.target.to_numpy()-a.target.to_numpy();pnl=50*corr[:-1]*np.diff(F)
 outcomes=d[(d.window_id==wid)&(d.target_k==t)].set_index('model');gross=outcomes.loc['ssvi_moneyness','gross_error']-outcomes.loc['ssvi_strike','gross_error'];net=outcomes.loc['ssvi_moneyness','net_error']-outcomes.loc['ssvi_strike','net_error'];costs=lambda m:sum(outcomes.loc[m,c] for c in ['option_spread_cost','futures_spread_cost','fee_cost'])
 reconc.append(dict(window_id=wid,target_k=t,gross_difference=gross,delta_pnl=float(pnl.sum()),gross_residual=float(gross-pnl.sum()),net_residual=float(net-(pnl.sum()-costs('ssvi_moneyness')+costs('ssvi_strike')))))
 for i in range(5):intervals.append(dict(window_id=wid,target_k=t,start=a.iloc[i].time,end=a.iloc[i+1].time,future_move=F[i+1]-F[i],delta_correction=corr[i],pnl_difference=pnl[i]))
reconc=pd.DataFrame(reconc);reconc.to_csv('path_reconciliation.csv',index=False);intervals=pd.DataFrame(intervals);intervals.to_csv('interval_attribution.csv',index=False)
loo=[]
for wid in sorted(d.window_id.unique()):
 c=contrasts(d[d.window_id!=wid]);loo.append(dict(omitted=wid,strike_vs_flat=100*c[1]['fraction_variance_reduction'],moneyness_vs_strike=100*c[2]['fraction_variance_reduction']))
pd.DataFrame(loo).to_csv('window_influence.csv',index=False)
summary=dict(delta_rows=len(checks),max_analytic_recorded_error=float(abs(checks.analytic-checks.recorded).max()),max_finite_difference_error=float(abs(checks.analytic-checks.finite_difference).max()),max_gross_reconciliation=float(reconc.gross_residual.abs().max()),max_net_reconciliation=float(reconc.net_residual.abs().max()),window_influence=loo)
summary['q2_path_means']=d[d.block=='2025q2'].groupby(['window_id','model'])[['net_error','gross_error']].mean().reset_index().to_dict('records')
summary['q2_interval_means']=intervals[intervals.window_id.str.startswith('2025q2')].groupby(['window_id','start','end']).agg(future_move=('future_move','first'),delta_correction=('delta_correction','mean'),pnl_difference=('pnl_difference','mean')).reset_index().to_dict('records')
summary['bias_and_mse']=d.groupby('model').agg(mean_net=('net_error','mean'),mse=('net_error',lambda x:float((x*x).mean()))).reset_index().to_dict('records')
# Decomposition uses each target's own matched sample and means, then equal target average.
parts=[]
for target,g in pair.groupby(level='target_k'):
 x=g.ssvi_strike;y=g.difference;parts.append(dict(target_k=target,var_correction=float(y.var()),twice_covariance=float(2*x.cov(y)),variance_change=float(g.ssvi_moneyness.var()-x.var())))
summary['variance_decomposition']=parts
Path('audit_summary.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2))
