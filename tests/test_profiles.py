"""Offline tests of radar.profiles (research questions 1 to 3)."""
import importlib.util
import unittest

HAS_DEPS = all(importlib.util.find_spec(m) is not None for m in ("pandas", "scipy"))
if HAS_DEPS:
    import pandas as pd
    from radar import profiles


@unittest.skipUnless(HAS_DEPS, "pandas and scipy are needed")
class ProfilesTests(unittest.TestCase):
    def test_incident_against_the_days_before(self):
        days = pd.date_range("2025-01-01", "2025-02-02")
        start = pd.Timestamp("2025-01-29")
        series, reviews = [], []
        for appid in (1, 2):
            for d in days:
                hit = d >= start
                series.append({"appid": appid, "day": d, "n": 40 if hit else 4, "negative": 30 if hit else 2, "sample_n": 20 if hit else 4})
                for i in range(20 if hit else 4):
                    reviews.append({"appid": appid, "sample_day": d.date(), "voted_up": not hit and i >= 2, "num_reviews": 100 if hit else 5,
                                    "playtime_at_review": 30.0 if hit else 600.0, "language": "schinese" if hit else "english",
                                    "author_pid": f"a{d.day}-{i}" if hit else f"b{appid}-{d}-{i}"})
        inc = pd.DataFrame({"incident_id": ["x", "y", "z"], "appid": [1, 2, 2], "topic_type": ["off_topic", "off_topic", "on_topic"],
                            "source_type": "news", "start_day": [start, start, pd.Timestamp("2025-01-01")],
                            "end_day": [pd.Timestamp("2025-02-02"), pd.Timestamp("2025-02-02"), pd.Timestamp("2025-01-02")]})
        p, during = profiles.incident_profiles(pd.DataFrame(reviews), pd.DataFrame(series), inc)
        x, y, z = (p.set_index("incident_id").loc[i] for i in "xyz")
        self.assertEqual((x.negatives_before, y.negatives_before), (56, 52))    # y leaves out the two days of z
        self.assertEqual((x.hours_before, x.hours_during, x.hours_ratio), (10, 0.5, 0.05))
        self.assertEqual((x.language_shift, x.peak_over_before, x.under_1h_during, x.over_50_reviews_before), (1, 15, 1, 0))
        self.assertTrue(pd.isna(z.hours_during))                                # nothing before it: no measure
        self.assertEqual(profiles.audience(during)["share in two or more games"], 1)
        t = profiles.by_type(p).set_index("measure")
        self.assertEqual(t.loc["incidents", "off-topic (news)"], 2)

    def test_weighted_median(self):
        self.assertEqual(profiles.weighted_median([1, 2, 100], [1, 1, 5]), 100)


if __name__ == "__main__":
    unittest.main()
