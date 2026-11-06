"""Optional offline DBN serialization/decoding check; entirely synthetic data."""
from pathlib import Path
import sys,json,importlib.metadata,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import databento as db,databento_dbn as native
from test_events import normal
from events import compact
from audit_definitions import utc

def verify():
    m=native.Metadata(dataset='GLBX.MDP3',start=utc('2025-04-07','15:20').value,end=utc('2025-04-07','16:00').value,stype_in=native.SType.RAW_SYMBOL,stype_out=native.SType.INSTRUMENT_ID,schema=native.Schema.MBP_1,symbols=['ESM5'])
    parts=[m.encode()]
    for i,row in enumerate(normal()):
        pair=native.BidAskPair(bid_px=round(row['bid_px_00']*1e9),ask_px=round(row['ask_px_00']*1e9),bid_sz=row['bid_sz_00'],ask_sz=row['ask_sz_00'])
        rec=native.MBP1Msg(publisher_id=1,instrument_id=100,ts_event=row['ts_event'].value,price=round(row['bid_px_00']*1e9),size=1,action=native.Action.ADD,side=native.Side.BID,depth=0,ts_recv=row['ts_recv'].value,flags=row['flags'],sequence=i,levels=pair)
        parts.append(bytes(rec))
    with tempfile.TemporaryDirectory() as t:
        p=Path(t)/'fixture.dbn';p.write_bytes(b''.join(parts))
        s=compact(db,p,'2025-04-07',100,Path(t)/'fixture.compact.zip')
    assert s['anchor_valid'] and s['decision_valid']
    assert s['execution_by_delay_seconds']['60']['wait_seconds']==5
    assert s['execution_by_delay_seconds']['300']['wait_seconds']==1
    return dict(synthetic_data=True,api_calls=0,versions={n:importlib.metadata.version(n) for n in ['databento','databento-dbn','pandas']},rows=s['rows'],anchor_valid=s['anchor_valid'],decision_valid=s['decision_valid'],waits_seconds={k:v['wait_seconds'] if v else None for k,v in s['execution_by_delay_seconds'].items()},note='Actual SDK DBN serialization and decoding; synthetic prices, not new market evidence.')
if __name__=='__main__':
    r=verify();print(json.dumps(r,indent=2))
