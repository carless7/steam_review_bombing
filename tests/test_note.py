import unittest

try:
    import numpy as np
    import pandas as pd
    from radar import note
except ImportError:
    note = None


@unittest.skipUnless(note, "needs pandas")
class NoteTests(unittest.TestCase):
    def setUp(self):
        T = self.T = pd.Timestamp
        self.events = pd.DataFrame({"start_day": [T("2020-01-10"), T("2020-12-20")], "end_day": [T("2020-01-12"), T("2020-12-31")]})

    def test_tail_is_the_binomial_when_all_equal(self):
        self.assertAlmostEqual(note.upper_tail([.5] * 4, 3), 5 / 16)
        self.assertAlmostEqual(note.upper_tail([.2, .7], 0), 1)
        self.assertAlmostEqual(note.upper_tail([.2, .7], 2), .14)

    def test_clusters_chain_and_keep_the_first(self):
        d = [self.T(x) for x in ("2020-03-09", "2020-03-01", "2020-03-04", "2020-03-06")]
        self.assertEqual(note.clusters(d), [self.T("2020-03-01")])
        self.assertEqual(note.clusters([d[1], self.T("2020-03-05")]), [d[1], self.T("2020-03-05")])

    def test_calendar_rate_and_margin(self):
        r = note.against_calendar([self.T("2020-01-13"), self.T("2020-06-01"), self.T("2022-01-01")], self.events)
        self.assertEqual((r["units"], r["in a window"]), (2, 1))              # 13 Jan is the margin; 2022 is outside the list
        cover = pd.date_range("2020-01-10", "2020-12-31")
        self.assertAlmostEqual(r["expected by chance"], 2 * (4 + 13) / len(cover))

    def test_explained_looks_back_two_days_only(self):
        news = pd.DatetimeIndex(["2020-05-10"])
        days = pd.DatetimeIndex(["2020-05-09", "2020-05-10", "2020-05-12", "2020-05-13", "2020-01-11"])
        self.assertEqual(note.explained(days, note.window_days(self.events), news).tolist(), [False, True, True, False, True])

    def test_random_days_keep_their_distance(self):
        ep = pd.Series({"start": self.T("2020-06-01")})
        d = note.random_days(ep, [(self.T("2020-06-01"), self.T("2020-06-03"))], self.T("2020-05-01"), self.T("2020-07-31"),
                             np.random.default_rng(0))
        self.assertEqual((d.min(), d.max()), (self.T("2020-05-01"), self.T("2020-07-31")))
        self.assertFalse(((d > "2020-05-18") & (d < "2020-06-17")).any())
        self.assertIn(self.T("2020-05-18"), d); self.assertIn(self.T("2020-06-17"), d)

    def test_totals_keep_counts_only_and_seven_days(self):
        asked = []

        class Fake:
            def get(self, params):
                asked.append(params)
                k = 10 if params["filter_offtopic_activity"] == 0 else 4
                return {"response": {"query_summary": {"total_positive": k, "total_negative": 1},
                                     "reviews": [{"review": "secret", "author": {"steamid": "7"}}]}}
        q = pd.DataFrame({"appid": [5], "game": ["G"], "start_day": [self.T("2020-01-10")], "end_day": [self.T("2020-03-01")]})
        r = note.removed_totals(Fake(), q)
        self.assertEqual(asked[0]["date_range_end"] - asked[0]["date_range_start"] + 1, 7 * 86400)
        self.assertEqual([a["filter_offtopic_activity"] for a in asked], [0, 1])
        self.assertEqual((r.positive_0[0] - r.positive_1[0], r.negative_0[0] - r.negative_1[0]), (6, 0))
        self.assertNotIn("secret", r.to_csv())

    def test_c_adds_up_the_periods_of_a_cluster(self):
        ev = pd.DataFrame({"event": ["Autumn Sale", "Summer Sale", "Lunar New Year Sale"],
                           "start_day": [self.T("2020-11-25"), self.T("2020-06-25"), self.T("2020-01-23")],
                           "end_day": [self.T("2020-12-01"), self.T("2020-07-09"), self.T("2020-01-27")]})
        t = pd.DataFrame({"start_day": ["2020-11-25", "2020-11-26", "2020-03-01", "2020-06-26"],
                          "positive_0": [90, 10, 10, 99], "positive_1": [0] * 4, "negative_0": [10, 90, 90, 1], "negative_1": [0] * 4})
        r = note.test_c(t, ev)
        self.assertEqual((r["autumn clusters"], r["clusters in no window"]), (1, 1))       # summer belongs to neither
        self.assertAlmostEqual(r["median positive share, autumn"], .5)
        self.assertAlmostEqual(r["median positive share, no window"], .1)

    def test_d_separates_whole_marks_from_a_few_removed_reviews(self):
        t = pd.DataFrame({"appid": [1, 2], "game": ["a", "b"], "start_day": ["2020-01-10", "2020-01-10"],
                          "positive_0": [50, 900], "negative_0": [50, 100], "positive_1": [0, 890], "negative_1": [0, 90]})
        inc = pd.DataFrame({"appid": [1, 2, 3], "start_day": ["2020-01-12", "2020-01-10", "2020-05-01"], "group": "causal",
                            "source_type": ["valve", "valve", "news"], "detected": [True, False, True]})
        b = pd.DataFrame({"appid": [1, 2], "start": ["2020-01-10"] * 2, "source": ["valve"] * 2, "share_off": [.3, .3]})
        r = note.test_d(t, inc, b, .17)
        self.assertEqual((r["whole-period marks"], r["other periods"]), (1, 1))
        self.assertEqual(r["detector, whole-period marks"], {"found": 1, "of": 1})
        self.assertEqual(r["detector, other Valve periods"], {"found": 0, "of": 1})
        self.assertEqual(r["detector, news and whole-period marks"], {"found": 2, "of": 2})
        self.assertEqual(r["type of the Valve-only whole-period bursts"],
                         {"bursts": 1, "off-topic, official rule": 0, "off-topic, corrected cut": 1})

    def test_the_page_says_what_the_results_say(self):
        import json, re
        r = json.loads((note.REPO / "note" / "results.json").read_text(encoding="utf-8"))
        html = (note.REPO / "note" / "index.html").read_text(encoding="utf-8")
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.split("<script>")[0]))
        d, b = r["D. two kinds of Valve period (seen after C)"], r["B. alerts with a known cause"]
        data = note.page_data()
        self.assertIn(json.dumps(data, separators=(",", ":")).replace("<", "\\u003c"), html)
        mark = [c for c in data["cases"] if c["mark"]]
        self.assertEqual({"found": sum(c["found"] for c in mark), "of": len(mark)}, d["detector, whole-period marks"])
        self.assertEqual({"found": sum(c["found"] for c in data["cases"]), "of": len(data["cases"])}, d["detector, news and whole-period marks"])
        self.assertTrue(all(c["found"] for c in data["cases"] if not c["mark"]))
        for f in (d["detector, whole-period marks"], d["detector, news and whole-period marks"], d["detector, other Valve periods"]):
            self.assertRegex(text, rf"{f['found']} of the {f['of']}|{f['found']} of {f['of']}")
        self.assertIn(f"{b['share']:.0%}".replace("%", " %"), text)
        self.assertIn(f"{b['expected share on random days']:.0%}".replace("%", " %"), text)
        self.assertIn(f"In {d['other periods']} others", text)
        self.assertIn(f"{data['alerts'][1]} in 30 games over the whole history, and {data['alerts'][0]} of them", text)


if __name__ == "__main__":
    unittest.main()
