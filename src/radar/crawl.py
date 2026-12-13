"""Resumable crawler for the Steam review API (docs/plan.md, section 3).

Each call asks for one date window of one game. `GetAppReviews` filters on the creation time of
the review, and its `query_summary` gives the totals of the window, so one call per UTC day gives
the exact daily counts plus the 100 most recent reviews of that day.

Each response is appended, as received, to a JSON-lines file together with the request and the
fetch time: the raw layer is never modified. Windows already in the file are skipped, so a run can
be stopped and restarted at any moment.

Run from the repository root (PowerShell: `$env:PYTHONPATH = "src"` first):

    python -m radar.crawl all                      # the overnight sequence of plan section 3
    python -m radar.crawl daily --appid 553850 --first 2024-04-20 --last 2024-05-10
"""
from __future__ import annotations

import argparse
import json
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Iterator

import requests

from radar import valve
from radar.config import (ALL_GAMES, CONTROL_GAMES, CORE_GAMES, EXTRA_GAMES, STEAMSPY_LISTS, VALVE_LEAF_DAYS,
                          VALVE_MIN_DAY, VALVE_SPLIT_MIN, VALVE_MIN_PERIOD, VALVE_WINDOW, LAST_DAY, data_dir)

API = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"
BASE_PARAMS = {
    "filter": 1,           # most recent first: needed to page through a window to its end
    "review_type": 0,      # all votes
    "purchase_type": 1,    # all purchase types
    "languages[0]": "all",
    "day_range": 0,
}
EPOCH = date(2010, 1, 1)   # before the first review of any of our games

Window = tuple[int, int, str]   # (start, end, label): Unix seconds, both ends included


class CrawlError(RuntimeError):
    """The API answered something we must not store: a redirect, or repeated failures."""


# ---------------------------------------------------------------- windows

def utc_ts(d: date) -> int:
    """Unix time of 00:00 UTC on day d."""
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp())


def day_windows(first: date, last: date) -> list[Window]:
    """One window per UTC day from first to last, both included. Label = the day."""
    days = [first + timedelta(i) for i in range((last - first).days + 1)]
    return [(utc_ts(d), utc_ts(d + timedelta(1)) - 1, d.isoformat()) for d in days]


def week_windows(first: date, last: date) -> list[Window]:
    """Consecutive 7-day windows from first; the last one stops at last. Label = its first day."""
    out, d = [], first
    while d <= last:
        end = min(d + timedelta(6), last)
        out.append((utc_ts(d), utc_ts(end + timedelta(1)) - 1, d.isoformat()))
        d = end + timedelta(1)
    return out


def window_params(appid: int, start: int, end: int, offtopic: int, num_per_page: int,
                  review_type: int = 0, cursor: str | None = None) -> dict:
    """Request for one window. offtopic=0 includes Valve's off-topic reviews, 1 removes them.
    review_type: 0 all, 1 positive, 2 negative. cursor: for the next page of the same window."""
    p = {"appid": appid, **BASE_PARAMS, "num_per_page": num_per_page,
         "filter_offtopic_activity": offtopic, "date_range_start": start, "date_range_end": end}
    p["review_type"] = review_type
    if cursor:
        p["cursor"] = cursor
    return p


def hour_windows(day: date, hours: int = 6) -> list[Window]:
    """The UTC day split into windows of `hours`. Label = YYYY-MM-DDTHH."""
    s = utc_ts(day)
    return [(s + h * 3600, s + (h + hours) * 3600 - 1, f"{day.isoformat()}T{h:02d}") for h in range(0, 24, hours)]


# ---------------------------------------------------------------- HTTP

