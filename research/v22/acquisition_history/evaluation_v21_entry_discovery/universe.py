"""Locked inventories from entry definitions/anchor; later checks never reselect."""
from pathlib import Path
import numpy as np
import pandas as pd
from audit_definitions import eligible,utc
from selection_rules import paired_strikes,grid_strikes,select_long_support
from events import clean
TERMS=['instrument_id','raw_symbol','expiration','strike_price','instrument_class','cfi','asset','underlying_id','underlying','unit_of_measure_qty','currency','exchange','leg_count','security_type','publisher_id']

def select_entry(entry,w,forward):
    primary=pd.Timestamp(w['primary_expiry']);short=pd.Timestamp(w['expiry_inventory'][1]['expiry'])
    grids={}
    for role,expiry in [('primary',primary),('short_support',short)]:
        K=grid_strikes(paired_strikes(entry,expiry),forward)
        if len(K)<25:return dict(status='failed',reason=role+'_grid_below_25',selected_strikes=len(K))
        grids[expiry]=K
    long=select_long_support(entry,utc(w['entry_date']),utc(w['exit_date'],'15:45'),primary,short,forward)
    if long['status']!='selected':return dict(status='failed',reason='long_support_grid_below_25',long_support=long)
    grids[pd.Timestamp(long['expiry'])]=long['strikes'];targets=[]
    K=paired_strikes(entry,primary);K=K[np.abs(np.log(K/forward))<=.09+1e-12]
    for target in [-.05,-.025,0.,.025,.05]:
        distance=np.abs(np.log(K/forward)-target);k=float(K[np.flatnonzero(distance<=distance.min()+1e-14)[0]])
        error=abs(np.log(k/forward)-target)
        if error>.005+1e-12:return dict(status='failed',reason='entry_target_tolerance',target=target,error=float(error))
        right='P' if target<0 else 'C';r=entry[entry.expiration.eq(primary)&entry.strike_price.eq(k)&entry.instrument_class.eq(right)]
        if len(r)!=1:raise ValueError('Ambiguous target definition')
        targets.append(dict(target=target,instrument_id=int(r.iloc[0].instrument_id),strike=k,right=right,log_moneyness=float(np.log(k/forward)),error=float(error)))
        grids[primary]=sorted(set(grids[primary]+[k]))
    if len({x['instrument_id'] for x in targets})!=5:return dict(status='failed',reason='duplicate_entry_targets')
    inventory=pd.concat([entry[entry.expiration.eq(e)&entry.strike_price.isin(K)] for e,K in grids.items()]).sort_values(['expiration','strike_price','instrument_class'])
    if len(inventory)>196 or inventory.instrument_id.duplicated().any():raise ValueError('Inventory size/identity failed')
    # Cross-sectional holdout rank is fixed before quote filtering.
    inventory['strike_rank']=inventory.groupby('expiration').strike_price.rank(method='dense').astype(int)
    inventory['heldout_strike']=inventory.strike_rank.mod(5).eq(0)
    return clean(dict(status='selected',forward=forward,primary_expiry=str(primary),short_expiry=str(short),long_support=long,targets=targets,
                      inventory=inventory[TERMS+['strike_rank','heldout_strike']].to_dict('records')))

def select_window(definitions,w,checkpoint):
    base=dict(window_id=w['window_id'],block=w['block'],entry_date=w['entry_date'],path_days=w['path_days'],future=w['future'],future_id=w['future_id'])
    if not checkpoint['anchor_valid']:return dict(**base,status='failed',reason='entry_future_anchor_invalid')
    entry=eligible(definitions,w['entry_date'],w['future_id'],w['future'])
    result=select_entry(entry,w,checkpoint['anchor_mid']);result.update(base)
    if result['status']!='selected':return result
    original={int(x['instrument_id']):x for x in result['inventory']};issues=[]
    for day in w['path_days']:
        current=eligible(definitions,day,w['future_id'],w['future']).set_index('instrument_id',drop=False)
        for iid,terms in original.items():
            if iid not in current.index:issues.append(dict(day=day,instrument_id=iid,reason='missing_or_ineligible'));continue
            actual=clean(current.loc[iid,TERMS].to_dict())
            if any(actual[k]!=terms[k] for k in TERMS):issues.append(dict(day=day,instrument_id=iid,reason='contract_terms_changed'))
    # Preserve the entry choice; never use future availability to replace it.
    result['daily_definition_issues']=issues
    result['definition_path_valid']=not issues
    return result
