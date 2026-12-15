"""Offline tests of radar.privacy on synthetic data.

Run from the repository root:  PYTHONPATH=src python -m unittest discover -s tests -v
"""
import importlib.util
import unittest

HAS_DEPS = all(importlib.util.find_spec(m) is not None for m in ("pandas", "numpy"))
if HAS_DEPS:
    import numpy as np
    import pandas as pd
    from radar import privacy

HD2, OW2 = 553850, 2357570


def series(appid, days=120, n_mean=5000, p_neg=0.2, seed=0):
    rng = np.random.default_rng(seed)
    n = rng.poisson(n_mean, days)
    return pd.DataFrame({"appid": appid, "day": pd.date_range("2024-01-01", periods=days), "n": n,
                         "negative": rng.binomial(n, p_neg)})


def reviews(rows):
    """rows: list of (appid, created, language, minutes at review, num_reviews, author)."""
    return pd.DataFrame([{"appid": a, "created": pd.Timestamp(c, tz="UTC"), "language": l, "voted_up": True,
                          "playtime_at_review": m, "num_reviews": k, "playtime_forever": m + 10,
                          "steam_purchase": True, "received_for_free": False, "author_pid": u,
                          "review_id": i, "review_clean": "text"}
                         for i, (a, c, l, m, k, u) in enumerate(rows)])


@unittest.skipUnless(HAS_DEPS, "needs pandas and numpy")
class DPTests(unittest.TestCase):
    def test_laplace_scale(self):
        x = privacy.laplace_noise(200_000, 0.5, np.random.default_rng(0))
        self.assertAlmostEqual(x.std(), np.sqrt(2) / 0.5, delta=0.03 * np.sqrt(2) / 0.5)
        self.assertAlmostEqual(x.mean(), 0, delta=0.03)
        y = privacy.laplace_noise(200_000, 0.3, np.random.default_rng(1))
        self.assertAlmostEqual(y.std(), np.sqrt(2) / 0.3, delta=0.03 * np.sqrt(2) / 0.3)

    def test_post_processing_invariants(self):
        s = pd.concat([series(HD2, n_mean=3), series(OW2, seed=1)], ignore_index=True)
        dp = privacy.dp_daily_counts(s, seed=42)
        self.assertTrue((dp.n_dp >= 0).all() and (dp.negative_dp >= 0).all())
        self.assertTrue((dp.negative_dp <= dp.n_dp).all())
        self.assertEqual(dp.n_dp.dtype.kind, "i")
        pd.testing.assert_frame_equal(dp, privacy.dp_daily_counts(s, seed=42))   # same seed, same draw (tests only)
        self.assertFalse(dp.n_dp.equals(privacy.dp_daily_counts(s, seed=7).n_dp))
        # the release itself is unseeded: the code in a public repo must not replay its noise
        self.assertFalse(privacy.dp_daily_counts(s).n_dp.equals(privacy.dp_daily_counts(s).n_dp))

    def test_topic_counts_release_every_cell(self):
        lab = pd.DataFrame({"review_id": [1, 2, 2, 3], "appid": HD2, "topic": ["servers", "servers", "servers", "bugs"],
                            "day": pd.to_datetime(["2024-05-04", "2024-05-04", "2024-05-04", "2024-05-05"])})
        out = privacy.dp_topic_counts(lab, seed=0)
        self.assertEqual(len(out), 2 * 8)                                  # every topic of every day, zeros too
        exact = out.set_index(["day", "topic"])["count"]
        self.assertEqual(exact[(pd.Timestamp("2024-05-04"), "servers")], 2)   # review 2 counted once
        self.assertEqual(int(exact.sum()), 3)
        self.assertTrue((out.count_dp >= 0).all())

    def test_public_file_has_no_exact_counts(self):
        pub = privacy.public_counts(privacy.dp_daily_counts(series(HD2)))
        self.assertEqual(list(pub.columns), ["appid", "game", "day", "n_dp", "negative_dp"])

    def test_budget_covers_only_the_daily_counts(self):
        b = privacy.budget_table(series(HD2, days=60))
        self.assertTrue(np.allclose(b["ε daily counts"], 0.8))
        self.assertEqual(b.days.sum(), 60)

    def test_information_loss(self):
        dp = pd.DataFrame({"n": [200, 50, 0], "n_dp": [210, 40, 3], "negative": [20, 0, 0], "negative_dp": [22, 1, 0]})
        table, target = privacy.information_loss(dp)
        self.assertEqual(target["days with > 100 reviews"], 1)
        self.assertAlmostEqual(target["mean relative error on them"], 0.05)
        self.assertEqual(target["share of them under 10 %"], 1.0)
        self.assertAlmostEqual(table["mean rel. error, total"].iloc[0], 0.2)    # the 50-review day

    def test_detector_on_dp(self):
        s = series(HD2)
        s.loc[60, ["n", "negative"]] = (20000, 12000)
        summary, jaccard = privacy.detector_on_dp(s, pd.DataFrame(columns=["incident_id", "appid", "start_day",
                                                                          "end_day", "launch", "topic_type"]))
        self.assertEqual(list(summary.columns), ["exact counts", "DP counts"])
        self.assertGreaterEqual(summary.loc["alert days", "DP counts"], 1)
        self.assertTrue(0 <= jaccard <= 1)


