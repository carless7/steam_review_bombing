"""Offline tests of radar.vote on synthetic reviews.

Run from the repository root:  PYTHONPATH=src python -m unittest discover -s tests -v
"""
import importlib.util
import unittest

HAS_DEPS = all(importlib.util.find_spec(m) is not None for m in ("pandas", "pyarrow", "sklearn"))
if HAS_DEPS:
    import numpy as np
    import pandas as pd
    from radar import vote

HD2, OW2 = 553850, 2357570


def synthetic(n=4000, seed=0):
    """Reviews whose vote depends on playtime at review (legal) and, more strongly, on whether the
    player kept playing afterwards (playtime_forever, leaky)."""
    rng = np.random.default_rng(seed)
    start, end = pd.Timestamp("2024-01-01", tz="UTC"), pd.Timestamp("2026-06-30", tz="UTC")
    created = start + pd.to_timedelta(rng.uniform(0, (end - start).total_seconds(), n), unit="s")
    hours = rng.lognormal(3, 1.2, n)
    p = 1 / (1 + np.exp(-(np.log(hours) - 3)))
    voted_up = rng.random(n) < p
    later = np.where(voted_up, rng.lognormal(5, 0.5, n), rng.lognormal(1, 0.5, n))
    langs = rng.choice(["english", "schinese", "russian", "spanish", "brazilian"], n)
    langs = np.where(created >= vote.CUTOFF, np.where(rng.random(n) < 0.3, "klingon", langs), langs)
    return pd.DataFrame({
        "appid": rng.choice([HD2, OW2], n), "review_id": np.arange(n), "created": created,
        "updated": created + pd.to_timedelta(np.where(rng.random(n) < 0.2, 86400, 0), unit="s"),
        "voted_up": voted_up, "language": pd.Categorical(langs), "text_len": rng.integers(1, 2000, n),
        "steam_purchase": rng.random(n) < 0.9, "received_for_free": rng.random(n) < 0.05,
        "early_access": np.zeros(n, bool), "refunded": np.zeros(n, bool), "edited": rng.random(n) < 0.2,
        "playtime_at_review": (hours * 60).astype(int), "playtime_forever": ((hours + later) * 60).astype(int),
        "playtime_last_two_weeks": rng.integers(0, 600, n), "last_played": created + pd.Timedelta(days=30),
        "num_reviews": rng.integers(1, 100, n), "votes_up": rng.integers(0, 10, n),
        "votes_funny": rng.integers(0, 3, n), "weighted_vote_score": rng.random(n).astype("float32"),
        "comment_count": rng.integers(0, 3, n),
    })


FIRST = {HD2: pd.Timestamp("2024-01-01"), OW2: pd.Timestamp("2023-12-01")} if HAS_DEPS else {}


@unittest.skipUnless(HAS_DEPS, "needs pandas, pyarrow and scikit-learn")
class VoteTests(unittest.TestCase):
    def test_legal_features_use_no_crawl_time_column(self):
        legal_sources = {vote.SOURCE[f] for f in vote.FEATURE_SETS["legal"] + vote.LEGAL_CATEGORICAL}
        self.assertFalse(legal_sources & vote.CRAWL_TIME_COLUMNS)
        self.assertFalse(set(vote.LEGAL) & set(vote.LEAKY))
        self.assertTrue({vote.SOURCE[f] for f in vote.LEAKY} <= vote.CRAWL_TIME_COLUMNS)
        self.assertEqual(set(vote.FEATURE_SETS["legal + num_reviews"]) - set(vote.FEATURE_SETS["legal"]),
                         {"log_num_reviews"})

    def test_features(self):
        r = synthetic(50)
        r.loc[0, ["appid", "created"]] = (HD2, pd.Timestamp("2024-01-11 05:00", tz="UTC"))
        f = vote.build_features(r, FIRST)
        self.assertTrue(set(vote.LEGAL + vote.LEAKY + ["y", "created", "appid"]) <= set(f.columns))
        row = f[f.created == pd.Timestamp("2024-01-11 05:00", tz="UTC")].iloc[0]
        self.assertEqual(row.days_since_first_review, 10)
        self.assertTrue(f.created.is_monotonic_increasing)

    def test_top_languages_come_from_train_only(self):
        f = vote.build_features(synthetic(), FIRST, top_languages=5)
        self.assertNotIn("klingon", set(f.language_top))          # only in the test period
        self.assertIn("other", set(f.language_top))

    def test_time_split(self):
        train, test = vote.time_split(vote.build_features(synthetic(), FIRST))
        self.assertTrue((train.created < vote.CUTOFF).all())
        self.assertTrue((test.created >= vote.CUTOFF).all())
        self.assertGreater(len(test), 0)

    def test_edit_check(self):
        f = vote.build_features(synthetic(), FIRST)
        t = vote.edit_check(f).set_index("check")
        self.assertEqual(t.loc["only reviews never edited", ["train reviews", "test reviews"]].sum(), int((f.edited == 0).sum()))
        f["log_text_len"] = f.y                                      # a length that gives the vote away
        u = vote.edit_check(f).set_index("check").test_auc
        self.assertEqual(u["legal features"], 1)
        self.assertEqual(u["without the text length"], t.test_auc["without the text length"])

    def test_compare_shows_the_leakage(self):
        table = vote.compare(vote.build_features(synthetic(), FIRST), n_splits=3).set_index(["features", "model"])
        self.assertAlmostEqual(table.loc[("legal", "majority baseline"), "test_auc"], 0.5)
        legal = table.loc[("legal", "logistic regression"), "test_auc"]
        leaky = table.loc[("legal + leaky", "logistic regression"), "test_auc"]
        self.assertGreater(legal, 0.6)
        self.assertGreater(leaky, legal + 0.05)
        self.assertEqual(int(table.chosen.sum()), 3)                # one chosen model per feature set
        self.assertFalse(table.loc[(slice(None), "majority baseline"), "chosen"].any())


if __name__ == "__main__":
    unittest.main()
