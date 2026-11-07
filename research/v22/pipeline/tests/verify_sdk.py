"""Synthetic native DBN round trip, zero API calls. Run in the acquisition environment."""
from pathlib import Path
import sys,json,tempfile,importlib.metadata
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pandas as pd
import databento as db,databento_dbn as native
from quotes import compact,read_export

def verify():
    t=pd.Timestamp('2025-11-03T20:45Z');ids=[100,101,102]
    m=native.Metadata(dataset='GLBX.MDP3',start=(t-pd.Timedelta(25,'min')).value,end=(t+pd.Timedelta(15,'min')).value,stype_in=native.SType.INSTRUMENT_ID,stype_out=native.SType.INSTRUMENT_ID,schema=native.Schema.MBP_1,symbols=[str(i) for i in ids])
    parts=[m.encode()]
    for seconds,size in [(-2,1),(-1,2),(0,3),(60,4),(300,5)]:
        stamp=t+pd.Timedelta(seconds,'s')
        for iid in ids[:2]:
            pair=native.BidAskPair(bid_px=10_000_000_000,ask_px=10_250_000_000,bid_sz=size,ask_sz=size)
            record=native.MBP1Msg(publisher_id=1,instrument_id=iid,ts_event=stamp.value-1000000,price=10_000_000_000,size=1,action=native.Action.ADD,side=native.Side.BID,depth=0,ts_recv=stamp.value,flags=128,sequence=size,levels=pair)
            parts.append(bytes(record))
    times=[t+pd.Timedelta(delay,'s') for delay in [0,60,300]]
    with tempfile.TemporaryDirectory() as folder:
        raw=Path(folder)/'synthetic.dbn';raw.write_bytes(b''.join(parts));out=Path(folder)/'synthetic.compact.zip'
        summary=compact(db,raw,ids,times,out);frame,_=read_export(out,ids,times)
    assert len(frame)==9 and summary['rows']==10
    assert frame.loc[frame.instrument_id.isin(ids[:2]),'state_valid'].all()
    assert not frame.loc[frame.instrument_id.eq(102),'state_valid'].any()
    assert frame.loc[frame.instrument_id.isin(ids[:2]),'both_sides_age_seconds'].eq(0).all()
    return dict(status='passed',synthetic_data=True,api_calls=0,versions={n:importlib.metadata.version(n) for n in ['databento','databento-dbn','pandas','numpy','scipy']},rows=summary['rows'],snapshots=len(frame),missing_ID_preserved=True)
if __name__=='__main__':print(json.dumps(verify(),indent=2))
