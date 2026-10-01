import importlib.util
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import contextlib
import io
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('pilot', ROOT/'scripts/download_pilot.py')
pilot = importlib.util.module_from_spec(spec); spec.loader.exec_module(pilot)

class PilotChecks(unittest.TestCase):
    def test_budget_reuse_and_request_identity(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            calls=[]
            def write(**q):
                calls.append(q); Path(q['path']).write_bytes(b'mock DBN fixture')
            client=SimpleNamespace(metadata=SimpleNamespace(get_cost=lambda **q: .6),
                                   timeseries=SimpleNamespace(get_range=write))
            root=Path(folder)
            a=pilot.Acquisition(client,root,1)
            a.get('future',pilot.query([17077]))
            with self.assertRaises(ValueError):
                a.get('options',pilot.query([123]))
            self.assertEqual(len(calls),1)
            fresh=pilot.Acquisition(client,root,1)
            fresh.get('future',pilot.query([17077]))
            self.assertEqual(len(calls),1)
            with self.assertRaises(ValueError):
                fresh.get('future',pilot.query([999]))

    def test_interrupted_acquisition_blocks_retry(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            calls=[]
            def fail(**q):
                calls.append(q); raise RuntimeError('simulated interruption')
            client=SimpleNamespace(metadata=SimpleNamespace(get_cost=lambda **q:.1),
                                   timeseries=SimpleNamespace(get_range=fail))
            a=pilot.Acquisition(client,Path(folder),1)
            with self.assertRaises(RuntimeError): a.get('future',pilot.query([17077]))
            with self.assertRaises(ValueError): a.get('future',pilot.query([17077]))
            self.assertEqual(len(calls),1)

    def test_anchor_uses_only_prior_data_and_rejects_invalid_latest(self):
        times=pd.to_datetime(['2024-01-02T20:29:59Z','2024-01-02T20:30:01Z'])
        frame=pd.DataFrame(dict(flags=[128,128],instrument_id=[17077,17077],
            publisher_id=[1,1],bid_px_00=[4750,9990],ask_px_00=[4750.25,9990.25],
            bid_sz_00=[5,5],ask_sz_00=[5,5]),index=times)
        self.assertEqual(pilot.select_anchor(frame)[0],4750.125)
        frame.loc[times[0],'ask_sz_00']=0
        with self.assertRaises(ValueError): pilot.select_anchor(frame)

    def test_real_definitions_selection_and_terms(self):
        defs=pd.read_csv(ROOT/'config/pilot_contract_candidates.csv.gz',low_memory=False)
        selected=pilot.choose_contracts(defs,4750)
        self.assertEqual(len(selected),126)
        self.assertEqual(selected.groupby('expiration').size().tolist(),[42,42,42])
        self.assertTrue(selected.instrument_id.is_unique)
        self.assertTrue(selected.groupby(['expiration','strike_price']).instrument_class.nunique().eq(2).all())
        bad=defs.copy(); bad.loc[0,'underlying_id']=999
        with self.assertRaises(ValueError): pilot.choose_contracts(bad,4750)
        bad=defs.copy(); bad.loc[0,'ts_recv']='2024-01-02T20:31:00Z'
        with self.assertRaises(ValueError): pilot.choose_contracts(bad,4750)

if __name__=='__main__': unittest.main()