class Client:
    """Polite GET: `pause` seconds after every successful call, retries with backoff.

    A redirect is an error (the retired /appreviews endpoint redirected to the store home), and so
    is a body without a `response` object after every retry: nothing of that is stored.
    """

    def __init__(self, pause: float = 1.0, retries: int = 5, session: requests.Session | None = None,
                 wait: Callable[[float], None] = time.sleep, log: Callable[[str], None] = print):
        self.pause, self.retries, self.wait, self.log = pause, retries, wait, log
        self.session = session or requests.Session()
        self.calls = 0

    def get(self, params: dict) -> dict:
        for attempt in range(1, self.retries + 1):
            self.calls += 1
            try:
                r = self.session.get(API, params=params, timeout=30, allow_redirects=False)
            except requests.RequestException as e:
                self.log(f"  network error {e!r}, retry {attempt}")
                self.wait(5 * attempt)
                continue
            if 300 <= r.status_code < 400:
                raise CrawlError(f"HTTP {r.status_code} redirect to {r.headers.get('location')!r}")
            if r.status_code == 429:
                self.log(f"  rate limited (429), waiting {30 * attempt} s")
                self.wait(30 * attempt)
                continue
            if r.status_code != 200:
                self.log(f"  HTTP {r.status_code}, retry {attempt}")
                self.wait(5 * attempt)
                continue
            try:
                body = r.json()
            except ValueError:
                body = None
            if not isinstance(body, dict) or not isinstance(body.get("response"), dict):
                self.log(f"  unexpected body {r.text[:120]!r}, retry {attempt}")
                self.wait(5 * attempt)
                continue
            self.wait(self.pause)
            return body
        raise CrawlError(f"gave up after {self.retries} attempts: {params}")


# ---------------------------------------------------------------- raw files

def repair_tail(path: Path, block: int = 1 << 20) -> None:
    """Cut a last line left half-written by an interrupted run, so appends start on a clean line."""
    if not path.exists() or path.stat().st_size == 0:
        return
    with path.open("rb+") as f:
        size = f.seek(0, os.SEEK_END)
        f.seek(size - 1)
        if f.read(1) == b"\n":
            return
        pos = size
        while pos > 0:                         # search backwards for the last complete line
            start = max(0, pos - block)
            f.seek(start)
            chunk = f.read(pos - start)
            i = chunk.rfind(b"\n")
            if i >= 0:
                f.truncate(start + i + 1)
                return
            pos = start
        f.truncate(0)


def read_raw(path: Path) -> Iterator[dict]:
    """Records of a raw file. Only the last line may be cut (interrupted write); it is skipped."""
    if not path.exists():
        return
    with path.open(encoding="utf-8") as f:
        prev = None
        for line in f:
            if prev is not None:
                yield json.loads(prev)         # not the last line: must be valid
            prev = line if line.strip() else None
        if prev is not None:
            try:
                yield json.loads(prev)
            except json.JSONDecodeError:
                pass