@unittest.skipUnless(HAS_DEPS, "needs pandas and numpy")
class KAnonymityTests(unittest.TestCase):
    def setUp(self):
        rows = [(HD2, "2024-05-03 10:00", "english", 600, 5, f"a{i}") for i in range(12)]      # one class of 12
        rows += [(HD2, "2024-05-03 11:00", "english", 600 * 2000, 5, "u1"),                    # unique hours
                 (OW2, "2024-06-01 11:00", "english", 600, 5, "u2"),                           # unique game
                 (HD2, "2024-05-04 12:00", "klingon", 600, 5, "u3")]                           # rare language
        rows += [(HD2, "2024-07-01 10:00", "schinese", 30, 300, f"b{i}") for i in range(185)]
        self.r = reviews(rows)

    def test_release_is_k_anonymous_without_identifying_columns(self):
        pub, report = privacy.release_table(self.r)
        self.assertFalse(set(pub.columns) & privacy.FORBIDDEN)
        self.assertTrue(privacy.is_k_anonymous(pub))
        self.assertEqual(report["published"], 12 + 185 + 0)
        self.assertEqual(report["suppressed"], 3)
        self.assertAlmostEqual(report["suppression rate"], 3 / 200)
        self.assertGreaterEqual(report["smallest published class"], privacy.K)
        # the order of the rows says nothing about the source: shuffled input, same file
        again, _ = privacy.release_table(self.r.sample(frac=1, random_state=3))
        pd.testing.assert_frame_equal(pub, again)

    def test_rare_languages_become_other(self):
        g = privacy.generalise(self.r)
        self.assertIn("other", set(g.language))
        self.assertNotIn("klingon", set(g.language))

    def test_bands(self):
        self.assertEqual(list(privacy.hours_band([30, 60, 61, 6000, 60 * 5000]).astype(str)),
                         ["≤1 h", "≤1 h", "1-10 h", "10-100 h", ">1000 h"])
        self.assertEqual(list(privacy.reviews_band([0, 1, 10, 11, 5000]).astype(str)),
                         ["0", "1-10", "1-10", "11-50", ">1000"])

    def test_uniqueness_before_and_after(self):
        pub, _ = privacy.release_table(self.r)
        u = privacy.uniqueness_table(self.r, pub)
        self.assertEqual(u["reviews: release quasi-identifiers, published"], 0)
        self.assertGreater(u["reviews: release quasi-identifiers, before suppression"], 0)
        self.assertEqual(privacy.uniqueness(pd.DataFrame({"a": [1, 1, 2]}), ["a"]), 1 / 3)


if __name__ == "__main__":
    unittest.main()
