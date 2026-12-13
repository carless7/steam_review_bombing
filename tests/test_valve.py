"""Plan D15: which Valve-flagged periods are incidents (radar.valve)."""
import tempfile
import unittest
from datetime import date
from pathlib import Path

from radar import valve

AUTUMN = {"event": "Autumn Sale 2023", "start": date(2023, 11, 21), "end": date(2023, 11, 28), "source_url": "x"}


def period(appid, start, end):
    return {"appid": str(appid), "game": f"g{appid}", "start_day": start, "end_day": end}


class MarkPeriods(unittest.TestCase):
    def test_three_games_at_a_store_event_are_store_wide(self):
        ps = [period(1, "2023-11-21", "2023-11-25"), period(2, "2023-11-23", "2023-11-26"),
              period(3, "2023-11-24", "2023-11-27"), period(4, "2024-03-01", "2024-03-03")]
        m = valve.mark_periods(ps, [AUTUMN])
        self.assertEqual([p["store_wide"] for p in m], [True, True, True, False])
        self.assertEqual([p["cluster_games"] for p in m], [3, 3, 3, 1])
        self.assertEqual(m[0]["store_event"], "Autumn Sale 2023")
        self.assertEqual(m[3]["store_event"], "")

    def test_a_cluster_needs_the_event_and_three_games(self):
        three = [period(1, "2023-11-21", "2023-11-25"), period(2, "2023-11-22", "2023-11-26"),
                 period(3, "2023-11-24", "2023-11-27")]
        self.assertFalse(any(p["store_wide"] for p in valve.mark_periods(three, [])))          # no store event
        self.assertFalse(any(p["store_wide"] for p in valve.mark_periods(three[:2], [AUTUMN])))  # two games only
        far = three[:2] + [period(3, "2023-11-25", "2023-11-27")]                                 # 4 days from the first
        self.assertEqual([p["cluster_games"] for p in valve.mark_periods(far, [AUTUMN])], [2, 3, 2])

    def test_event_days_have_one_day_of_margin(self):
        m = valve.mark_periods([period(1, "2023-11-29", "2023-11-30"), period(2, "2023-11-30", "2023-12-01")],
                               [AUTUMN])
        self.assertEqual([p["store_event"] for p in m], ["Autumn Sale 2023", ""])

    def test_long_periods_keep_their_first_30_days(self):
        m = valve.mark_periods([period(1, "2024-01-01", "2024-06-30"), period(2, "2024-01-01", "2024-01-30")], [])
        self.assertEqual([p["incident_end_day"] for p in m], ["2024-01-30", "2024-01-30"])

    def test_events_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "steam_events.csv"
            self.assertEqual(valve.load_events(path), [])
            path.write_text("event,start_day,end_day,source_url\nAutumn Sale 2023,2023-11-21,2023-11-28,x\n",
                            encoding="utf-8")
            self.assertEqual(valve.load_events(path), [AUTUMN])

    def test_committed_events_file_is_well_formed(self):
        for e in valve.load_events():
            self.assertLessEqual(e["start"], e["end"], e["event"])
            self.assertTrue(e["source_url"].startswith("http"), f"{e['event']}: a source URL is required")


if __name__ == "__main__":
    unittest.main()
