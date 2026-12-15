"""Offline tests of radar.clean on hand-made raw files.

Run from the repository root:  PYTHONPATH=src python -m unittest discover -s tests -v
"""
import calendar
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

HAS_ARROW = importlib.util.find_spec("pyarrow") is not None and importlib.util.find_spec("pandas") is not None
if HAS_ARROW:
    import pandas as pd
    from radar import clean

SALT = "test-salt-not-the-real-one"
STEAMIDS = ["76561198000000001", "76561198000000002", "76561198000000003", "76561198000000004", "76561198000000005"]


def day_ts(d):
    return calendar.timegm(d.timetuple())


def review(rid, steamid, ts, voted_up=True, text="good game", updated=None):
    return {"recommendationid": str(rid),
            "author": {"steamid": steamid, "num_reviews": 3, "playtime_forever": 600, "playtime_last_two_weeks": 0,
                       "playtime_at_review": 120, "last_played": ts + 1000, "deck_playtime_at_review": 5},
            "language": "english", "review": text, "timestamp_created": ts, "timestamp_updated": updated or ts,
            "voted_up": voted_up, "votes_up": 1, "votes_funny": 0, "weighted_vote_score": 0.5, "comment_count": 0,
            "steam_purchase": True, "received_for_free": False, "written_during_early_access": False,
            "primarily_steam_deck": False, "refunded": False,
            "hardware": {"os": "Windows 11", "cpu_name": "AMD Ryzen 7 5800X", "adapter_description": "RTX 4070",
                         "system_ram": 32768, "vram_size": 12288}}


def record(appid, d, reviews, off=0, npp=100, total=None, negative=None):
    start = day_ts(d)
    n = len(reviews) if total is None else total
    neg = sum(not r["voted_up"] for r in reviews) if negative is None else negative
    return {"appid": appid, "label": d.isoformat(), "offtopic_filter": off,
            "params": {"appid": appid, "date_range_start": start, "date_range_end": start + 86399, "num_per_page": npp,
                       "filter_offtopic_activity": off},
            "fetched_at": "2026-12-12T21:00:00+00:00",
            "body": {"response": {"query_summary": {"num_reviews": len(reviews), "total_reviews": n,
                                                    "total_positive": n - neg, "total_negative": neg},
                                  "total_matching": n, "reviews": reviews, "cursor": "AoJ"}}}


