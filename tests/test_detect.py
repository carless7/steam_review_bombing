"""Offline tests of radar.detect on synthetic daily series.

Run from the repository root:  PYTHONPATH=src python -m unittest discover -s tests -v
"""
import importlib.util
import unittest
from unittest import mock

HAS_PANDAS = importlib.util.find_spec("pandas") is not None
if HAS_PANDAS:
    import numpy as np
    import pandas as pd
    from dataclasses import replace
    from radar import detect


def make(appid, days=120, n_mean=200, p_neg=0.2, weekend_factor=1.0, seed=0, start="2024-01-01"):
    """A quiet game: Poisson daily reviews, binomial negatives."""
    rng = np.random.default_rng(seed)
    day = pd.date_range(start, periods=days)
    lam = np.where(day.day_of_week >= 5, n_mean * weekend_factor, n_mean)
    n = rng.poisson(lam)
    neg = rng.binomial(n, p_neg)
    return pd.DataFrame({"appid": appid, "day": day, "n": n, "negative": neg})


def put(s, i, n, neg):
    s.loc[i, ["n", "negative"]] = (n, neg)
    return s


@unittest.skipUnless(HAS_PANDAS, "needs pandas")
class DetectorTests(unittest.TestCase):
    def test_bomb_is_flagged_and_positive_burst_is_not(self):
        s = put(put(make(1), 60, 3000, 1500), 80, 1000, 100)
        det = detect.detect(s)
        self.assertTrue(det.alert[60])
        self.assertGreater(det.z_neg[80], 3.5)           # more negatives in absolute terms...
        self.assertFalse(det.alert[80])                    # ...but a lower share: not a bomb
        self.assertEqual(int(det.alert.sum()), 1)

    def test_causal_past_scores_do_not_change_with_the_future(self):
        s = make(1)
        a = detect.detect(s)
        s2 = s.copy()
        s2.loc[61:, ["n", "negative"]] = s2.loc[61:, ["n", "negative"]] * 7 + 50
        b = detect.detect(s2)
        cols = ["z_neg", "z_tot", "z_share", "share_med", "alert", "alert_cold"]
        pd.testing.assert_frame_equal(a.loc[:60, cols], b.loc[:60, cols])

    def test_day_of_week_term_removes_weekend_alerts(self):
        s = make(1, weekend_factor=3.0, seed=3)
        self.assertEqual(int(detect.detect(s).alert.sum()), 0)
        self.assertGreater(int(detect.detect(s, replace(detect.PRIMARY, weekday=False)).alert.sum()), 3)

    def test_store_wide_jump_is_discounted(self):
        games = [make(a, seed=a) for a in (1, 2, 3)]
        for g in games:
            put(g, 60, g.n[60] * 5, g.negative[60] * 6)
        put(games[0], 70, 3000, 1500)                     # a bomb on one game only
        s = pd.concat(games, ignore_index=True)
        det = detect.detect(s).set_index(["appid", "day"])
        d60, d70 = pd.Timestamp("2024-01-01") + pd.Timedelta(days=60), pd.Timestamp("2024-01-01") + pd.Timedelta(days=70)
        for a in (1, 2, 3):
            self.assertTrue(det.loc[(a, d60), "raw_alert"])
            self.assertTrue(det.loc[(a, d60), "storewide"])
            self.assertFalse(det.loc[(a, d60), "alert"])
        self.assertTrue(det.loc[(1, d70), "alert"])
        off = detect.detect(s, replace(detect.PRIMARY, storewide=False)).set_index(["appid", "day"])
        self.assertTrue(all(off.loc[(a, d60), "alert"] for a in (1, 2, 3)))

    def test_small_games_need_20_negatives(self):
        s = put(make(1, n_mean=20, p_neg=0.1), 60, 40, 15)
        det = detect.detect(s)
        self.assertGreater(det.z_neg[60], 3.5)
        self.assertFalse(det.alert[60])

    def test_cold_start_rule_at_launch(self):
        s = make(1)
        s.loc[:9, ["n", "negative"]] = (500, 300)
        det = detect.detect(s)
        self.assertTrue(det.alert_cold[:10].all())
        self.assertTrue(det.z_neg[:21].isna().all())       # fewer than 21 baseline days: no z
        self.assertFalse(det.alert[:21].any())

    def test_gaps_use_calendar_days(self):
        s = put(make(1, days=200), 170, 3000, 1500)
        gapped = s.drop(index=range(60, 120))                      # crawled in two windows
        det = detect.detect(gapped).set_index("day")
        alone = detect.detect(s.loc[120:].reset_index(drop=True)).set_index("day")
        self.assertEqual(len(det), 140)                             # only observed days come back
        self.assertTrue(det.z_neg.loc[s.day[120]:s.day[140]].isna().all())   # < 21 days of data after the gap
        pd.testing.assert_series_equal(det.z_neg.loc[s.day[120]:], alone.z_neg)   # nothing from before the gap
        self.assertTrue(det.alert.loc[s.day[170]])

    def test_iqr_and_share_rules_run(self):
        s = put(make(1), 60, 3000, 1500)
        for rule in ("iqr", "share"):
            self.assertTrue(detect.detect(s, replace(detect.PRIMARY, rule=rule)).alert[60], rule)

    def test_episodes_merge_consecutive_days(self):
        det = detect.detect(make(1))
        det["alert"] = False
        det.loc[[30, 31, 32, 40], "alert"] = True
        eps = detect.episodes(det)
        self.assertEqual(eps.days.tolist(), [3, 1])
        self.assertEqual(eps.episode_id.iloc[0], "1_20240131")


