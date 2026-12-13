"""Offline tests of radar.crawl against a fake review API.

Run from the repository root:  PYTHONPATH=src python -m unittest discover -s tests -v
"""
import calendar
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from radar import crawl


def ts(y, m, d, h=0):
    return calendar.timegm((y, m, d, h, 0, 0))


class FakeResponse:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}
        self.text = json.dumps(body) if body is not None else ""

    def json(self):
        if self._body is None:
            raise ValueError("no JSON")
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeAPI:
    """Reviews at given creation times; every 10th one is off-topic (removed when the filter is on)."""

    def __init__(self, times, script=None):
        self.times = sorted(times)
        self.script = list(script or [])   # responses to return first (errors, redirects)
        self.calls = []

    def get(self, url, params=None, timeout=None, allow_redirects=True):
        assert allow_redirects is False
        self.calls.append(dict(params))
        if self.script:
            return self.script.pop(0)
        s, e = params["date_range_start"], params["date_range_end"]
        inside = [(i, t) for i, t in enumerate(self.times) if s <= t <= e
                  and not (params["filter_offtopic_activity"] == 1 and i % 10 == 0)
                  and not (params.get("review_type") == 2 and i % 3 != 0)]   # every 3rd review is negative
        inside.sort(key=lambda x: -x[1])                       # most recent first
        offset = 0 if params.get("cursor", "*") == "*" else int(params["cursor"])
        page = inside[offset:offset + params["num_per_page"]]
        reviews = [{"recommendationid": str(i), "timestamp_created": t, "voted_up": i % 3 != 0} for i, t in page]
        return FakeResponse(200, {"response": {
            "query_summary": {"num_reviews": len(page), "total_reviews": len(inside)},
            "total_matching": len(inside), "reviews": reviews, "cursor": str(offset + len(page))}})


def client(api, waits=None):
    return crawl.Client(pause=0, session=api, wait=(waits.append if waits is not None else lambda s: None),
                        log=lambda m: None)


class WindowTests(unittest.TestCase):
    def test_day_windows_are_utc_days_without_gaps(self):
        w = crawl.day_windows(date(2024, 5, 3), date(2024, 5, 5))
        self.assertEqual([x[2] for x in w], ["2024-05-03", "2024-05-04", "2024-05-05"])
        self.assertEqual(w[0][0], ts(2024, 5, 3))
        self.assertEqual(w[-1][1], ts(2024, 5, 6) - 1)
        for a, b in zip(w, w[1:]):
            self.assertEqual(a[1] + 1, b[0])

    def test_week_windows_cover_every_day_once(self):
        first, last = date(2024, 1, 1), date(2024, 1, 20)
        w = crawl.week_windows(first, last)
        self.assertEqual(len(w), 3)
        self.assertEqual(w[0][0], ts(2024, 1, 1))
        self.assertEqual(w[-1][1], ts(2024, 1, 21) - 1)      # the last window is cut at `last`
        for a, b in zip(w, w[1:]):
            self.assertEqual(a[1] + 1, b[0])


class ClientTests(unittest.TestCase):
    def test_redirect_is_an_error(self):
        api = FakeAPI([], script=[FakeResponse(302, headers={"location": "https://store.steampowered.com/"})])
        with self.assertRaises(crawl.CrawlError):
            client(api).get(crawl.window_params(1, 0, 1, 0, 100))

    def test_429_backs_off_then_succeeds(self):
        waits = []
        api = FakeAPI([ts(2024, 5, 3, 12)], script=[FakeResponse(429)])
        body = client(api, waits).get(crawl.window_params(1, ts(2024, 5, 3), ts(2024, 5, 4) - 1, 0, 100))
        self.assertEqual(body["response"]["total_matching"], 1)
        self.assertEqual(waits[0], 30)

    def test_body_without_response_is_retried_then_fails(self):
        api = FakeAPI([], script=[FakeResponse(200, {"error": "x"})] * 5)
        with self.assertRaises(crawl.CrawlError):
            client(api).get(crawl.window_params(1, 0, 1, 0, 100))


class CrawlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        # 3 reviews a day at 01:00, 12:00 and 23:00 UTC, from 1 to 5 May 2024, plus 150 on 3 May
        times = [ts(2024, 5, d, h) for d in range(1, 6) for h in (1, 12, 23)]
        times += [ts(2024, 5, 3, 0) + 60 * i for i in range(150)]
        self.api = FakeAPI(times)
        self.windows = crawl.day_windows(date(2024, 5, 1), date(2024, 5, 5))

    def test_one_record_per_day_and_resume_does_not_refetch(self):
        path = self.tmp / "daily" / "1.jsonl"
        self.assertEqual(crawl.crawl_windows(client(self.api), 1, self.windows, path, log=lambda m: None), 5)
        self.assertEqual(crawl.crawl_windows(client(self.api), 1, self.windows, path, log=lambda m: None), 0)
        self.assertEqual(len(self.api.calls), 5)
        records = list(crawl.read_raw(path))
        self.assertEqual([r["label"] for r in records], [w[2] for w in self.windows])
        may3 = records[2]["body"]["response"]
        self.assertEqual(may3["total_matching"], 153)            # exact count of the day
        self.assertEqual(len(may3["reviews"]), 100)              # page capped at 100, the most recent
        self.assertEqual(may3["reviews"][0]["timestamp_created"], ts(2024, 5, 3, 23))

    def test_a_cut_last_line_is_repaired(self):
        path = self.tmp / "daily" / "1.jsonl"
        crawl.crawl_windows(client(self.api), 1, self.windows[:2], path, log=lambda m: None)
        with path.open("a", encoding="utf-8") as f:
            f.write('{"appid": 1, "label": "2024-05-03", "offt')     # interrupted write
        crawl.crawl_windows(client(self.api), 1, self.windows, path, log=lambda m: None)
        lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 5)
        self.assertEqual([json.loads(x)["label"] for x in lines], [w[2] for w in self.windows])

    def test_valve_pairs_off_and_on(self):
        path = self.tmp / "weekly_valve" / "1.jsonl"
        weeks = crawl.week_windows(date(2024, 5, 1), date(2024, 5, 5))
        crawl.crawl_windows(client(self.api), 1, weeks, path, offtopic=(0, 1), num_per_page=1, log=lambda m: None)
        off, on = [r["body"]["response"]["total_matching"] for r in crawl.read_raw(path)]
        self.assertEqual(off, 165)
        self.assertEqual(off - on, 17)                           # every 10th review is off-topic

    def test_check_daily(self):
        path = self.tmp / "daily" / "1.jsonl"
        crawl.crawl_windows(client(self.api), 1, self.windows, path, log=lambda m: None)
        c = crawl.check_daily(path)
        self.assertEqual((c["records"], c["duplicate_days"], c["missing_days"]), (5, 0, 0))
        self.assertEqual(c["reviews_in_days"], 165)
        self.assertEqual(c["reviews_stored"], 112)               # 4 days x 3 + 100 on 3 May
        self.assertEqual((c["reviews_outside_their_day"], c["pages_shorter_than_expected"]), (0, 0))

    def test_hour_windows_cover_the_day(self):
        w = crawl.hour_windows(date(2024, 5, 4))
        self.assertEqual([x[2] for x in w], ["2024-05-04T00", "2024-05-04T06", "2024-05-04T12", "2024-05-04T18"])
        self.assertEqual((w[0][0], w[-1][1]), (ts(2024, 5, 4), ts(2024, 5, 5) - 1))

    def test_deep_pages_follow_the_cursor_and_resume(self):
        # 750 reviews between 00:00 and 06:00 on 4 May -> 250 negatives in the first six-hour window
        api = FakeAPI([ts(2024, 5, 4) + 20 * i for i in range(750)])
        path = self.tmp / "deep" / "1.jsonl"
        windows = crawl.hour_windows(date(2024, 5, 4))
        crawl.crawl_pages(client(api), 1, windows, path, max_pages=2, log=lambda m: None)
        first = [r for r in crawl.read_raw(path) if r["label"] == "2024-05-04T00"]
        self.assertEqual([len(r["body"]["response"]["reviews"]) for r in first], [100, 100])
        self.assertTrue(all(not v["voted_up"] for r in first for v in r["body"]["response"]["reviews"]))
        calls = len(api.calls)
        crawl.crawl_pages(client(api), 1, windows, path, max_pages=2, log=lambda m: None)
        self.assertEqual(len(api.calls), calls)                 # nothing left to do
        crawl.crawl_pages(client(api), 1, windows, path, max_pages=5, log=lambda m: None)
        first = [r for r in crawl.read_raw(path) if r["label"] == "2024-05-04T00"]
        self.assertEqual([len(r["body"]["response"]["reviews"]) for r in first], [100, 100, 50])   # short page: stop
        ids = [v["recommendationid"] for r in first for v in r["body"]["response"]["reviews"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_valve_weeks(self):
        path = self.tmp / "weekly_valve" / "1.jsonl"
        weeks = crawl.week_windows(date(2024, 5, 1), date(2024, 5, 14))
        crawl.crawl_windows(client(self.api), 1, weeks, path, offtopic=(0, 1), num_per_page=1, log=lambda m: None)
        self.assertEqual(crawl.valve_weeks(path), [(date(2024, 5, 1), date(2024, 5, 7), 17)])

    def test_first_review_day(self):
        api = FakeAPI([ts(2016, 8, 12, 17), ts(2016, 8, 13, 3), ts(2020, 1, 1)])
        day = crawl.first_review_day(client(api), 7, last=date(2026, 12, 11))
        self.assertEqual(day, date(2016, 8, 12))
        self.assertLess(len(api.calls), 20)                      # binary search, not a scan


class ValveScreenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        # 3 reviews a day in May 2024, plus 600 on 10 May and 450 on 12 May; every 10th review is off-topic
        times = [ts(2024, 5, d, h) for d in range(1, 32) for h in (1, 12, 23)]
        times += [ts(2024, 5, 10, 6) + 30 * i for i in range(600)] + [ts(2024, 5, 12, 6) + 30 * i for i in range(450)]
        self.api = FakeAPI(times)

    def test_flagged_windows_and_periods(self):
        path = self.tmp / "valve_screen" / "1.jsonl"
        counter = crawl.RemovedCounter(client(self.api), 1, path)
        windows = crawl.flagged_windows(counter, date(2010, 1, 1), date(2026, 12, 11))
        self.assertTrue(windows and all((b - a).days < 7 and r >= 10 for a, b, r in windows))
        p = crawl.valve_periods(counter, windows)
        self.assertEqual((p[0]["start"], p[0]["end"]), (date(2024, 5, 10), date(2024, 5, 12)))
        self.assertGreaterEqual(p[0]["removed"], 100)
        self.assertEqual(crawl.valve_periods(counter, windows, min_period=1000), [])     # too small for that rule
        calls = len(self.api.calls)
        again = crawl.RemovedCounter(client(self.api), 1, path)
        self.assertEqual(crawl.valve_periods(again, crawl.flagged_windows(again, date(2010, 1, 1), date(2026, 12, 11))), p)
        self.assertEqual(len(self.api.calls), calls)                                    # resumed from the stored calls

    def test_a_long_period_is_cheap_and_noise_is_not_followed(self):
        # like Borderlands 2: a 12-day wave in April 2019 (30 removed a day) and scattered small removals
        # (30 in a day) in 2016, 2017 and 2018 that are not incidents
        base = [ts(2016, 1, 1, 12) + 2 * 86400 * i for i in range(1950)]
        burst = [ts(2019, 4, 3 + i) + 60 * k for i in range(12) for k in range(300)]
        noise = [ts(y, 11, 22) + 60 * k for y in (2016, 2017, 2018) for k in range(300)]
        offtopic = {x for i, x in enumerate(burst + noise) if i % 10 == 0}

        class OnlyThese(FakeAPI):            # Valve removes only these reviews, as in real data
            def get(self, url, params=None, timeout=None, allow_redirects=True):
                r = super().get(url, params, timeout, allow_redirects)
                if params["filter_offtopic_activity"] == 1:
                    s, e = params["date_range_start"], params["date_range_end"]
                    r._body["response"]["total_matching"] = sum(s <= x <= e and x not in offtopic for x in self.times)
                return r
        api = OnlyThese(base + burst + noise)
        counter = crawl.RemovedCounter(client(api), 1, self.tmp / "valve_screen" / "2.jsonl")
        p = crawl.valve_periods(counter, crawl.flagged_windows(counter, date(2010, 1, 1), date(2026, 12, 11)))
        self.assertEqual([(x["start"], x["end"]) for x in p], [(date(2019, 4, 3), date(2019, 4, 14))])
        self.assertLess(len(api.calls), 110)                 # halving to single days took over 200

    def test_universe_is_saved_once(self):
        class SteamSpy:
            calls = 0
            def get(self, url, params=None, timeout=None):
                SteamSpy.calls += 1
                return FakeResponse(200, {"570": {"name": "Dota 2"}, "440": {"name": "Team Fortress 2"}})
        games = crawl.screen_universe(self.tmp, session=SteamSpy(), log=lambda m: None, pause=0)
        self.assertEqual((games[570], games[553850]), ("Dota 2", "Helldivers 2"))   # plus our own games
        self.assertEqual(crawl.screen_universe(self.tmp, session=None, log=lambda m: None), games)
        self.assertEqual(SteamSpy.calls, 3)                                          # one per SteamSpy list

    def test_steamspy_bad_answers_are_retried_then_fail(self):
        class Flaky:
            def __init__(self, script):
                self.script = list(script)
            def get(self, url, params=None, timeout=None):
                return self.script.pop(0)
        good = FakeResponse(200, {"570": {"name": "Dota 2"}})
        waits = []
        body = crawl.steamspy_list(Flaky([FakeResponse(200), FakeResponse(503, {}), good]), "top100forever",
                                   wait=waits.append, log=lambda m: None)
        self.assertEqual((list(body), waits), (["570"], [60, 120]))      # non-JSON, then 503, then fine
        with self.assertRaises(crawl.CrawlError):
            crawl.steamspy_list(Flaky([FakeResponse(200, {})] * 4), "top100owned", wait=lambda s: None,
                                log=lambda m: None)
        self.assertFalse((self.tmp / "raw" / "valve_screen" / "universe.json").exists())

    def test_valve_windows_and_deep_days(self):
        (self.tmp / "labels").mkdir()
        (self.tmp / "labels" / "valve_periods.csv").write_text(
            "appid,game,start_day,end_day,days,windows_flagged,removed,removed_all_time\n"
            "1,Fake,2024-05-10,2024-05-12,3,1,135,135\n553850,Helldivers 2,2024-05-03,2024-05-06,4,1,900,900\n",
            encoding="utf-8")
        crawl.job_valve_windows(client(self.api), self.tmp, date(2026, 12, 11), log=lambda m: None)
        labels = [r["label"] for r in crawl.read_raw(self.tmp / "raw" / "daily" / "1.jsonl")]
        self.assertEqual((labels[0], labels[-1], len(labels)), ("2024-03-11", "2024-05-26", 77))    # -60 .. +14 days
        self.assertFalse((self.tmp / "raw" / "daily" / "553850.jsonl").exists())                    # core: full history already
        deep = (self.tmp / "work" / "deep_days_valve.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(deep[1], "1,2024-05-09,1_20240510")                                     # S - 1 ...
        self.assertEqual(len(deep) - 1, 5 + 6)                                                   # ... E + 1, at most 7 days

    def test_valve_windows_follow_d15(self):
        (self.tmp / "labels").mkdir()
        (self.tmp / "labels" / "valve_periods.csv").write_text(
            "appid,game,start_day,end_day,days,windows_flagged,removed,removed_all_time\n"
            "1,Long,2024-01-01,2024-06-30,182,20,5000,5000\n"
            "2,A,2023-11-21,2023-11-25,5,1,300,300\n3,B,2023-11-22,2023-11-26,5,1,300,300\n"
            "4,C,2023-11-24,2023-11-27,4,1,300,300\n", encoding="utf-8")
        autumn = [{"event": "Autumn Sale 2023", "start": date(2023, 11, 21), "end": date(2023, 11, 28), "source_url": "x"}]
        crawl.job_valve_windows(client(self.api), self.tmp, date(2026, 12, 11), log=lambda m: None, events=autumn)
        labels = [r["label"] for r in crawl.read_raw(self.tmp / "raw" / "daily" / "1.jsonl")]
        self.assertEqual((labels[0], labels[-1], len(labels)), ("2023-11-02", "2024-02-13", 104))  # -60 .. first 30 + 14
        for appid in (2, 3, 4):                                                                    # store-wide: skipped
            self.assertFalse((self.tmp / "raw" / "daily" / f"{appid}.jsonl").exists())
        deep = (self.tmp / "work" / "deep_days_valve.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(deep) - 1, 7)


if __name__ == "__main__":
    unittest.main()
