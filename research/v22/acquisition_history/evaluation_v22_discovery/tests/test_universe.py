import sys,unittest
from pathlib import Path
import pandas as pd,numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from universe import select_entry,select_window
import universe
from unittest.mock import patch
from selection_rules import select_long_support

def fixture(sparse_long=True):
    specs=[('2025-05-09',np.arange(4400,5601,10)),('2025-04-25',np.arange(4400,5601,10)),('2025-05-23',np.arange(3000,7001,100) if sparse_long else np.arange(4400,5601,10)),('2025-05-16',np.arange(4400,5601,10))]
    rows=[]
    for e,K in specs:
        for k in K:
            for right in ['C','P']:
                iid=len(rows)+1000
                rows.append(dict(instrument_id=iid,raw_symbol=str(iid),expiration=pd.Timestamp(e+'T20:00Z'),strike_price=float(k),instrument_class=right,cfi='OCEFPS' if right=='C' else 'OPEFPS',asset='EW',underlying_id=100,underlying='ESM5',unit_of_measure_qty=50,currency='USD',exchange='XCME',leg_count=0,security_type='OOF',publisher_id=1))
    w=dict(primary_expiry='2025-05-09T20:00Z',expiry_inventory=[{},dict(expiry='2025-04-25T20:00Z')],entry_date='2025-04-07',exit_date='2025-04-14')
    return pd.DataFrame(rows),w

class UniverseTests(unittest.TestCase):
    def test_fallback_locked_inventory_and_targets(self):
        d,w=fixture();r=select_entry(d,w,5000.)
        self.assertEqual(r['status'],'selected');self.assertEqual(r['long_support']['expiry'],'2025-05-16 20:00:00+00:00')
        self.assertEqual(len(r['targets']),5);self.assertLessEqual(len(r['inventory']),196)
        x=pd.DataFrame(r['inventory']);self.assertEqual(x.instrument_id.nunique(),len(x))
        self.assertTrue((x.groupby('expiration').strike_price.nunique()>=25).all())
        self.assertTrue(all(t['instrument_id'] in set(x.instrument_id) for t in r['targets']))
        self.assertTrue(x.heldout_strike.eq(x.strike_rank.mod(5).eq(0)).all())
        self.assertEqual(x.strike_rank.min(),1)
    def test_no_fallback_when_original_passes(self):
        d,w=fixture(False);r=select_entry(d,w,5000.)
        self.assertEqual(r['long_support']['expiry'],'2025-05-23 20:00:00+00:00')
    def test_primary_failure_cannot_be_repaired(self):
        d,w=fixture();d=d[~d.expiration.eq(pd.Timestamp(w['primary_expiry']))|d.strike_price.mod(100).eq(0)]
        self.assertEqual(select_entry(d,w,5000.)['reason'],'primary_grid_below_25')
    def test_later_missing_definition_does_not_reselect_entry(self):
        d,w=fixture();w.update(window_id='fixture',block='fixture',future='ESM5',future_id=100,path_days=['2025-04-07','2025-04-08'])
        anchor=dict(anchor_valid=True,anchor_mid=5000.)
        with patch.object(universe,'eligible',return_value=d):base=select_window('unused',w,anchor)
        missing=base['inventory'][0]['instrument_id']
        def definitions(out,day,*args):return d if day=='2025-04-07' else d[~d.instrument_id.eq(missing)]
        with patch.object(universe,'eligible',side_effect=definitions):changed=select_window('unused',w,anchor)
        self.assertEqual(changed['inventory'],base['inventory'])
        self.assertFalse(changed['definition_path_valid'])
        self.assertEqual(changed['daily_definition_issues'][0]['instrument_id'],missing)
    def test_bad_anchor_rejected(self):
        d,w=fixture()
        with self.assertRaises(ValueError):select_entry(d,w,float('nan'))
if __name__=='__main__':unittest.main()