HAS_SKLEARN = importlib.util.find_spec("sklearn") is not None


@unittest.skipUnless(HAS_PANDAS and HAS_SKLEARN, "needs pandas and scikit-learn")
class IsolationForestTests(unittest.TestCase):
    def test_daily_features(self):
        rows = [  # appid, day, language, voted_up, minutes at review, num_reviews, text
            (1, "2024-01-01", "english", False, 30, 1, "This game is  BROKEN"),
            (1, "2024-01-01", "english", False, 120, 3, "this game is broken"),
            (1, "2024-01-01", "english", True, 300, 5, "fun"),
            (1, "2024-01-01", "english", True, 600, 7, "great co-op"),
            (1, "2024-01-02", "english", False, 90, 2, "no"),
            (1, "2024-01-02", "russian", True, 90, 4, "хорошо"),
            (1, "2024-01-03", "russian", True, 90, 4, "хорошо"),
            (1, "2024-01-03", "english", True, 90, 4, "ok"),
        ]
        rv = pd.DataFrame(rows, columns=["appid", "sample_day", "language", "voted_up", "playtime_at_review",
                                         "num_reviews", "review_clean"])
        f = detect.daily_features(rv).set_index("day")
        self.assertEqual(f.share_under_1h.iloc[0], 0.25)
        self.assertEqual(f.share_dup_neg.tolist(), [1.0, 0.0, 0.0])          # "no" is too short to count
        self.assertTrue(np.isnan(f.share_new_lang.iloc[0]))                 # no baseline on the first day
        self.assertEqual(f.share_new_lang.iloc[1], 0.5)                     # Russian was absent before
        self.assertEqual(f.share_new_lang.iloc[2], 0.0)                     # 1 of 6 before: no longer rare
        self.assertEqual(f.median_reviews.iloc[0], 4.0)

    def features(self, det, seed=0):
        rng = np.random.default_rng(seed)
        f = det[["appid", "day"]].copy()
        f["share_under_1h"] = rng.normal(0.05, 0.01, len(f))
        f["share_new_lang"] = rng.normal(0.02, 0.005, len(f))
        f["share_dup_neg"] = rng.normal(0.01, 0.003, len(f))
        f["median_reviews"] = rng.normal(10, 1, len(f))
        return f

    def test_iforest_flags_an_unusual_day_causally(self):
        s = put(make(1, days=200), 150, 1000, 500)
        det = detect.detect(s)
        f = self.features(det)
        f.loc[150, ["share_under_1h", "share_new_lang", "share_dup_neg"]] = (0.9, 0.7, 0.8)
        a = detect.iforest_alerts(det, f)
        self.assertTrue(a.alert_iforest[150])
        self.assertFalse(a.alert_iforest[:30].any())                         # no model before 30 days of history
        f2 = f.copy()
        f2.loc[161:, "share_under_1h"] = 0.99
        b = detect.iforest_alerts(det, f2)
        pd.testing.assert_series_equal(a.alert_iforest[:161], b.alert_iforest[:161])
        f3 = f.assign(median_reviews=f.median_reviews.to_numpy()[::-1] * 7)   # the causal Forest never reads num_reviews
        c, d = (detect.iforest_alerts(det, x, columns=detect.IFOREST_CAUSAL) for x in (f, f3))
        pd.testing.assert_series_equal(c.iforest_score, d.iforest_score)
        self.assertTrue(c.alert_iforest[150])