def crawl_windows(client: Client, appid: int, windows: Iterable[Window], path: Path,
                  offtopic: tuple[int, ...] = (0,), num_per_page: int = 100,
                  log: Callable[[str], None] = print) -> int:
    """Fetch every (window, off-topic setting) not yet in `path`. Returns the number of new records."""
    path.parent.mkdir(parents=True, exist_ok=True)
    repair_tail(path)
    done = {(r["label"], r["offtopic_filter"]) for r in read_raw(path)}
    todo = [(w, off) for w in windows for off in offtopic if (w[2], off) not in done]
    log(f"{appid}: {len(done)} windows already in {path.parent.name}/{path.name}, {len(todo)} to fetch")
    t0 = time.time()
    with path.open("a", encoding="utf-8", newline="\n") as f:
        for i, ((start, end, label), off) in enumerate(todo, 1):
            params = window_params(appid, start, end, off, num_per_page)
            body = client.get(params)
            record = {"appid": appid, "label": label, "offtopic_filter": off, "params": params,
                      "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "body": body}
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
            if i % 100 == 0 or i == len(todo):
                left = (time.time() - t0) / i * (len(todo) - i) / 60
                log(f"  {appid}: {i:,}/{len(todo):,} done (last {label}), about {left:.0f} min left")
    return len(todo)


def crawl_pages(client: Client, appid: int, windows: Iterable[Window], path: Path, review_type: int = 2,
                max_pages: int = 5, num_per_page: int = 100, log: Callable[[str], None] = print) -> int:
    """Up to `max_pages` pages of each window, following the cursor (off-topic reviews included).

    One record per page, with its `page` number; a window is finished when it has max_pages pages,
    a page came back short, or the cursor ended or repeated. Resumes from the last stored cursor."""
    path.parent.mkdir(parents=True, exist_ok=True)
    repair_tail(path)
    pages: dict[str, list[dict]] = {}
    for r in read_raw(path):
        pages.setdefault(r["label"], []).append(r)
    new = 0
    with path.open("a", encoding="utf-8", newline="\n") as f:
        for start, end, label in windows:
            have = sorted(pages.get(label, []), key=lambda r: r["page"])
            cursors = [r["body"]["response"].get("cursor") for r in have]
            while len(have) < max_pages:
                if have:
                    last = have[-1]["body"]["response"]
                    if len(last.get("reviews", [])) < num_per_page or not last.get("cursor") \
                            or last.get("cursor") in cursors[:-1]:
                        break
                cursor = have[-1]["body"]["response"]["cursor"] if have else "*"
                params = window_params(appid, start, end, 0, num_per_page, review_type, cursor)
                body = client.get(params)
                record = {"appid": appid, "label": label, "offtopic_filter": 0, "page": len(have), "params": params,
                          "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "body": body}
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                f.flush()
                have.append(record)
                cursors.append(body["response"].get("cursor"))
                new += 1
    log(f"{appid}: {new} new pages in {path.parent.name}/{path.name}")
    return new


def valve_weeks(path: Path) -> list[tuple[date, date, int]]:
    """Weeks of a weekly_valve raw file where Valve's filter removed reviews: (first day, last day, removed)."""
    totals: dict[str, dict[int, tuple[int, int, int]]] = {}
    for r in read_raw(path):
        p = r["params"]
        totals.setdefault(r["label"], {})[r["offtopic_filter"]] = (
            int(r["body"]["response"].get("total_matching") or 0), p["date_range_start"], p["date_range_end"])
    out = []
    for label, t in sorted(totals.items()):
        if 0 in t and 1 in t and t[0][0] > t[1][0]:
            first = datetime.fromtimestamp(t[0][1], timezone.utc).date()
            last = datetime.fromtimestamp(t[0][2], timezone.utc).date()
            out.append((first, last, t[0][0] - t[1][0]))
    return out


def windows_for_days(days: Iterable[date]) -> list[Window]:
    """One daily window per date of an arbitrary set of days, in order."""
    return [(utc_ts(d), utc_ts(d + timedelta(1)) - 1, d.isoformat()) for d in sorted(set(days))]


# ---------------------------------------------------------------- Valve-flagged incidents (plan D13)

STEAMSPY = "https://steamspy.com/api.php"


def steamspy_list(session, name: str, wait: Callable[[float], None] = time.sleep, log=print,
                  retries: int = 4) -> dict:
    """One SteamSpy list. SteamSpy sometimes answers with an empty or HTML body (it did at 03:58 UTC on
    13 Dec 2026), so a non-JSON or empty answer is retried with a growing wait, then it is an error."""
    for attempt in range(1, retries + 1):
        try:
            r = session.get(STEAMSPY, params={"request": name}, timeout=60)
            if r.status_code == 200:
                body = r.json()
                if isinstance(body, dict) and body:
                    return body
                why = "empty body"
            else:
                why = f"HTTP {r.status_code}"
        except (requests.RequestException, ValueError) as e:       # a JSON decode error is a ValueError
            why = type(e).__name__
        log(f"  SteamSpy {name}: {why}, retry {attempt} in {60 * attempt} s")
        wait(60 * attempt)
    raise CrawlError(f"SteamSpy {name}: no usable answer after {retries} tries")


def screen_universe(root: Path, session=None, log=print, pause: float = 2.0,
                    wait: Callable[[float], None] = time.sleep) -> dict[int, str]:
    """The games to screen: SteamSpy's public top-100 lists plus every configured game. Saved once in
    raw/valve_screen/universe.json (with the date, the source URLs and each list's appids), so the screen
    is reproducible."""
    path = root / "raw" / "valve_screen" / "universe.json"
    if path.exists():
        return {int(a): n for a, n in json.loads(path.read_text(encoding="utf-8"))["games"].items()}
    s = session or requests.Session()
    games: dict[int, str] = {}
    lists: dict[str, list[int]] = {}
    for name in STEAMSPY_LISTS:
        body = steamspy_list(s, name, wait=wait, log=log)
        lists[name] = [int(a) for a in body]
        for appid, g in body.items():
            games.setdefault(int(appid), (g or {}).get("name") or str(appid))
        time.sleep(pause)
    from_steamspy = len(games)
    for appid, name in ALL_GAMES.items():
        games.setdefault(appid, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                "source": [f"{STEAMSPY}?request={n}" for n in STEAMSPY_LISTS],
                                "lists": lists,
                                "games": {str(a): n for a, n in games.items()}}, indent=1, ensure_ascii=False),
                    encoding="utf-8")
    log(f"screen universe: {len(games)} games = {from_steamspy} distinct in SteamSpy "
        f"{', '.join(STEAMSPY_LISTS)} + {len(games) - from_steamspy} of our own")
    return games


