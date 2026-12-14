"""The labelling web UI: saves into the sheet, refuses values outside the scheme, one secret link per sheet."""
import importlib.util
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HAS_DEPS = all(importlib.util.find_spec(m) is not None for m in ("pandas", "requests"))
if HAS_DEPS:
    import pandas as pd
    from radar import label_ui, labels


@unittest.skipUnless(HAS_DEPS, "needs pandas and requests")
class LabelUiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        sample = pd.DataFrame({"review_id": [11, 12], "appid": 553850, "language": "english",
                               "review_clean": ["fps drops", "PSN"], "stratum": "random", "double": [True, False]})
        self.a, self.b = d / "sheet_a.csv", d / "sheet_b.csv"
        labels.write_sheet(sample, self.a, "matias")
        labels.write_sheet(sample, self.b, "oriol", only_double=True)
        sheets = {t: label_ui.Sheet(p) for t, p in label_ui.tokens_for([self.a, self.b]).items()}
        self.tok = {s.path.name: t for t, s in sheets.items()}
        self.srv = label_ui.ThreadingHTTPServer(("127.0.0.1", 0), label_ui.make_handler(sheets))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def call(self, path, body=None, ctype="application/json"):
        req = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": ctype})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def test_label_is_saved_into_the_sheet_and_read_back(self):
        t = self.tok["sheet_a.csv"]
        self.assertEqual(self.call(f"/{t}/api/label", {"i": 1, "about_game": "no", "topic": "account_drm",
                                                         "translated": "no", "notes": "a\nb"})[0], 200)
        got = labels.read_labels([self.a])
        self.assertEqual((got.review_id.tolist(), got.about_game.tolist(), got.topic.tolist()),
                         ([12], [False], ["account_drm"]))
        rows = json.loads(self.call(f"/{t}/api/rows")[1])
        self.assertEqual((len(rows), rows[1]["topic"], rows[1]["notes"]), (2, "account_drm", "a b"))

    def test_refuses_values_outside_the_scheme_and_foreign_requests(self):
        t = self.tok["sheet_a.csv"]
        self.assertEqual(self.call(f"/{t}/api/label", {"i": 0, "about_game": "no", "topic": "graphics"})[0], 400)
        self.assertEqual(self.call(f"/{t}/api/label", {"i": 0, "about_game": "no", "topic": "bugs"},
                                   ctype="text/plain")[0], 400)              # a cross-site form post cannot send JSON
        self.assertEqual(self.call("/wrongtoken/api/rows")[0], 404)
        self.assertEqual(self.call("/")[0], 404)                             # no index of the sheets
        self.assertEqual(len(labels.read_labels([self.a])), 0)

    def test_each_link_sees_only_its_sheet_and_tokens_persist(self):
        rows_b = json.loads(self.call(f"/{self.tok['sheet_b.csv']}/api/rows")[1])
        self.assertEqual([r["review_id"] for r in rows_b], ["11"])          # Oriol's sheet: only the double row
        again = label_ui.tokens_for([self.a, self.b])
        self.assertEqual({p.name: t for t, p in again.items()}, self.tok)   # same links after a restart


if __name__ == "__main__":
    unittest.main()
