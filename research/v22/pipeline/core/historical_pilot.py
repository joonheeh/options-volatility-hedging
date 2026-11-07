"""Small fixed-cohort engineering replay. All monetary results are USD.

One SHORT option plus a long signed delta hedge. Fractional futures are a
model comparison convention, not a claim of executable contract fractions.
Cash financing defaults to zero; no official settlement or margin series.
"""
import math
import numpy as np
import pandas as pd
from .ledger import FuturesLedger


def hedge_path(times, option_bid,option_ask,future_bid,future_ask,deltas,
               future_fee=2.5,option_fee=2.5,integer=False,cash_rate=0.):
    times=[pd.Timestamp(t) for t in times]
    n=len(times)
    arrays=[np.asarray(x,float) for x in [option_bid,option_ask,future_bid,future_ask]]
    ob,oa,fb,fa=arrays;delta=np.asarray(deltas,float)
    if n<2 or any(len(x)!=n for x in arrays) or len(delta)!=n-1:raise ValueError('Path shape mismatch')
    if any(t.tzinfo is None for t in times) or any(b<=a for a,b in zip(times,times[1:])):raise ValueError('Strict chronological aware times required')
    # The option trades only at the endpoints; intermediate execution-time
    # option quotes need not exist. Daily observation quotes are gated upstream.
    ob_end,oa_end=ob[[0,-1]],oa[[0,-1]]
    if any((~np.isfinite(x)).any() for x in [ob_end,oa_end,fb,fa,delta]) or (ob_end<=0).any() or (oa_end<=ob_end).any() or (fb<=0).any() or (fa<=fb).any():raise ValueError('Invalid executable quotes')
    if not all(math.isfinite(x) for x in [future_fee,option_fee,cash_rate]) or min(future_fee,option_fee)<0:raise ValueError('Invalid costs')
    targets=np.r_[np.round(delta) if integer else delta,0.]
    om=(ob+oa)/2;fm=(fb+fa)/2
    changes=np.diff(np.r_[0.,targets]);turnover=float(np.abs(changes).sum())
    gross=float(50*(om[0]-om[-1]+np.dot(targets[:-1],np.diff(fm))))
    option_spread=float(50*((oa[0]-ob[0])/2+(oa[-1]-ob[-1])/2))
    futures_spread=float(50*np.dot(np.abs(changes),(fa-fb)/2))
    fees=float(turnover*future_fee+2*option_fee)
    closed_form=gross-option_spread-futures_spread-fees
    ledger=FuturesLedger(times[0].to_pydatetime(),lend_rate=cash_rate,borrow_rate=cash_rate)
    ledger.cashflow(times[0].to_pydatetime(),50*ob[0]-option_fee,'short_option_entry_less_fee')
    rows=[]
    for i,t in enumerate(times):
        change=targets[i]-ledger.quantity
        execution=fa[i] if change>0 else fb[i] if change<0 else fm[i]
        ledger.trade(t.to_pydatetime(),float(targets[i]),float(execution),future_fee)
        rows.append(dict(time=str(t),target=float(targets[i]),change=float(change),execution_price=float(execution),future_mid=float(fm[i]),cash_after_future_trade=ledger.cash,unrealized=ledger.unrealized(fm[i])))
    ledger.cashflow(times[-1].to_pydatetime(),-50*oa[-1]-option_fee,'option_exit_less_fee')
    if abs(ledger.quantity)>1e-10:raise AssertionError('Residual futures position')
    if cash_rate==0 and not math.isclose(ledger.cash,closed_form,abs_tol=1e-7):raise AssertionError('FIFO ledger/independent midpoint-cost identity disagree')
    return dict(gross_error=gross,net_error=ledger.cash,option_spread_cost=option_spread,futures_spread_cost=futures_spread,fee_cost=fees,turnover=turnover,reconciliation_error=ledger.cash-closed_form,integer=integer),rows,ledger.history
