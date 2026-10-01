import importlib.util
from pathlib import Path
import tempfile,json,unittest,io
from contextlib import redirect_stdout
from unittest.mock import Mock

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("estimate",ROOT/"scripts/estimate_data_cost.py")
mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)


class CostTests(unittest.TestCase):
    def test_offline_does_not_touch_client(self):
        client=Mock()
        with redirect_stdout(io.StringIO()):
            mod.main([str(ROOT/"config/definitions_probe.json")],client=client)
        self.assertEqual(client.mock_calls,[])

    def test_metadata_only_and_totals(self):
        client=Mock(); client.metadata.get_cost.return_value=.75
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory)/"estimate.json"
            with redirect_stdout(io.StringIO()):
                mod.main([str(ROOT/"config/definitions_probe.json"),"--query","--output",str(out)],client)
            data=json.loads(out.read_text())
            self.assertEqual(data["sum_estimated_usd"],.75)
            self.assertFalse(data["downloaded"])
        self.assertEqual(len(client.mock_calls),1)
        self.assertEqual(client.mock_calls[0][0],"metadata.get_cost")

    def test_broad_quote_request_rejected(self):
        doc=json.loads((ROOT/"config/definitions_probe.json").read_text())
        doc["requests"][0]["query"]["schema"]="mbp-1"
        with self.assertRaises(ValueError): mod.validate_manifest(doc)