@unittest.skipUnless(HAS_PANDAS, "needs pandas")
class EvaluationTests(unittest.TestCase):
    def setUp(self):
        s = put(make(1), 60, 3000, 1500)
        s.loc[:9, ["n", "negative"]] = (500, 300)
        self.det = detect.detect(s)
        d = lambda i: pd.Timestamp("2024-01-01") + pd.Timedelta(days=i)
        self.inc = pd.DataFrame([
            {"incident_id": "bomb", "appid": 1, "start_day": d(61), "end_day": d(63), "launch": False, "topic_type": "off_topic"},
            {"incident_id": "missed", "appid": 1, "start_day": d(90), "end_day": d(92), "launch": False, "topic_type": "on_topic"},
            {"incident_id": "launch", "appid": 1, "start_day": d(0), "end_day": d(5), "launch": True, "topic_type": "on_topic"},
            {"incident_id": "other game", "appid": 9, "start_day": d(50), "end_day": d(52), "launch": False, "topic_type": "off_topic"},
        ])

    def test_iforest_comparison(self):
        def run(det, features, columns, seed=42, **_):              # seed 42 finds the bomb with all features only
            return det.assign(alert_iforest=det.alert & (len(columns) == 6 if seed == 42 else seed == 1))
        with mock.patch.object(detect, "iforest_alerts", run):
            t = detect.iforest_comparison(self.det, None, self.inc.assign(source_type="news"), seeds=(i for i in (1, 2)))
            with self.assertRaises(ValueError):
                detect.iforest_comparison(self.det, None, self.inc, seeds=[])
        self.assertEqual(t["detected (causal)"].tolist(), [1, 0])
        self.assertEqual(t[["fewest detected over the seeds", "most detected over the seeds"]].values.tolist(), [[0, 1], [0, 1]])

    def test_evaluate(self):
        summary, per = detect.evaluate(self.det, self.inc)
        per = per.set_index("incident_id")
        self.assertTrue(per.loc["bomb", "detected"])
        self.assertEqual(per.loc["bomb", "delay_days"], -1)          # alert the day before the dated start
        self.assertFalse(per.loc["missed", "detected"])
        self.assertEqual(per.loc["launch", "group"], "cold start")
        self.assertTrue(per.loc["launch", "detected"])
        self.assertEqual(per.loc["other game", "group"], "no data")
        self.assertEqual((summary["causal incidents"], summary["detected (causal)"]), (2, 1))
        self.assertEqual(summary["recall (causal)"], 0.5)
        self.assertEqual(summary["no data"], 1)
        lo, hi = summary["recall (causal) 95% CI"]
        self.assertTrue(0 < lo < 0.5 < hi < 1)

    def test_recall_per_game(self):
        per = pd.DataFrame({"appid": [1, 1, 1, 1, 2, 3], "group": ["causal"] * 5 + ["no data"],
                            "detected": [True, True, True, True, False, np.nan]})
        summary, by = detect.game_recall(per)
        self.assertEqual(by.recall.to_dict(), {1: 1.0, 2: 0.0})        # game 3 has no causal incident
        self.assertEqual(float(per.detected[:5].astype(bool).mean()), 0.8)   # overall: one game dominates
        self.assertEqual(summary["recall, mean over games"], 0.5)
        self.assertEqual(summary["largest game's share of causal incidents"], 0.8)
        lo, hi = summary["recall, mean over games 95% CI"]
        self.assertTrue(0 <= lo <= 0.5 <= hi <= 1)
        self.assertEqual(detect.game_recall(per)[0], summary)            # fixed seed: same interval
        self.assertEqual(summary["games (causal)"], 2)
        s2, _ = detect.evaluate(self.det, self.inc)
        self.assertEqual((s2["games (causal)"], s2["recall, mean over games"]), (1, 0.5))

    def test_empty_incident_list(self):
        summary, per = detect.evaluate(self.det, self.inc.iloc[0:0])
        self.assertEqual(summary["incidents"], 0)
        self.assertTrue(np.isnan(summary["recall (causal)"]))
        self.assertTrue(np.isnan(summary["recall, mean over games"]))

    def test_precision_sampling_and_estimate(self):
        start = pd.Timestamp("2020-01-01")
        eps = pd.DataFrame({"episode_id": [f"e{i}" for i in range(200)], "appid": 1,
                            "start": [start + pd.Timedelta(days=5 * i) for i in range(200)]})
        eps["end"] = eps.start
        inc = pd.DataFrame([{"appid": 1, "start_day": start + pd.Timedelta(days=500),
                             "end_day": start + pd.Timedelta(days=502)}])
        s = detect.precision_sample(eps, inc)
        self.assertEqual(int((s.stratum == "incident").sum()), 1)
        self.assertEqual(int((s.stratum == "near").sum()), 12)
        self.assertEqual(int((s.check & (s.stratum == "far")).sum()), 100)
        self.assertFalse(s.check[s.stratum == "incident"].any())
        self.assertTrue(s.equals(detect.precision_sample(eps, inc)))   # same seed, same sample
        s["verdict"] = np.where(s.check, "explained", None)
        p = detect.precision(s)
        self.assertAlmostEqual(p["precision_bomb"], 1 / 200)
        self.assertAlmostEqual(p["precision_event"], 1.0)
        lo, _ = p["precision_event 95% CI"]
        self.assertLess(lo, detect.wilson(200, 200)[0])          # 113 judged, not 200: a wider interval

    def test_precision_per_day(self):
        sheet = pd.DataFrame({"stratum": ["incident", "near", "near"], "check": [False, True, True],
                              "days": [4, 1, 5], "verdict": [None, "explained", "unexplained"]})
        p = detect.precision(sheet)
        self.assertAlmostEqual(p["precision_bomb"], 1 / 3)
        self.assertAlmostEqual(p["precision_bomb (days)"], 4 / 10)
        self.assertAlmostEqual(p["precision_event (days)"], 5 / 10)
        self.assertEqual(p["alert days"], 10)