def write(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")


class TextAndSaltTests(unittest.TestCase):
    @unittest.skipUnless(HAS_ARROW, "needs pandas and pyarrow")
    def test_hash_is_the_proposal_formula(self):
        self.assertEqual(clean.pseudonymise("76561198000000001", "s"),
                         hashlib.sha256(b"s:76561198000000001").hexdigest()[:16])

    @unittest.skipUnless(HAS_ARROW, "needs pandas and pyarrow")
    def test_salt_is_never_generated(self):
        missing = Path(tempfile.mkdtemp()) / "salt.txt"
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                clean.load_salt(missing)
        self.assertFalse(missing.exists())
        with mock.patch.dict(os.environ, {"STEAM_SALT": "abc"}):
            self.assertEqual(clean.load_salt(missing), "abc")

    @unittest.skipUnless(HAS_ARROW, "needs pandas and pyarrow")
    def test_clean_text(self):
        t = clean.clean_text("[b]Bad[/b] game, see https://youtu.be/x and [url=https://a.b/c]this[/url]. "
                             "Mail me: joe.doe@mail.com @Joe steamcommunity.com/id/joe 好玩 🙂")
        self.assertEqual(t, "Bad game, see <url> and this <url>. Mail me: <email> <user> <url> 好玩 🙂")
        self.assertIsNone(clean.clean_text(None))


@unittest.skipUnless(HAS_ARROW, "needs pandas and pyarrow")
class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.raw = self.root / "raw"
        d1, d2, d3 = date(2024, 5, 3), date(2024, 5, 4), date(2024, 5, 5)
        t1, t3 = day_ts(d1), day_ts(d3)
        self.days = [
            record(553850, d1, [review(1, STEAMIDS[0], t1 + 3600), review(2, STEAMIDS[1], t1 + 7200, updated=t1 + 90000)]),
            record(553850, d2, []),
            record(553850, d3, [review(3, STEAMIDS[2], t3 + 10, voted_up=False,
                                       text="PSN?! https://x.com/a mail a@b.com @sony"),
                                review(4, STEAMIDS[3], t3 + 20), review(5, STEAMIDS[4], t3 + 30)], total=150, negative=50),
        ]
        write(self.raw / "daily" / "553850.jsonl", self.days)
        write(self.raw / "weekly_valve" / "553850.jsonl", [record(553850, d1, [], 0, 1, total=200, negative=60),
                                                         record(553850, d1, [], 1, 1, total=199, negative=59)])

    def run_all(self):
        problems = clean.build_bronze(self.raw, self.root, SALT, [553850], log=lambda m: None)
        problems += clean.build_silver(self.root, log=lambda m: None)
        return problems

    def test_end_to_end(self):
        self.assertEqual(self.run_all(), [])
        series = pd.read_parquet(self.root / "silver" / "daily_series.parquet")
        self.assertEqual(series.n.tolist(), [2, 0, 150])
        self.assertTrue(pd.isna(series.share_neg[1]))
        self.assertAlmostEqual(series.share_neg[2], 50 / 150)
        self.assertEqual(series.sample_n.tolist(), [2, 0, 3])

        valve = pd.read_parquet(self.root / "silver" / "valve_weekly.parquet")
        self.assertEqual((valve.removed[0], valve.neg_all[0] - valve.neg_filtered[0]), (1, 1))

        r = clean.read_silver_reviews(self.root).sort_values("review_id")
        self.assertEqual(len(r), 5)
        self.assertNotIn("review", r.columns)
        self.assertEqual(r.review_clean.iloc[2], "PSN?! <url> mail <email> <user>")
        self.assertEqual(r.author_pid.tolist(), [clean.pseudonymise(s, SALT) for s in STEAMIDS])
        self.assertEqual(r.edited.tolist(), [False, True, False, False, False])
        self.assertEqual(int(r.appid.iloc[0]), 553850)

    def test_no_steamid_or_hardware_is_written(self):
        self.run_all()
        files = [p for p in self.root.rglob("*.parquet") if "raw" not in p.parts]
        self.assertGreaterEqual(len(files), 4)
        for p in files:
            data = p.read_bytes()
            for s in STEAMIDS + ["RTX 4070", "Ryzen"]:
                self.assertNotIn(s.encode(), data, f"{s} found in {p}")
            cols = set(pd.read_parquet(p).columns)
            self.assertFalse(cols & {"steamid", "hardware", "deck_playtime_at_review"}, p)

    def test_series_starts_on_the_first_review_day(self):
        # a window crawled before the release (Valve windows start 60 days before a period): zero days
        # before the first review would be a fake "warm" baseline for the detector (plan D4)
        early = [record(553850, date(2024, 5, 1), [], total=0, negative=0),
                 record(553850, date(2024, 5, 2), [], total=0, negative=0)]
        write(self.raw / "daily" / "553850.jsonl", early + self.days)
        self.assertEqual(self.run_all(), [])
        series = pd.read_parquet(self.root / "silver" / "daily_series.parquet")
        self.assertEqual(series.day.min(), pd.Timestamp("2024-05-03"))
        self.assertEqual(series.n.tolist(), [2, 0, 150])             # zero days after the first review stay

    def test_missing_day_is_reported(self):
        write(self.raw / "daily" / "553850.jsonl", [self.days[0], self.days[2]])
        self.assertTrue(any("1 days missing" in p for p in self.run_all()))

    def test_review_outside_its_day_is_reported(self):
        bad = record(553850, date(2024, 5, 4), [review(9, STEAMIDS[0], day_ts(date(2024, 5, 3)))])
        write(self.raw / "daily" / "553850.jsonl", [self.days[0], bad, self.days[2]])
        self.assertTrue(any("outside its day" in p for p in self.run_all()))

    def test_duplicates_are_dropped_and_reported(self):
        write(self.raw / "daily" / "553850.jsonl", self.days + [self.days[0]])
        problems = self.run_all()
        self.assertTrue(any("2 duplicated review ids" in p for p in problems))
        self.assertEqual(len(clean.read_silver_reviews(self.root)), 5)

    def test_deep_samples_and_valve_days(self):
        d3 = date(2024, 5, 5)
        t = day_ts(d3)
        deep = []
        for page, ids in enumerate([(10, 11), (12,)]):
            rec = record(553850, d3, [review(i, f"7656119800000{i:04d}", t + 60 * i, voted_up=False) for i in ids],
                         npp=2, total=3, negative=3)
            rec["label"], rec["page"] = "2024-05-05T00", page
            rec["params"]["date_range_end"] = t + 6 * 3600 - 1
            rec["params"]["review_type"] = 2
            deep.append(rec)
        write(self.raw / "deep" / "553850.jsonl", deep)
        write(self.raw / "daily_valve" / "553850.jsonl", [record(553850, d3, [], 0, 1, total=150, negative=50),
                                                        record(553850, d3, [], 1, 1, total=140, negative=41)])
        self.assertEqual(self.run_all(), [])
        dr = clean.read_silver_reviews(self.root, name="deep_reviews").sort_values("review_id")
        self.assertEqual(dr.review_id.tolist(), [10, 11, 12])
        self.assertEqual(dr.sample_rank.tolist(), [0, 1, 2])          # page 1 continues after page 0
        self.assertEqual(set(dr.window_label), {"2024-05-05T00"})
        self.assertFalse(dr.voted_up.any())
        vd = pd.read_parquet(self.root / "silver" / "valve_daily.parquet")
        self.assertEqual((vd.removed[0], vd.neg_all[0] - vd.neg_filtered[0]), (10, 9))
        self.assertEqual(len(clean.read_silver_reviews(self.root)), 5)   # daily samples untouched

    def test_old_review_without_playtime_at_review_is_kept(self):
        old = self.days[0] | {}
        old["body"] = json.loads(json.dumps(old["body"]))
        del old["body"]["response"]["reviews"][0]["author"]["playtime_at_review"]   # as in some pre-2019 reviews
        write(self.raw / "daily" / "553850.jsonl", [old] + self.days[1:])
        self.assertEqual(self.run_all(), [])
        r = clean.read_silver_reviews(self.root)
        self.assertEqual((len(r), int(r.playtime_at_review.isna().sum())), (5, 1))

    def test_rebuild_leaves_no_stale_output(self):
        """A rebuild over an older bronze/silver (other salt, round-1 Valve weekly) keeps nothing of it."""
        self.assertEqual(self.run_all(), [])
        stale = self.root / "bronze" / "sample_reviews" / "appid=553850" / "month=1999-01"
        stale.mkdir(parents=True)
        (stale / "part-553850-0.parquet").write_bytes(
            (self.root / "silver" / "daily_series.parquet").read_bytes())
        (self.root / "silver" / "reviews" / "appid=1").mkdir(parents=True)
        (self.root / "silver" / "episodes_primary.parquet").write_text("04's output")
        (self.raw / "weekly_valve" / "553850.jsonl").unlink()
        self.assertEqual(self.run_all(), [])
        self.assertFalse(stale.exists())
        self.assertFalse((self.root / "silver" / "valve_weekly.parquet").exists())
        self.assertFalse((self.root / "silver" / "reviews" / "appid=1").exists())
        self.assertTrue((self.root / "silver" / "episodes_primary.parquet").exists())   # not 02's to delete

    def test_wrong_type_is_a_schema_error(self):
        bad = self.days[0] | {}
        bad["body"] = json.loads(json.dumps(bad["body"]))
        bad["body"]["response"]["reviews"][0]["voted_up"] = "yes"
        write(self.raw / "daily" / "553850.jsonl", [bad])
        with self.assertRaises(clean.SchemaError):
            clean.build_bronze(self.raw, self.root, SALT, [553850], log=lambda m: None)


@unittest.skipUnless(HAS_ARROW, "needs pandas")
class MergeRoundsTests(unittest.TestCase):
    def test_later_round_replaces_and_manifest_checks(self):
        # bytes, not text: on Windows write_text adds a CR per line and the manifest sizes no longer match
        with tempfile.TemporaryDirectory() as tmp:
            big = Path(tmp)
            data = big / "data"
            (data / "raw" / "daily").mkdir(parents=True)
            (data / "raw" / "daily" / "1.jsonl").write_bytes(b"round one\n")
            (data / "raw" / "MANIFEST_round1.csv").write_bytes(b"file,bytes\nraw/daily/1.jsonl,10\n")
            r2 = big / "round2_raw"
            (r2 / "raw" / "daily").mkdir(parents=True)
            (r2 / "labels").mkdir()
            (r2 / "raw" / "daily" / "1.jsonl").write_bytes(b"round two, longer\n")
            (r2 / "labels" / "v.csv").write_bytes(b"x\n")
            (r2 / "raw" / "MANIFEST_round2.csv").write_bytes(
                b"file,bytes\nraw/daily/1.jsonl,18\nlabels/v.csv,2\nraw/deep/9.jsonl,5\n")
            problems = clean.merge_rounds(data)
            self.assertEqual((data / "raw" / "daily" / "1.jsonl").read_bytes(), b"round two, longer\n")
            self.assertTrue((data / "labels" / "v.csv").exists())
            self.assertEqual(problems, ["raw/deep/9.jsonl: missing"])


if __name__ == "__main__":
    unittest.main()
