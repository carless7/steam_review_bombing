"""Raw → bronze → silver (docs/plan.md, section 3).

bronze/  the raw responses flattened, SteamID replaced by `author_pid` at ingestion, schema checked
    day_counts.parquet       one row per game, date window and filter setting (daily + weekly_valve)
    sample_reviews/          reviews of the daily samples, Parquet partitioned by appid and month
    deep_reviews/            negatives of incident and alert days (raw/deep), same layout
silver/  typed, deduplicated and checked, ready for analysis
    daily_series.parquet     game, day, n, positive, negative, share_neg, sample_n
    valve_weekly.parquet     game, week, totals with Valve's off-topic filter off and on, removed
    valve_daily.parquet      the same by day, inside the weeks where Valve removed reviews
    reviews/                 sample reviews with cleaned text (no URLs, e-mails, @mentions), by appid
    deep_reviews/            deep samples, same columns

Privacy (README section 4): the SteamID never leaves this module; `hardware` (OS, CPU, GPU, RAM),
Steam Deck playtime and developer replies are not kept (data minimisation); silver keeps only the
cleaned text. The salt is read, never generated: a new random salt would silently break the link
with the hashes of the other two of us.

Run from the repository root:  python -m radar.clean            (needs STEAM_SALT or salt.txt)
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from radar.config import ALL_GAMES, CORE_GAMES, data_dir, game_names, role
from radar.crawl import read_raw


class SchemaError(ValueError):
    """The raw data does not look like what the rest of the pipeline expects."""


# ---------------------------------------------------------------- upload rounds

def _copy_if_changed(src: str, dst: str) -> str:
    """Copy unless dst already has the same size: re-running must not rewrite 1.7 GB on Drive."""
    if not (os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(src)):
        shutil.copy2(src, dst)
    return dst


def merge_rounds(data: Path) -> list[str]:
    """Merge extracted upload folders (round1_raw/, round2_raw/, next to or inside the data folder) into it.

    Later rounds replace earlier files (round 2's raw/daily/ replaces round 1's). Then every raw file is checked
    against the newest manifest that lists it. Returns the problems; the round folders are left for a human to delete.
    """
    rounds = sorted({p for base in (data.parent, data) for p in base.glob("round*_raw") if p.is_dir()},
                    key=lambda p: p.name)
    for folder in rounds:
        for sub in ("raw", "labels", "work"):
            if (folder / sub).is_dir():
                shutil.copytree(folder / sub, data / sub, dirs_exist_ok=True, copy_function=_copy_if_changed)
    expected: dict[str, int] = {}
    for manifest in sorted((data / "raw").glob("MANIFEST_round*.csv")):
        expected.update({r["file"]: int(r["bytes"]) for r in pd.read_csv(manifest).to_dict("records")})
    problems = [f"{f}: missing" if not (data / f).exists() else f"{f}: {(data / f).stat().st_size} bytes, manifest {b}"
                for f, b in expected.items() if not (data / f).exists() or (data / f).stat().st_size != b]
    print(f"merged {[p.name for p in rounds] or 'no round folder'}; {len(expected)} files in the manifests, "
          f"{len(problems)} problems")
    return problems


# ---------------------------------------------------------------- pseudonymisation

def load_salt(salt_file: Path | None = None) -> str:
    """Team salt: $STEAM_SALT, the Colab secret STEAM_SALT, or salt.txt next to the data folder."""
    salt = os.environ.get("STEAM_SALT")
    if not salt:
        try:
            from google.colab import userdata   # only inside Colab
            salt = userdata.get("STEAM_SALT")
        except Exception:
            salt = None
    if not salt:
        path = salt_file or data_dir().parent / "salt.txt"
        if path.exists():
            salt = path.read_text().strip()
    if not salt:
        raise RuntimeError("No salt found: set the Colab secret STEAM_SALT (or $STEAM_SALT), or put the team's "
                           "salt.txt in MyDrive/BigData/. Never create a new one, never commit it.")
    return salt


def pseudonymise(steamid: str, salt: str) -> str:
    """The proposal's hash (section 5.2.4): 16 hex characters of sha256('<salt>:<steamid>')."""
    return hashlib.sha256(f"{salt}:{steamid}".encode()).hexdigest()[:16]