class RemovedCounter:
    """Reviews Valve's off-topic filter removed in a date window: the total with the filter off minus
    the total with it on, fetched back to back. Every call is stored in raw/valve_screen/<appid>.jsonl
    and reused, so the screen is resumable."""

    def __init__(self, client: Client, appid: int, path: Path):
        self.client, self.appid, self.path = client, appid, path
        path.parent.mkdir(parents=True, exist_ok=True)
        repair_tail(path)
        self.cache = {(r["label"], r["offtopic_filter"]): int(r["body"]["response"].get("total_matching") or 0)
                      for r in read_raw(path)}

    def total(self, first: date, last: date, off: int) -> int:
        label = f"{first.isoformat()}..{last.isoformat()}"
        if (label, off) not in self.cache:
            params = window_params(self.appid, utc_ts(first), utc_ts(last + timedelta(1)) - 1, off, 1)
            body = self.client.get(params)
            record = {"appid": self.appid, "label": label, "offtopic_filter": off, "params": params,
                      "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "body": body}
            with self.path.open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
            self.cache[(label, off)] = int(body["response"].get("total_matching") or 0)
        return self.cache[(label, off)]

    def removed(self, first: date, last: date) -> int:
        return self.total(first, last, 0) - self.total(first, last, 1)


def flagged_windows(counter: RemovedCounter, first: date, last: date, min_removed: int = VALVE_MIN_DAY,
                    split_min: int = VALVE_SPLIT_MIN, leaf_days: int = VALVE_LEAF_DAYS) -> list[tuple[date, date, int]]:
    """Windows of at most `leaf_days` days with at least `min_removed` reviews removed by Valve's filter.

    [first, last] is halved; a window longer than leaf_days is only split if it holds at least
    `split_min` removed reviews (a wave of >= 2 * split_min split in two leaves one half with >= split_min,
    so scattered noise is not followed down). Every flagged window is then extended to its neighbouring
    leaf_days windows while they are flagged, to recover the whole wave."""
    found = []
    stack = [(first, last)]
    while stack:
        a, b = stack.pop()
        r = counter.removed(a, b)
        if (b - a).days + 1 <= leaf_days:
            if r >= min_removed:
                found.append((a, b, r))
            continue
        if r < split_min:
            continue
        mid = a + timedelta((b - a).days // 2)
        stack += [(mid + timedelta(1), b), (a, mid)]
    out = sorted(found)

    def free(a, b):
        return a >= first and b <= last and all(b < x or a > y for x, y, _ in out)

    for a, b, _ in sorted(found):
        x = a                                        # extend to the left
        while free(x - timedelta(leaf_days), x - timedelta(1)):
            la, lb = x - timedelta(leaf_days), x - timedelta(1)
            r = counter.removed(la, lb)
            if r < min_removed:
                break
            out.append((la, lb, r))
            x = la
        y = b                                        # extend to the right
        while free(y + timedelta(1), y + timedelta(leaf_days)):
            ra, rb = y + timedelta(1), y + timedelta(leaf_days)
            r = counter.removed(ra, rb)
            if r < min_removed:
                break
            out.append((ra, rb, r))
            y = rb
    return sorted(out)


def valve_periods(counter: RemovedCounter, windows: list[tuple[date, date, int]], min_period: int = VALVE_MIN_PERIOD,
                  min_day: int = VALVE_MIN_DAY, max_gap: int = VALVE_LEAF_DAYS) -> list[dict]:
    """Flagged windows less than a week apart form a period; periods with fewer than `min_period` removed
    reviews are dropped. A kept period starts on the first day with at least `min_day` removed reviews,
    scanning its windows day by day from the first one, and ends on the last such day, scanning from
    the last window (if no day reaches min_day, the first and last days with any removed review)."""
    groups: list[list[tuple[date, date, int]]] = []
    for w in sorted(windows):
        if groups and (w[0] - groups[-1][-1][1]).days <= max_gap:
            groups[-1].append(w)
        else:
            groups.append([w])

    def days_of(w):
        return [w[0] + timedelta(i) for i in range((w[1] - w[0]).days + 1)]

    periods = []
    for g in groups:
        removed = sum(w[2] for w in g)
        if removed < min_period:
            continue
        seen: dict[date, int] = {}
        start = end = None
        for w in g:                                  # forwards, until a strong day is found
            for d in days_of(w):
                seen[d] = counter.removed(d, d)
                if seen[d] >= min_day:
                    start = d
                    break
            if start:
                break
        for w in reversed(g):                        # backwards, until a strong day is found
            for d in reversed(days_of(w)):
                seen.setdefault(d, counter.removed(d, d))
                if seen[d] >= min_day:
                    end = d
                    break
            if end:
                break
        if start is None:                            # no single day reaches min_day
            weak = sorted(d for d, r in seen.items() if r > 0) or [g[0][0], g[-1][1]]
            start, end = weak[0], weak[-1]
        periods.append({"start": start, "end": end, "removed": removed, "windows_flagged": len(g)})
    return periods


def job_valve_screen(client, root, last, log=print):
    """Screen every game of the universe for Valve-flagged periods -> labels/valve_periods.csv (in the data folder)."""
    import csv
    games = screen_universe(root, log=log)
    rows = []
    for i, (appid, name) in enumerate(games.items(), 1):
        counter = RemovedCounter(client, appid, root / "raw" / "valve_screen" / f"{appid}.jsonl")
        total = counter.removed(EPOCH, last)
        if total >= VALVE_MIN_PERIOD:
            periods = valve_periods(counter, flagged_windows(counter, EPOCH, last))
            for p in periods:
                rows.append({"appid": appid, "game": name, "start_day": p["start"].isoformat(),
                             "end_day": p["end"].isoformat(), "days": (p["end"] - p["start"]).days + 1,
                             "windows_flagged": p["windows_flagged"], "removed": p["removed"],
                             "removed_all_time": total})
            log(f"  {name} ({appid}): {total:,} removed, {len(periods)} periods")
        if i % 25 == 0:
            log(f"  screened {i}/{len(games)} games")
    out = root / "labels" / "valve_periods.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["appid", "game", "start_day", "end_day", "days", "windows_flagged",
                                          "removed", "removed_all_time"])
        w.writeheader()
        w.writerows(rows)
    log(f"valve screen: {len(rows)} periods in {len({r['appid'] for r in rows})} games -> {out}")


