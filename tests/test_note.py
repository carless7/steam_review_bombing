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


if __name__ == "__main__":
    unittest.main()
