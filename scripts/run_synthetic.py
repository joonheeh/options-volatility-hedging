"""Reproducible implementation checks; NOT empirical market findings.

Run from project root: python scripts/run_synthetic.py
"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import json, platform
from datetime import datetime, timedelta, timezone
import numpy as np
import scipy
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from options_hedging.black import price, greeks
from options_hedging.smile import Surface, fit_surface
from options_hedging.ledger import FuturesLedger

OUT=Path(__file__).resolve().parents[1]/"outputs"
OUT.mkdir(exist_ok=True)


def convergence():
    rng=np.random.default_rng(20260930)
    paths,finest=8000,1280
    f0,k,sigma,rate,tau,mult=5000.,5000.,.20,.04,30/252,50.
    dt=tau/finest
    log_steps=rng.normal(-.5*sigma*sigma*dt,sigma*np.sqrt(dt),(paths,finest))
    f=np.empty((paths,finest+1)); f[:,0]=f0
    f[:,1:]=f0*np.exp(np.cumsum(log_steps,axis=1))
    premium=float(price(f0,k,tau,sigma,np.exp(-rate*tau)))*mult
    payoff=np.maximum(f[:,-1]-k,0)*mult
    rows=[]
    for n in [5,20,80,320,1280]:
        stride=finest//n; step=tau/n
        cash=np.full(paths,premium); hedge=np.zeros(paths); costs=np.zeros(paths); turnover=np.zeros(paths)
        # Vectorized idealized cash ledger: variation settles at every hedge time.
        # Costs separately accumulated at terminal value; identical hedge paths.
        for j in range(n):
            idx=j*stride
            new=greeks(f[:,idx],k,tau-j*step,sigma,np.exp(-rate*(tau-j*step)))["delta"]
            qty=np.abs(new-hedge)
            turnover+=qty
            costs+=qty*(mult*.125+1.50)*np.exp(rate*(tau-j*step))
            hedge=new
            cash=cash*np.exp(rate*step)+mult*hedge*(f[:,idx+stride]-f[:,idx])
        turnover+=np.abs(hedge)
        costs+=np.abs(hedge)*(mult*.125+1.50)
        gross=(cash-payoff)*np.exp(-rate*tau)
        net=gross-costs*np.exp(-rate*tau)
        for label,pnl in [("zero_cost",gross),("assumed_cost",net)]:
            rows.append({"rebalances":n,"scenario":label,"paths":paths,
                         "rmse_usd":float(np.sqrt(np.mean(pnl*pnl))),
                         "mean_pnl_usd":float(pnl.mean()),
                         "std_pnl_usd":float(pnl.std(ddof=1)),
                         "mean_pnl_se_usd":float(pnl.std(ddof=1)/np.sqrt(paths)),
                         "mean_turnover_contracts":float(turnover.mean()),
                         "mean_discounted_cost_usd":0. if label=="zero_cost" else float((costs*np.exp(-rate*tau)).mean())})
    df=pd.DataFrame(rows); df.to_csv(OUT/"synthetic_hedging.csv",index=False)
    fig,ax=plt.subplots(figsize=(7,4.3))
    for label,g in df.groupby("scenario",sort=False):
        ax.plot(g.rebalances,g.rmse_usd,"o-",label=label.replace("_"," "))
    ax.set(xscale="log",xlabel="Rebalances over 30/252 years",ylabel="Discounted replication RMSE ($/option)",title="Synthetic Black world: hedging frequency and costs")
    ax.grid(alpha=.2); ax.legend(); fig.tight_layout(); fig.savefig(OUT/"synthetic_hedging.png",dpi=170); plt.close(fig)
    return {"seed":20260930,"paths":paths,"finest_steps":finest,"tau":tau,
            "f0":f0,"strike":k,"volatility":sigma,"rate":rate,"multiplier":mult,
            "assumed_futures_half_spread_points":.125,"assumed_fee_per_side":1.5,
            "option_spread":0,"fractional_hedges":True,"rows":rows}


def calibration():
    true=Surface(np.array([14,30,60])/365,np.array([.0018,.004,.009]),-.65,.65)
    taus=np.repeat(true.maturities,31); ks=np.tile(np.linspace(-.10,.10,31),3)
    f=5000; strikes=f*np.exp(ks); d=np.exp(-.04*taus)
    rights=np.where(ks<0,"put","call")
    truth_vol=true.volatility(ks,taus)
    truth=np.where(rights=="call",price(f,strikes,taus,truth_vol,d),price(f,strikes,taus,truth_vol,d,"put"))
    # Deterministic held-out strike ranks, no random split across time.
    hold=np.tile(np.arange(31)%5==2,3); train=~hold
    rng=np.random.default_rng(573)
    mids=np.maximum(truth+rng.normal(0,.025,len(truth)),.001)
    scale=np.full(len(taus),.10)
    results={}; models={}
    for name,flat in [("flat",True),("ssvi",False)]:
        s,info=fit_surface(f,strikes[train],taus[train],mids[train],scale[train],d[train],rights[train],flat)
        vol=s.volatility(ks,taus)
        pred=np.where(rights=="call",price(f,strikes,taus,vol,d),price(f,strikes,taus,vol,d,"put"))
        results[name]={"optimizer":info,"heldout_rmse_points":float(np.sqrt(np.mean((pred[hold]-mids[hold])**2))),
                       "theta":s.theta.tolist(),"rho":s.rho,"eta":s.eta}
        models[name]=s
    fig,axes=plt.subplots(1,2,figsize=(10,4))
    t=30/365; grid=np.linspace(-.10,.10,101); strike=f*np.exp(grid)
    axes[0].plot(grid,true.volatility(grid,t)*100,label="generating SSVI")
    for name,s in models.items(): axes[0].plot(grid,s.volatility(grid,t)*100,"--",label=name)
    s=models["ssvi"]
    for conv in ["sticky_strike","sticky_moneyness"]:
        axes[1].plot(grid,s.delta(f,strike,t,np.exp(-.04*t),convention=conv),label=conv.replace("_"," "))
    axes[0].set(xlabel="log(K/F)",ylabel="Implied volatility (%)",title="Synthetic 30-day smile")
    axes[1].set(xlabel="log(K/F)",ylabel="Call futures delta",title="Identical fitted prices, different deltas")
    for ax in axes: ax.legend(fontsize=8); ax.grid(alpha=.2)
    fig.tight_layout(); fig.savefig(OUT/"synthetic_smile.png",dpi=170); plt.close(fig)
    results["note"]="Recovery experiment generated from SSVI; its fit advantage is not evidence of market superiority."
    return results


def ledger_example():
    t=datetime(2024,1,2,20,46,tzinfo=timezone.utc)
    a=FuturesLedger(t,lend_rate=.04,borrow_rate=.05)
    a.cashflow(t,250,"short_option_premium")
    a.trade(t,.5,100.125,1.5)
    a.settle(t+timedelta(hours=1),102)
    a.trade(t+timedelta(days=1),.6,103.125,1.5)
    a.settle(t+timedelta(days=1,hours=1),101)
    a.trade(t+timedelta(days=2),0,103.875,1.5)
    a.cashflow(t+timedelta(days=2),-300,"option_close")
    pd.DataFrame(a.history).to_csv(OUT/"synthetic_ledger.csv",index=False)
    return {"terminal_cash":a.cash,"terminal_futures":a.quantity,"events":len(a.history)}


if __name__ == "__main__":
    results={"label":"SYNTHETIC ONLY; NO MARKET DATA", "python":platform.python_version(),
             "numpy":np.__version__,"scipy":scipy.__version__,"pandas":pd.__version__,
             "hedging":convergence(),"calibration":calibration(),"ledger":ledger_example()}
    (OUT/"synthetic_results.json").write_text(json.dumps(results,indent=2)+"\n")
    print(pd.read_csv(OUT/"synthetic_hedging.csv").to_string(index=False))
    print(json.dumps(results["calibration"],indent=2))
    print("Synthetic experiments finished; saved in outputs/")
