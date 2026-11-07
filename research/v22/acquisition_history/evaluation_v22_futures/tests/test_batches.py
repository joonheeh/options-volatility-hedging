import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from batches import partition,verify_partition
from definitions_reader import Halt,now

class BatchTests(unittest.TestCase):
    def parent(self):return dict(label='fixture',query=dict(dataset='GLBX.MDP3',schema='mbp-1',stype_in='instrument_id',symbols=[str(x) for x in range(1,9)],start='2025-05-02T19:20:00Z',end='2025-05-02T20:00:00Z'))
    def test_exact_partition_and_actual_leaf_costs(self):
        p=self.parent();calls=[]
        def estimate(key,q):
            calls.append(key);return dict(billable_bytes=len(q['symbols'])*100,estimated_usd=1+len(q['symbols'])*.1,time_utc=now())
        leaves=partition(p,estimate,250)
        self.assertEqual(len(leaves),4);self.assertEqual(len(calls),7)
        self.assertAlmostEqual(sum(x['estimated_usd'] for x in leaves),4.8)
        self.assertNotEqual(sum(x['estimated_usd'] for x in leaves),1.8)
        self.assertEqual([i for x in leaves for i in x['query']['symbols']],p['query']['symbols'])
        self.assertTrue(all(x['query']['start']==p['query']['start'] and x['query']['end']==p['query']['end'] for x in leaves))
    def test_duplicate_missing_or_changed_interval_rejected(self):
        p=self.parent();leaves=partition(p,lambda k,q:dict(billable_bytes=1,estimated_usd=1,time_utc=now()),10)
        with self.assertRaises(Halt):verify_partition(p,leaves+leaves,10)
        leaves[0]['query']['symbols']=leaves[0]['query']['symbols'][:-1]
        with self.assertRaises(Halt):verify_partition(p,leaves,10)
    def test_single_instrument_oversize_stops(self):
        p=self.parent();p['query']['symbols']=['1']
        with self.assertRaises(Halt):partition(p,lambda k,q:dict(billable_bytes=1000,estimated_usd=1,time_utc=now()),10)
    def test_mid_tree_interruption_reuses_cached_nodes(self):
        p=self.parent();cache={};calls=[];fail=[True]
        def estimate(k,q):
            if k in cache:return cache[k]
            calls.append(k)
            if k.endswith('r1') and fail[0]:fail[0]=False;raise KeyboardInterrupt()
            cache[k]=dict(billable_bytes=len(q['symbols'])*100,estimated_usd=1,time_utc=now());return cache[k]
        with self.assertRaises(KeyboardInterrupt):partition(p,estimate,450)
        leaves=partition(p,estimate,450);self.assertEqual(len(leaves),2)
        self.assertEqual(calls.count('fixture__r0'),1);self.assertEqual(calls.count('fixture__r'),1)
if __name__=='__main__':unittest.main()
