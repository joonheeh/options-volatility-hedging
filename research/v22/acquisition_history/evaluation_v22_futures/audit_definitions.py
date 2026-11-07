from pathlib import Path
import pandas as pd

def utc(day,time='15:30'):return pd.Timestamp(day+'T'+time,tz='America/New_York').tz_convert('UTC')

def eligible(out,day,future_id,future):
    d=pd.read_csv(Path(out)/(day+'_option_definitions.csv.gz'))
    d['expiration']=pd.to_datetime(d.expiration,utc=True,format='mixed')
    return d[d.security_update_action.isin(['A','M'])&d.asset.isin(['EW','EW1','EW2','EW3','EW4'])&d.underlying_id.eq(future_id)&d.underlying.eq(future)&d.unit_of_measure_qty.eq(50)&d.currency.eq('USD')&d.exchange.eq('XCME')&d.leg_count.eq(0)&d.security_type.eq('OOF')&d.publisher_id.eq(1)&d.expiration.gt(utc(day))&((d.instrument_class.eq('C')&d.cfi.eq('OCEFPS'))|(d.instrument_class.eq('P')&d.cfi.eq('OPEFPS')))].copy()
