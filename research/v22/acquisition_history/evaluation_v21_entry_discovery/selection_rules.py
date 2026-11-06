"""Adopted v2.1 entry-only grid and long-support selection rules."""

import math

import numpy as np

import pandas as pd

EPS=1e-12

MIN_STRIKES=25

def paired_strikes(frame,expiry):
    d=frame[frame.expiration.eq(expiry)]
    if d.duplicated(['strike_price','instrument_class']).any():raise ValueError('Ambiguous strike/right')
    pairs=d.groupby('strike_price').instrument_class.agg(lambda x:set(x)=={'C','P'})
    return np.asarray(sorted(pairs[pairs].index),dtype=float)

def grid_strikes(strikes,forward):
    if not math.isfinite(forward) or forward<=0:raise ValueError('Bad forward anchor')
    strikes=np.unique(np.asarray(strikes,dtype=float))
    if not np.isfinite(strikes).all() or (strikes<=0).any():raise ValueError('Bad strike')
    strikes=strikes[np.abs(np.log(strikes/forward))<=.09+EPS]
    if not len(strikes):return []
    logk=np.log(strikes/forward);chosen=[]
    for target in np.linspace(-.08,.08,31):
        distance=np.abs(logk-target);near=np.flatnonzero(distance<=distance.min()+1e-14)
        chosen.append(float(strikes[near[0]])) # sorted strikes; numerical ties choose lower
    return sorted(set(chosen))

def select_long_support(entry,entry_time,exit_time,primary_expiry,short_expiry,forward):
    """Only long support may fall back; use entry-day definitions/anchor.

Primary and short support are supplied unchanged from original selection. Their
own grid/target failures must still fail the window in the complete selector.
This function alone does not select targets or certify a feasible hedge path.
"""
    if not math.isfinite(forward) or forward<=0:raise ValueError('Bad forward anchor')
    pool=[e for e in sorted(entry.expiration.unique()) if e>primary_expiry and e!=short_expiry and
          7<=(e-entry_time).total_seconds()/86400<=60 and (e-exit_time).total_seconds()/86400>=7]
    pool.sort(key=lambda e:(abs((e-entry_time).total_seconds()/86400-45),e))
    attempts=[]
    for expiry in pool:
        strikes=grid_strikes(paired_strikes(entry,expiry),forward)
        attempts.append(dict(expiry=str(expiry),selected_strikes=len(strikes)))
        if len(strikes)>=MIN_STRIKES:
            return dict(status='selected',expiry=str(expiry),strikes=strikes,attempts=attempts)
    return dict(status='no_eligible_long_support',expiry=None,strikes=[],attempts=attempts)
