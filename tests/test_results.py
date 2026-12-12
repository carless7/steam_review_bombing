"""Offline tests of radar.results.  Run: PYTHONPATH=src python -m unittest discover -s tests -v"""
import importlib.util
import tempfile
import unittest
from pathlib import Path

HAS_PANDAS = importlib.util.find_spec("pandas") is not None
if HAS_PANDAS:
    import pandas as pd
    from radar import results


@unittest.skipUnless(HAS_PANDAS, "needs pandas")
class ResultsTests(unittest.TestCase):
    def test_save_load_and_index(self):
        data = Path(tempfile.mkdtemp())
        results.save("table", pd.DataFrame({"a": [1, 2]}), data)
        results.save("named", pd.Series({"recall": 0.8}, name="value"), data)
        results.save("summary", {"recall": 0.75, "day": pd.Timestamp("2024-05-03")}, data)
        self.assertEqual(results.load("table", data).a.tolist(), [1, 2])
        self.assertEqual(results.load("named", data).set_index("Unnamed: 0").loc["recall", "value"], 0.8)
        self.assertEqual(results.load("summary", data)["recall"], 0.75)
        results.save("table", pd.DataFrame({"a": [3]}), data)                 # saved again: last one wins
        idx = results.index(data)
        self.assertEqual(sorted(idx.index), ["named", "summary", "table"])
        self.assertEqual(results.load("table", data).a.tolist(), [3])

    def test_unsupported_type(self):
        with self.assertRaises(TypeError):
            results.save("x", [1, 2, 3], Path(tempfile.mkdtemp()))


if __name__ == "__main__":
    unittest.main()