def salt_fingerprint(salt: str) -> str:
    """A short one-way tag the three of us can compare to check we use the same salt."""
    return hashlib.sha256(f"fingerprint:{salt}".encode()).hexdigest()[:8]


# ---------------------------------------------------------------- text

_BBCODE_URL = re.compile(r"\[url=[^\]]*\](.*?)\[/url\]", re.I | re.S)
_BBCODE_TAG = re.compile(r"\[/?(?:b|i|u|s|h[1-6]|list|olist|\*|spoiler|strike|quote|code|hr|table|tr|th|td|noparse|img|url)"
                         r"(?:=[^\]]*)?\]", re.I)
_URL = re.compile(r"(?:https?://|www\.)\S+|\b(?:steamcommunity\.com|steampowered\.com|s\.team)/\S*", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_MENTION = re.compile(r"(?<![\w@])@\w+")
_SPACES = re.compile(r"[ \t]+")


def clean_text(text: str | None) -> str | None:
    """Review text for embeddings, LLMs and RAG: BBCode removed, URLs, e-mails, @mentions and profile
    links replaced by <url>, <email>, <user>. Everything else (emoji, any script) is kept."""
    if text is None:
        return None
    t = _BBCODE_URL.sub(r"\1 <url>", text)
    t = _BBCODE_TAG.sub(" ", t)
    t = _URL.sub("<url>", t)
    t = _EMAIL.sub("<email>", t)
    t = _MENTION.sub("<user>", t)
    return _SPACES.sub(" ", t).strip()


# ---------------------------------------------------------------- bronze

def _ts(x: int | None) -> datetime | None:
    return datetime.fromtimestamp(x, timezone.utc) if x else None


def _fetched(r: dict) -> datetime:
    return datetime.fromisoformat(r["fetched_at"])


# day_total = reviews in the window the review was sampled from: the UTC day for the daily samples,
# the six-hour window of negatives for the deep samples (window_label says which).
SAMPLE_SCHEMA = pa.schema([
    ("appid", pa.int32()), ("month", pa.string()),
    ("review_id", pa.int64()), ("author_pid", pa.string()),
    ("sample_day", pa.date32()), ("window_label", pa.string()), ("sample_rank", pa.int16()),
    ("day_total", pa.int32()),
    ("fetched_at", pa.timestamp("s", tz="UTC")),
    ("language", pa.string()), ("review", pa.string()),
    ("created", pa.timestamp("s", tz="UTC")), ("updated", pa.timestamp("s", tz="UTC")),
    ("voted_up", pa.bool_()), ("votes_up", pa.int64()), ("votes_funny", pa.int64()),
    ("weighted_vote_score", pa.float32()), ("comment_count", pa.int32()),
    ("steam_purchase", pa.bool_()), ("received_for_free", pa.bool_()), ("early_access", pa.bool_()),
    ("primarily_steam_deck", pa.bool_()), ("refunded", pa.bool_()), ("has_dev_response", pa.bool_()),
    ("num_reviews", pa.int32()), ("playtime_forever", pa.int32()), ("playtime_last_two_weeks", pa.int32()),
    ("playtime_at_review", pa.int32()), ("last_played", pa.timestamp("s", tz="UTC")),
])
REQUIRED = ["review_id", "author_pid", "created", "voted_up", "language"]
# playtime_at_review may be missing: Steam has none for some reviews written before 25 Feb 2019 (151 of
# 1,077,076 in the first full run, issues 13 Dec). It stays null; the vote model imputes it.


def _weighted(x) -> float | None:
    return None if x in (None, "") else float(x)


def sample_table(records: list[dict], salt: str, problems: list[str], name: str = "") -> pa.Table:
    """Reviews of the records of one raw file (daily or deep) as a bronze table.
    The SteamID is hashed here and dropped."""
    rows = []
    for r in records:
        resp = r["body"]["response"]
        day = date.fromisoformat(r["label"][:10])
        start, end = r["params"]["date_range_start"], r["params"]["date_range_end"]
        offset = r.get("page", 0) * r["params"]["num_per_page"]
        for rank, v in enumerate(resp.get("reviews", []), start=offset):
            a = v.get("author") or {}
            if not a.get("steamid"):
                problems.append(f"{r['appid']} {r['label']}: review {v.get('recommendationid')} without steamid")
            created = v.get("timestamp_created")
            if created is not None and not start <= created <= end:
                problems.append(f"{r['appid']} {r['label']}: review {v.get('recommendationid')} outside its day")
            rows.append({
                "appid": r["appid"], "month": r["label"][:7],
                "review_id": int(v["recommendationid"]) if v.get("recommendationid") else None,
                "author_pid": pseudonymise(a["steamid"], salt) if a.get("steamid") else None,
                "sample_day": day, "window_label": r["label"], "sample_rank": rank,
                "day_total": resp.get("total_matching"),
                "fetched_at": _fetched(r),
                "language": v.get("language"), "review": v.get("review"),
                "created": _ts(created), "updated": _ts(v.get("timestamp_updated")),
                "voted_up": v.get("voted_up"), "votes_up": v.get("votes_up"), "votes_funny": v.get("votes_funny"),
                "weighted_vote_score": _weighted(v.get("weighted_vote_score")), "comment_count": v.get("comment_count"),
                "steam_purchase": v.get("steam_purchase"), "received_for_free": v.get("received_for_free"),
                "early_access": v.get("written_during_early_access"),
                "primarily_steam_deck": v.get("primarily_steam_deck"), "refunded": v.get("refunded"),
                "has_dev_response": bool(v.get("developer_response")),
                "num_reviews": a.get("num_reviews"), "playtime_forever": a.get("playtime_forever"),
                "playtime_last_two_weeks": a.get("playtime_last_two_weeks"),
                "playtime_at_review": a.get("playtime_at_review"), "last_played": _ts(a.get("last_played")),
            })
    try:
        table = pa.Table.from_pylist(rows, schema=SAMPLE_SCHEMA)
    except (pa.ArrowInvalid, pa.ArrowTypeError, TypeError, OverflowError) as e:
        raise SchemaError(f"{name}: {e}") from e
    for col in REQUIRED:
        nulls = table.column(col).null_count
        if nulls:
            problems.append(f"{name}: {nulls} reviews without {col}")
    return table


def count_rows(records: list[dict], source: str, problems: list[str]) -> list[dict]:
    """One row per raw record: the totals Steam reports for that window and filter setting."""
    rows = []
    for r in records:
        resp = r["body"]["response"]
        qs = resp.get("query_summary") or {}
        row = {"appid": r["appid"], "source": source, "label": r["label"],
               "window_start": _ts(r["params"]["date_range_start"]),
               "window_end": _ts(r["params"]["date_range_end"]),
               "offtopic_filter": r["offtopic_filter"],
               "total_reviews": qs.get("total_reviews"), "total_positive": qs.get("total_positive"),
               "total_negative": qs.get("total_negative"), "total_matching": resp.get("total_matching"),
               "review_score": qs.get("review_score"), "n_in_page": len(resp.get("reviews", [])),
               "fetched_at": _fetched(r)}
        if None in (row["total_reviews"], row["total_positive"], row["total_negative"]):
            problems.append(f"{r['appid']} {source} {r['label']}: query_summary without totals")
        elif row["total_positive"] + row["total_negative"] != row["total_reviews"]:
            problems.append(f"{r['appid']} {source} {r['label']}: positive + negative != total")
        rows.append(row)
    return rows


def _write_reviews(table: pa.Table, dest: Path, appid: int) -> None:
    ds.write_dataset(table, dest, format="parquet", partitioning=["appid", "month"], partitioning_flavor="hive",
                     existing_data_behavior="delete_matching", basename_template=f"part-{appid}-{{i}}.parquet")


def build_bronze(raw: Path, out: Path, salt: str, appids=None, log=print) -> list[str]:
    """Flatten every raw file (daily, weekly_valve, daily_valve, deep). Returns the problems found.

    Each file is read once, so counts and reviews agree even while the crawler is still appending."""
    problems: list[str] = []
    full = not appids
    if full:   # every configured game plus every game with a daily raw file (screened Valve games)
        appids = sorted(set(ALL_GAMES) | {int(p.stem) for p in (raw / "daily").glob("*.jsonl") if p.stem.isdigit()})
    # bronze reviews come only from raw: drop the old ones first, so no partition of an older run (another
    # salt, months no longer in raw) survives a rebuild
    for sub in ("sample_reviews", "deep_reviews"):
        for d in [out / "bronze" / sub] if full else [out / "bronze" / sub / f"appid={a}" for a in appids]:
            shutil.rmtree(d, ignore_errors=True)
    counts = []
    for appid in appids:
        daily = raw / "daily" / f"{appid}.jsonl"
        if daily.exists():
            records = list(read_raw(daily))
            counts += count_rows(records, "daily", problems)
            table = sample_table(records, salt, problems, daily.name)
            _write_reviews(table, out / "bronze" / "sample_reviews", appid)
            log(f"{appid}: {table.num_rows:,} sample reviews")
        for source in ("weekly_valve", "daily_valve"):
            path = raw / source / f"{appid}.jsonl"
            if path.exists():
                counts += count_rows(list(read_raw(path)), source, problems)
        deep = raw / "deep" / f"{appid}.jsonl"
        if deep.exists():
            table = sample_table(list(read_raw(deep)), salt, problems, f"deep/{deep.name}")
            _write_reviews(table, out / "bronze" / "deep_reviews", appid)
            log(f"{appid}: {table.num_rows:,} deep reviews (negatives of incident and alert days)")
    if counts:
        c = pd.DataFrame(counts)
        for col in ["total_reviews", "total_positive", "total_negative", "total_matching", "review_score"]:
            c[col] = c[col].astype("Int64")
        c["appid"] = c["appid"].astype("int32")
        c["offtopic_filter"] = c["offtopic_filter"].astype("int8")
        c["n_in_page"] = c["n_in_page"].astype("int16")
        (out / "bronze").mkdir(parents=True, exist_ok=True)
        c.to_parquet(out / "bronze" / "day_counts.parquet", index=False)
    return problems


# ---------------------------------------------------------------- silver

def build_silver(out: Path, log=print) -> list[str]:
    """Daily series, Valve's weekly comparison and the cleaned sample reviews."""
    problems: list[str] = []
    names = game_names(out)
    counts = pd.read_parquet(out / "bronze" / "day_counts.parquet")
    (out / "silver").mkdir(parents=True, exist_ok=True)
    # drop what this function wrote last time (and only that: 04_detector's outputs live here too), so a
    # rebuild without, say, round 1's weekly Valve files does not leave the old table behind
    for name in ("valve_weekly.parquet", "valve_daily.parquet"):
        (out / "silver" / name).unlink(missing_ok=True)
    for name in ("reviews", "deep_reviews"):
        shutil.rmtree(out / "silver" / name, ignore_errors=True)

    # daily series: off-topic reviews included (filter off), one row per game and UTC day
    d = counts[(counts.source == "daily") & (counts.offtopic_filter == 0)].copy()
    d = d.sort_values("fetched_at").drop_duplicates(["appid", "label"], keep="last")
    series = pd.DataFrame({
        "appid": d.appid.astype("int32"),
        "game": d.appid.map(names).astype("string"),
        "core": d.appid.isin(list(CORE_GAMES)),
        "role": d.appid.map(role).astype("string"),
        "day": pd.to_datetime(d.label),
        "n": d.total_reviews.astype("int64"),
        "positive": d.total_positive.astype("int64"),
        "negative": d.total_negative.astype("int64"),
        "sample_n": d.n_in_page.astype("int16"),
    }).sort_values(["appid", "day"]).reset_index(drop=True)
    series["share_neg"] = (series.negative / series.n.where(series.n > 0)).astype("float64")
    # a game's series starts on its first day with a review: windows crawled before a release (Valve
    # windows start 60 days before a period) would give the detector a baseline of zeros, so a launch
    # would look "warm" instead of going to the cold-start rule (plan D4)
    first = series[series.n > 0].groupby("appid").day.min()
    before = len(series)
    series = series[series.day >= series.appid.map(first)].reset_index(drop=True)
    if len(series) < before:
        log(f"daily_series: {before - len(series):,} game-days before the first review dropped")
    for appid, g in series[series.core].groupby("appid"):     # full history only for the core games;
        expected = (g.day.max() - g.day.min()).days + 1       # the others are windows, gaps are expected
        if len(g) != expected:
            problems.append(f"{appid}: {expected - len(g)} days missing in the daily series")
    series.to_parquet(out / "silver" / "daily_series.parquet", index=False)
    log(f"daily_series: {len(series):,} game-days, {series.n.sum():,} reviews")

    # Valve's off-topic filter: totals with the filter off (0) and on (1), fetched back to back
    for source, key, name in (("weekly_valve", "week", "valve_weekly"), ("daily_valve", "day", "valve_daily")):
        w = counts[counts.source == source]
        if not len(w):
            continue
        p = w.pivot_table(index=["appid", "label"], columns="offtopic_filter",
                          values=["total_reviews", "total_negative"], aggfunc="last")
        if ("total_reviews", 1) not in p.columns:
            continue
        valve = pd.DataFrame({
            "n_all": p[("total_reviews", 0)], "n_filtered": p[("total_reviews", 1)],
            "neg_all": p[("total_negative", 0)], "neg_filtered": p[("total_negative", 1)],
        }).reset_index().rename(columns={"label": key})
        valve[key] = pd.to_datetime(valve[key])
        valve["game"] = valve.appid.map(names).astype("string")
        valve["removed"] = valve.n_all - valve.n_filtered
        valve.to_parquet(out / "silver" / f"{name}.parquet", index=False)
        log(f"{name}: {len(valve):,} {key}s, {int((valve.removed > 0).sum())} with reviews removed")

    # sample reviews and deep samples: dedup, cleaned text only, derived columns
    for bronze_name, silver_name in (("sample_reviews", "reviews"), ("deep_reviews", "deep_reviews")):
        src = out / "bronze" / bronze_name
        if not src.exists():
            continue
        dataset = ds.dataset(src, format="parquet", partitioning="hive")
        appids = sorted({int(x) for x in dataset.to_table(columns=["appid"]).column("appid").to_pylist()})
        for appid in appids:
            r = dataset.to_table(filter=ds.field("appid") == appid).to_pandas()
            before = len(r)
            if bronze_name == "sample_reviews":
                expected = int(series.loc[series.appid == appid, "sample_n"].sum())
                if before != expected:
                    problems.append(f"{appid}: {before:,} sample reviews in bronze but {expected:,} in the daily pages")
            r = r.sort_values("fetched_at").drop_duplicates("review_id", keep="last")
            if len(r) < before:
                problems.append(f"{appid} {silver_name}: {before - len(r)} duplicated review ids dropped")
            r = _silver_reviews(r)
            dest = out / "silver" / silver_name / f"appid={appid}"
            dest.mkdir(parents=True, exist_ok=True)
            r.drop(columns=["appid"]).to_parquet(dest / "part-0.parquet", index=False)
            log(f"{appid}: {len(r):,} silver {silver_name.replace('_', ' ')}")
    return problems


def _silver_reviews(r: pd.DataFrame) -> pd.DataFrame:
    """Cleaned text only (the raw text is dropped) and the derived columns used downstream."""
    text = r.pop("review").astype("string")
    r["review_clean"] = text.map(clean_text, na_action="ignore").astype("string")
    r["text_len"] = text.str.len().astype("Int32")
    r["is_short"] = (r.review_clean.str.len() < 20).astype("boolean")
    r["symbol_share"] = (text.str.count(r"[^\w\s]") / r.text_len.clip(lower=1)).astype("Float32")
    r["edited"] = (r.updated - r.created).dt.total_seconds() > 60
    r["language"] = r.language.astype("category")
    return r.drop(columns=["month"]).sort_values("created").reset_index(drop=True)


def read_silver_reviews(out: Path, columns=None, name: str = "reviews") -> pd.DataFrame:
    """Silver reviews (name="reviews": daily samples; "deep_reviews": negatives of incident and alert
    days), with `appid` restored from the partition folders."""
    return ds.dataset(out / "silver" / name, format="parquet", partitioning="hive").to_table(columns=columns).to_pandas()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Raw → bronze → silver (plan section 3).")
    ap.add_argument("--data", type=Path, help="folder with raw/ (default: radar.config.data_dir())")
    ap.add_argument("--out", type=Path, help="folder for bronze/ and silver/ (default: same as --data)")
    ap.add_argument("--appid", type=int, nargs="+", help="only these games (default: all)")
    ap.add_argument("--lenient", action="store_true", help="report problems instead of stopping")
    args = ap.parse_args(argv)
    root = args.data or data_dir()
    out = args.out or root
    salt = load_salt()
    print(f"salt fingerprint {salt_fingerprint(salt)} (must be the same for the three of us)")
    problems = build_bronze(root / "raw", out, salt, args.appid)
    problems += build_silver(out)
    for p in problems[:50]:
        print("PROBLEM", p)
    print(f"{len(problems)} problems")
    if problems and not args.lenient:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