@unittest.skipUnless(HAS_PANDAS, "needs pandas")
class IncidentListTests(unittest.TestCase):
    """labels/incidents.csv is the pre-registered ground truth: a malformed row must not reach the freeze."""
    ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]

    def write(self, rows):
        import tempfile
        path = __import__("pathlib").Path(tempfile.mkdtemp()) / "incidents.csv"
        pd.DataFrame(rows, columns=detect.INCIDENT_COLUMNS).to_csv(path, index=False)
        return path

    def good(self, **kw):
        return {"incident_id": "hd2_psn_2024", "appid": 553850, "game": "Helldivers 2", "start_day": "2024-05-03",
                "end_day": "2024-05-06", "topic_type": "off_topic", "cause": "PSN", "launch": "false",
                "source_type": "news", "source_url": "kotaku.com/x", "notes": ""} | kw

    def test_committed_incident_list_is_valid(self):
        problems = detect.check_incidents(self.ROOT / "labels" / "incidents.csv")
        self.assertEqual(problems, [], "fix labels/incidents.csv (rules in labels/README.md)")

    def test_frozen_list_is_not_empty(self):
        from radar.config import INCIDENTS_FROZEN
        if INCIDENTS_FROZEN:
            self.assertGreater(len(detect.load_incidents(self.ROOT / "labels" / "incidents.csv")), 0,
                               "INCIDENTS_FROZEN is True but labels/incidents.csv has no rows")

    def test_bad_rows_are_reported(self):
        path = self.write([self.good(), self.good(topic_type="bomb", source_url="", end_day="2024-05-01")])
        problems = " | ".join(detect.check_incidents(path))
        for text in ("topic_type", "source_url is required", "end_day before start_day", "duplicated"):
            self.assertIn(text, problems)

    def test_launch_flag_follows_the_first_review(self):
        series = make(553850, start="2024-02-08")
        path = self.write([self.good(), self.good(incident_id="hd2_launch", start_day="2024-02-10", launch="false")])
        self.assertEqual(len(detect.check_incidents(path, series)), 1)

    def test_valve_rows_name_overlaps(self):
        inc = detect.load_incidents(self.write([self.good()]))
        periods = pd.DataFrame([{"appid": 553850, "game": "Helldivers 2", "start_day": "2024-05-04", "end_day": "2024-05-05",
                                 "removed": 900}, {"appid": 553850, "game": "Helldivers 2",
                                                   "start_day": "2025-01-01", "end_day": "2025-01-03", "removed": 150}])
        rows = detect.valve_incident_rows(periods, inc)
        self.assertIn("overlaps hd2_psn_2024", rows.notes[0])
        self.assertNotIn("overlaps", rows.notes[1])
        self.assertEqual(detect.check_incidents(self.write(rows.to_dict("records"))), [])

    def test_valve_rows_follow_d15(self):
        autumn = [{"event": "Autumn Sale 2023", "start": pd.Timestamp("2023-11-21").date(),
                   "end": pd.Timestamp("2023-11-28").date(), "source_url": "x"}]
        periods = pd.DataFrame([{"appid": a, "game": g, "start_day": s, "end_day": e, "removed": 300}
                                for a, g, s, e in [(578080, "PUBG", "2023-11-21", "2026-12-11"),
                                                   (381210, "DbD", "2023-11-22", "2023-11-28"),
                                                   (236390, "War Thunder", "2023-11-23", "2023-11-27"),
                                                   (553850, "Helldivers 2", "2025-01-01", "2025-03-01")]])
        marked = detect.valve_marked(periods, autumn)
        self.assertEqual(marked.store_wide.tolist(), [True, True, True, False])
        rows = detect.valve_incident_rows(periods, detect.load_incidents(self.write([self.good()])), autumn)
        self.assertEqual(rows.incident_id.tolist(), ["valve_553850_20250101"])
        self.assertEqual(rows.end_day[0], "2025-01-30")
        self.assertIn("first 30 days of 2025-01-01 .. 2025-03-01 (D15)", rows.notes[0])
        self.assertEqual(detect.check_incidents(self.write(rows.to_dict("records"))), [])