def job_valve_windows(client, root, last, log=print, events=None):
    """Daily series from 60 days before to 14 days after every Valve period (VALVE_WINDOW) (games without full history),
    and the list of period days for the deep samples (work/deep_days_valve.csv). Plan D15: store-wide periods
    are skipped, and a period longer than 30 days is cut to its first 30 days."""
    import csv
    path = root / "labels" / "valve_periods.csv"
    with path.open(encoding="utf-8") as f:
        marked = valve.mark_periods(list(csv.DictReader(f)), valve.load_events() if events is None else events)
    periods = [p for p in marked if not p["store_wide"]]
    before, after = VALVE_WINDOW
    days: dict[int, set[date]] = {}
    deep = []
    for p in periods:
        appid, s, e = int(p["appid"]), date.fromisoformat(p["start_day"]), date.fromisoformat(p["incident_end_day"])
        lo, hi = max(EPOCH, s - timedelta(before)), min(last, e + timedelta(after))
        days.setdefault(appid, set()).update(lo + timedelta(i) for i in range((hi - lo).days + 1))
        deep += [{"appid": appid, "day": d.isoformat(), "period": f"{appid}_{s:%Y%m%d}"}
                 for d in (s - timedelta(1) + timedelta(i) for i in range(min((e - s).days + 3, 7)))]
    for appid, ds in days.items():
        if appid in CORE_GAMES:            # full history already crawled
            continue
        crawl_windows(client, appid, windows_for_days(ds), root / "raw" / "daily" / f"{appid}.jsonl", (0,), 100, log)
    out = root / "work" / "deep_days_valve.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["appid", "day", "period"])
        w.writeheader()
        w.writerows(deep)
    log(f"valve windows: {len(periods)} periods ({len(marked) - len(periods)} store-wide skipped, plan D15), "
        f"{len(deep)} days for the deep samples -> {out}")


