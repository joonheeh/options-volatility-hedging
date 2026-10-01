"""As-of audit for normalized quote STATES, not raw book deltas.

Caller must reconstruct valid BBO states and supply actual quote update times.
Databento bbo-1m ts_event is last TRADE time: never rename it quote_time.
"""
import numpy as np
import pandas as pd


def snapshot(states, decisions, max_age_seconds=60, max_relative_spread=.20):
    """Select most recently received state then filter; never resurrect old valid quotes.

    states columns: instrument_id, received_time, quote_time, bid, ask,
    bid_size, ask_size. decisions: instrument_id, decision_time.
    quote_time is the last BBO update time reconstructed from source semantics.
    """
    if max_age_seconds < 0 or max_relative_spread <= 0:
        raise ValueError("Invalid filter")
    required = {"instrument_id","received_time","quote_time","bid","ask","bid_size","ask_size"}
    if not required.issubset(states.columns):
        raise ValueError("Missing normalized quote-state columns")
    q,d = states.copy(),decisions.copy()
    for frame,col in [(q,"received_time"),(q,"quote_time"),(d,"decision_time")]:
        # UTC conversion is explicit; adapter must not supply naive local times.
        if not isinstance(frame[col].dtype,pd.DatetimeTZDtype):
            raise ValueError("Timezone-aware timestamp columns required")
        frame[col] = frame[col].dt.tz_convert("UTC")
        if frame[col].isna().any():
            raise ValueError("Missing quote-update timestamps cannot establish freshness")
    if q.duplicated(["instrument_id","received_time"]).any():
        raise ValueError("Resolve same-timestamp ordering using source sequence first")
    if (q.quote_time > q.received_time).any():
        raise ValueError("Quote time after receive time")
    result = pd.merge_asof(d.sort_values("decision_time"),q.sort_values("received_time"),
                          left_on="decision_time",right_on="received_time",by="instrument_id",direction="backward")
    result["age_seconds"]=(result.decision_time-result.quote_time).dt.total_seconds()
    result["mid"]=(result.bid+result.ask)/2
    result["relative_spread"]=(result.ask-result.bid)/result.mid
    finite = np.isfinite(result[["bid","ask","bid_size","ask_size"]]).all(axis=1)
    result["valid"]=(finite & (result.bid>0) & (result.ask>result.bid)
                     & (result.bid_size>0) & (result.ask_size>0)
                     & result.age_seconds.between(0,max_age_seconds)
                     & (result.relative_spread <= max_relative_spread))
    return result
