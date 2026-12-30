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
        html = (note.REPO / "note" / "site" / "index.html").read_text(encoding="utf-8")
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.split("<script>")[0]))
        d, b = r["D. two kinds of Valve period (seen after C)"], r["B. alerts with a known cause"]
        data = note.page_data()
        self.assertIn(json.dumps(data, separators=(",", ":")).replace("<", "\\u003c"), html)
        mark = [c for c in data["cases"] if c["mark"]]
        self.assertEqual({"found": sum(c["found"] for c in mark), "of": len(mark)}, d["detector, whole-period marks"])
        self.assertEqual({"found": sum(c["found"] for c in data["cases"]), "of": len(data["cases"])}, d["detector, news and whole-period marks"])
        self.assertTrue(all(c["found"] for c in data["cases"] if not c["mark"]))
        for f in (d["detector, whole-period marks"], d["detector, news and whole-period marks"]):
            self.assertIn(f"{f['found']} of {f['of']}", text)
        self.assertIn(f"In {d['whole-period marks']} periods it removes most or all reviews. In {d['other periods']} others", text)
        self.assertIn(f"{d['largest share removed in them']:.0%}".replace("%", " %") + " at most", text)
        self.assertIn(f"{data['alerts'][1]} alerts in 30 games over the whole history, and {data['alerts'][0]} of them", text)
        o = d["detector, other Valve periods"]
        self.assertIn(f"{o['found']} of the {o['of']} it could judge", text)
        for x in (b["share"], b["expected share on random days"]):
            self.assertIn(f"{x:.0%}".replace("%", " %"), text)
        self.assertEqual([k["gone"] for k in data["kept"]], [0, 0, 0])
        for k, v in data["replay"].items():                      # the page recomputes the alarm on the noisy counts: same days
            self.assertEqual(self.alarms(v), v["alert"], k)
        res = lambda f: json.loads((note.REPO / "results" / f).read_text(encoding="utf-8"))
        c, wave, wide = res("onoff_agreement_corrected.json"), data["waves"], res("onoff_agreement.json")
        self.assertEqual((len(wave), sum(w["off"] == (w["share"] >= .5) for w in wave), sum(w["off"] == (w["share"] >= data["cut"]) for w in wave)),
                         (24, 16, 24))
        self.assertEqual([round(24 * x) for x in c["agreement, news bursts 95% range (cut only)"]], [20, 24])
        self.assertAlmostEqual(min(w["share"] for w in wave if w["off"]) - data["cut"], .005, places=3)
        self.assertIn(f"about {c['cut']:.0%}".replace("%", " %"), text)
        self.assertIn(f"right in {wide['agreement']:.0%} of {wide['bursts']} waves".replace("%", " %"), text)
        psn = next(w for w in wave if w["game"] == "Helldivers 2" and w["off"])
        self.assertIn(f"{psn['share']:.0%}".replace("%", " %") + "of the bad reviews in wave A", text)
        t = d["type of the Valve-only whole-period bursts"]
        self.assertIn(f"Of the {t['bursts']} periods that only the filter marks almost whole, the line at 17 % agrees in {t['off-topic, corrected cut']}", text)
        self.assertIn(f"It read {data['read']:,} bad reviews", text)
        table = lambda f: pd.read_csv(note.REPO / "results" / f)
        m = table("labels_about_game_confusion.csv").set_index(["method", "hand label"]).loc[("decision model", "no")]
        self.assertIn(f"Of {m.sum()} labelled reviews that were not about the game, it found {m['model no']}. The other {m['model yes']}", text)
        q = table("rag_hit_at_k.csv").query("method == 'hybrid' and k == 5").iloc[0]
        self.assertIn(f"in {q['hit@k'] * q.questions:.0f} of {q.questions} questions", text)
        f = table("detection_sensitivity.csv").set_index("variant")["detected (causal)"]
        five = table("detection_iforest_causal.csv")
        self.assertIn(f"caught {f['Isolation Forest (reviewer features)']} of 52 periods, against {f['primary (robust z > 3.5)']}", text)
        self.assertIn(37, five["detected (causal)"].tolist())
        v = table("vote_comparison.csv").query("model == 'gradient boosting'").set_index("features").test_auc
        self.assertEqual((round(v["legal + leaky"], 2), round(v["legal"], 2)), (.92, .80))
        h = table("incident_profiles_by_type.csv").set_index("measure")
        self.assertEqual([round(x) for x in h.loc["hours_during", ["off-topic (news)", "on-topic (news)"]]], [39, 257])
        self.assertEqual(round(100 * h.loc["under_1h_during", "off-topic (news)"]), 4)
        w = table("labels_topic_metrics_first_pass.csv").query("subset == 'all'").set_index("method").macro_f1
        self.assertIn(f"the reader scores {w['decision model']:.2f} and the keywords {w['keywords']:.2f}", text)

    def alarms(self, wave):
        """The rule of the page's script (`judge`), on the days it shows."""
        first, out = self.T(wave["from"]), []
        for i in range(28, len(wave["days"])):
            pos, neg = np.array(wave["days"][i - 28:i + 1]).T
            dow = np.array([(first + (i - 28 + j) * note.DAY).dayofweek for j in range(29)])
            y = np.log1p(neg)
            week = {k: np.median(y[:28][dow[:28] == k]) - np.median(y[:28]) for k in range(7)}
            r = y - [week[k] for k in dow]
            mad = max(np.median(abs(r[:28] - np.median(r[:28]))), .1)
            share = neg / (pos + neg)
            out.append(int(.6745 * (r[28] - np.median(r[:28])) / mad > 3.5 and share[28] > np.median(share[:28]) and neg[28] >= 20))
        return out


if __name__ == "__main__":
    unittest.main()