# ---------------------------------------------------------------- first review day

def window_total(client: Client, appid: int, start: int, end: int) -> int:
    """Number of reviews created in [start, end], off-topic ones included."""
    resp = client.get(window_params(appid, start, end, 0, 1))["response"]
    return int(resp.get("total_matching") or resp.get("query_summary", {}).get("total_reviews") or 0)


def first_review_day(client: Client, appid: int, last: date, lo: date = EPOCH) -> date:
    """Earliest UTC day with a review, by binary search on the reviews created in [lo, mid]."""
    start = utc_ts(lo)
    if window_total(client, appid, start, utc_ts(last + timedelta(1)) - 1) == 0:
        raise CrawlError(f"{appid}: no reviews up to {last}")
    a, b = lo, last
    while a < b:
        mid = a + timedelta((b - a).days // 2)
        if window_total(client, appid, start, utc_ts(mid + timedelta(1)) - 1) > 0:
            b = mid
        else:
            a = mid + timedelta(1)
    return a


def first_days(client: Client, root: Path, appids: Iterable[int], last: date, log=print) -> dict[int, date]:
    """First review day per game, cached in raw/first_day.json (it does not change)."""
    path = root / "raw" / "first_day.json"
    cache = json.loads(path.read_text()) if path.exists() else {}
    for appid in appids:
        if str(appid) not in cache:
            cache[str(appid)] = first_review_day(client, appid, last).isoformat()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(cache, indent=1))
            log(f"{appid}: first review on {cache[str(appid)]}")
    return {a: date.fromisoformat(cache[str(a)]) for a in appids}


# ---------------------------------------------------------------- checks

def check_daily(path: Path, first: date | None = None, last: date | None = None) -> dict:
    """Quick checks of a daily raw file: one record per day, no gaps, reviews inside their day."""
    labels, total, stored, outside, short = [], 0, 0, 0, 0
    for r in read_raw(path):
        resp = r["body"]["response"]
        reviews = resp.get("reviews", [])
        n = int(resp.get("total_matching") or 0)
        s, e = r["params"]["date_range_start"], r["params"]["date_range_end"]
        labels.append(r["label"])
        total += n
        stored += len(reviews)
        outside += sum(not s <= v["timestamp_created"] <= e for v in reviews)
        short += len(reviews) < min(n, r["params"]["num_per_page"])
    if not labels:
        return {"records": 0}
    first = first or date.fromisoformat(min(labels))
    last = last or date.fromisoformat(max(labels))
    expected = {w[2] for w in day_windows(first, last)}
    return {"records": len(labels), "first": min(labels), "last": max(labels),
            "duplicate_days": len(labels) - len(set(labels)), "missing_days": len(expected - set(labels)),
            "reviews_in_days": total, "reviews_stored": stored,
            "reviews_outside_their_day": outside, "pages_shorter_than_expected": short}


# ---------------------------------------------------------------- jobs

def job_daily(client, root, appids, last, first=None, log=print):
    starts = {a: first for a in appids} if first else first_days(client, root, appids, last, log)
    for appid in appids:
        crawl_windows(client, appid, day_windows(starts[appid], last),
                      root / "raw" / "daily" / f"{appid}.jsonl", (0,), 100, log)


def job_extra(client, root, appids=None, log=print, games=None):
    """Daily windows of the extra games (or, with games=CONTROL_GAMES, of the store-wide controls)."""
    for appid, (name, a, b) in (games if games is not None else EXTRA_GAMES).items():
        if appids is None or appid in appids:
            crawl_windows(client, appid, day_windows(date.fromisoformat(a), date.fromisoformat(b)),
                          root / "raw" / "daily" / f"{appid}.jsonl", (0,), 100, log)