@unittest.skipUnless(HAS_PANDAS, "needs pandas")
class SurgeTests(unittest.TestCase):
    def test_only_an_off_topic_negative_wave_is_a_bomb(self):
        days = pd.date_range("2024-03-01", periods=9)
        det = pd.DataFrame({"appid": 1, "day": days, "n": 500, "negative": 50, "z_neg": 0.0,
                            "z_tot": [9, 0, 9, 0, 0, 0, 9, 0, 9.0], "alert": [True, False, True, False, True, False, False, False, False]})
        s = detect.surges(det)
        self.assertEqual(int(s.alert.sum()), 5)                          # two surges without negatives, and a wave without volume
        at = lambda i: {"appid": 1, "start": days[i], "end": days[i], "reviews": 100}
        readings = pd.DataFrame([at(0) | {"low": .6, "high": .9}, at(2) | {"low": .0, "high": .2}, at(6) | {"low": .6, "high": .9}])
        events = [{"start": "2024-03-10", "end": "2024-03-12"}]
        self.assertEqual(detect.surge_kinds(s, readings, events).kind.tolist(),
                         [detect.BOMB, detect.ABOUT_GAME, detect.UNDECIDED, detect.UNCONFIRMED, detect.STEAM_EVENT])

    def test_chance_grows_with_the_alerts(self):
        det = pd.DataFrame({"appid": 1, "day": pd.date_range("2024-01-01", periods=30), "alert": False})
        inc = pd.DataFrame({"appid": [1], "group": ["causal"]})
        self.assertEqual(detect.chance_hits(det, inc), 0)
        self.assertEqual(detect.chance_hits(det.assign(alert=True), inc), 1)


@unittest.skipUnless(HAS_PANDAS, "needs pandas")
class ShareAtStartTests(unittest.TestCase):
    def test_positive_flood_is_marked_and_negative_wave_is_not(self):
        days = pd.to_datetime(["2024-01-01", "2024-01-02"])
        alerts = pd.DataFrame({"appid": [1, 1, 2, 2], "day": list(days) * 2, "share_neg": [.1, .2, .1, .6], "share_med": .3})
        inc = pd.DataFrame({"incident_id": ["flood", "wave"], "appid": [1, 2], "start_day": days[0], "source_type": "valve",
                            "group": "causal", "detected": [False, True]})
        self.assertEqual(detect.share_at_start(alerts, inc)["share not above baseline"].tolist(), [True, False])


if __name__ == "__main__":
    unittest.main()
