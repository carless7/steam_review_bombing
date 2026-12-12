"""Offline tests of radar.detect on synthetic daily series.

Run from the repository root:  PYTHONPATH=src python -m unittest discover -s tests -v
"""
import importlib.util
import unittest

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
    lam = np.where(day.dayofweek >= 5, n_mean * weekend_factor, n_mean)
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

    def test_empty_incident_list(self):
        summary, per = detect.evaluate(self.det, self.inc.iloc[0:0])
        self.assertEqual(summary["incidents"], 0)
        self.assertTrue(np.isnan(summary["recall (causal)"]))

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


if __name__ == "__main__":
    unittest.main()