def job_weekly_valve(client, root, appids, last, first=None, log=print):
    starts = {a: first for a in appids} if first else first_days(client, root, appids, last, log)
    for appid in appids:
        crawl_windows(client, appid, week_windows(starts[appid], last),
                      root / "raw" / "weekly_valve" / f"{appid}.jsonl", (0, 1), 1, log)


def job_valve_days(client, root, appids, log=print):
    """Day by day, filter off and on, inside every week where Valve removed reviews (plan D2)."""
    for appid in appids:
        weekly = root / "raw" / "weekly_valve" / f"{appid}.jsonl"
        weeks = valve_weeks(weekly) if weekly.exists() else []
        log(f"{appid}: {len(weeks)} weeks with reviews removed by Valve")
        windows = [w for first, last, _ in weeks for w in day_windows(first, last)]
        crawl_windows(client, appid, windows, root / "raw" / "daily_valve" / f"{appid}.jsonl", (0, 1), 1, log)


def job_deep(client, root, days_file: Path, log=print):
    """Negatives of incident and alert days (plan section 3): a CSV with columns appid, day."""
    import csv
    wanted: dict[int, set[date]] = {}
    with Path(days_file).open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            wanted.setdefault(int(row["appid"]), set()).add(date.fromisoformat(row["day"][:10]))
    for appid, days in wanted.items():
        windows = [w for d in sorted(days) for w in hour_windows(d)]
        crawl_pages(client, appid, windows, root / "raw" / "deep" / f"{appid}.jsonl", log=log)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Resumable crawl of Steam reviews by date window (plan section 3).")
    ap.add_argument("job", choices=["daily", "extra", "weekly-valve", "all", "valve-days", "deep", "controls",
                                    "valve-screen", "valve-windows"],
                    help="all = daily (core games), weekly-valve, then extra; valve-days needs weekly-valve; "
                         "deep needs --days-file; valve-windows needs valve-screen")
    ap.add_argument("--days-file", type=Path, help="deep: CSV with columns appid, day")
    ap.add_argument("--appid", type=int, nargs="+", help="only these games (default: the six core games)")
    ap.add_argument("--first", type=date.fromisoformat, help="first day (default: each game's first review)")
    ap.add_argument("--last", type=date.fromisoformat, default=date.fromisoformat(LAST_DAY),
                    help=f"last day, UTC (default: {LAST_DAY}, the last complete day of our data)")
    ap.add_argument("--data", type=Path, help="data folder (default: radar.config.data_dir())")
    ap.add_argument("--pause", type=float, default=1.0, help="seconds between calls (default 1)")
    args = ap.parse_args(argv)

    root = args.data or data_dir()
    (root / "logs").mkdir(parents=True, exist_ok=True)
    logfile = (root / "logs" / f"crawl_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.log").open("a", encoding="utf-8")

    def log(msg: str) -> None:
        line = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} {msg}"
        print(line, flush=True)
        logfile.write(line + "\n")
        logfile.flush()

    client = Client(pause=args.pause, log=log)
    core = args.appid or list(CORE_GAMES)
    log(f"job={args.job} games={core} first={args.first} last={args.last} data={root}")
    t0 = time.time()
    if args.job in ("daily", "all"):
        job_daily(client, root, core, args.last, args.first, log)
    if args.job in ("weekly-valve", "all"):
        job_weekly_valve(client, root, core, args.last, args.first, log)
    if args.job in ("extra", "all"):
        job_extra(client, root, args.appid if args.job == "extra" else None, log)
    if args.job == "valve-days":
        job_valve_days(client, root, core, log)
    if args.job == "deep":
        if not args.days_file:
            ap.error("deep needs --days-file")
        job_deep(client, root, args.days_file, log)
    if args.job == "controls":
        job_extra(client, root, args.appid, log, games=CONTROL_GAMES)
    if args.job == "valve-screen":
        job_valve_screen(client, root, args.last, log)
    if args.job == "valve-windows":
        job_valve_windows(client, root, args.last, log)
    log(f"finished: {client.calls:,} calls in {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
