"""Exploratory tests for the note to Valve (docs/plan.md, "After the delivery"). No review data, no hand labels.

python -m radar.note news    developer announcements of every game with an alert episode -> data/work/dev_news/
python -m radar.note totals  review totals of Valve's periods, filter off and on -> note/removed.csv (counts only)
python -m radar.note run     tests A and B (C and D once the totals exist) -> note/results.json
python -m radar.note page    note/page.html + the saved results -> note/site/index.html
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
NEWS = REPO / "data" / "work" / "dev_news"
DAY = pd.Timedelta(1, "D")
# the waves that the page replays: key, game, first day shown, last day shown, start of the wave
REPLAY = [("a", 553850, "2024-04-22", "2024-05-12", "2024-05-03"), ("b", 553850, "2024-07-30", "2024-08-14", "2024-08-06"),
          ("c", 1091500, "2022-02-21", "2022-03-13", "2022-02-27")]
KEPT = ["hd2_psn_2024", "ow2_launch_2023", "bg3_tga_2024"]
# made-up reviews: text, translation, answer of the labelling guide (docs/plan.md, section 5), topic
CARDS = [("Crashes to desktop every time I join a friend.", "", True, "performance"),
         ("Best co-op in years. Thumbs down until they drop the extra account.", "", False, "account_drm"),
         ("\u670d\u52a1\u5668\u53c8\u5d29\u4e86", "The servers are down again", True, "servers"),
         ("Nothing wrong with the game. You just can't buy it in my country any more.", "", False, "publisher_external"),
         ("They nerfed every fun weapon. Why bother?", "", True, "content_design")]


def window_days(events: pd.DataFrame, margin: int = 1) -> pd.DatetimeIndex:
    """Every day in [start - margin, end + margin] of some event."""
    days = [pd.date_range(e.start_day - margin * DAY, e.end_day + margin * DAY) for e in events.itertuples()]
    return pd.DatetimeIndex(np.unique(np.concatenate([d.values for d in days])))


def upper_tail(p, k: int) -> float:
    """P(X >= k) for X = sum of independent Bernoulli(p_i) (Poisson-binomial), exact."""
    dist = np.array([1.0])
    for q in p:
        dist = np.convolve(dist, [1 - q, q])
    return float(dist[k:].sum())


def clusters(starts, gap: int = 3) -> list[pd.Timestamp]:
    """First start of each cluster: a start within `gap` days of the previous one joins its cluster."""
    out, last = [], None
    for s in sorted(starts):
        if last is None or (s - last).days > gap:
            out.append(s)
        last = s
    return out


def against_calendar(starts, events: pd.DataFrame) -> dict:
    """How many starts fall in an event window, against any day of the same year inside the event list."""
    cover = pd.date_range(events.start_day.min(), events.end_day.max())
    inside = pd.Series(cover.isin(window_days(events)), index=cover)
    rate = inside.groupby(inside.index.year).mean()
    starts = [s for s in starts if cover[0] <= s <= cover[-1]]
    p = np.array([rate[s.year] for s in starts])
    hit = int(sum(bool(inside[s]) for s in starts))
    return {"units": len(starts), "in a window": hit, "share": hit / len(starts), "expected by chance": float(p.sum()),
            "p": upper_tail(p, hit)}


def test_a(periods: pd.DataFrame, events: pd.DataFrame) -> dict:
    drop = {g: against_calendar(clusters(d.start_day), events)
            for g, d in ((g, periods[periods.game != g]) for g in sorted(periods.game.unique()))}
    worst = max(drop, key=lambda g: drop[g]["p"])
    primary = against_calendar(clusters(periods.start_day), events)
    return {"primary: clusters": primary, "every period": against_calendar(periods.start_day, events),
            "largest p leaving one game out": {"game": worst, **drop[worst]},
            "claim allowed": bool(primary["p"] < .05 and drop[worst]["p"] < .05)}


def explained(days: pd.DatetimeIndex, windows: pd.DatetimeIndex, news: pd.DatetimeIndex) -> np.ndarray:
    """In an event window, or a developer announcement on that day or in the two days before."""
    near = np.zeros(len(days), bool)
    for lag in range(3):
        near |= (days - lag * DAY).isin(news)
    return days.isin(windows) | near


def random_days(ep, busy: list[tuple], first: pd.Timestamp, last: pd.Timestamp, rng, n: int = 200) -> pd.DatetimeIndex:
    """Up to n days within 180 days of the episode, 14 or more days from every busy interval, in [first, last]."""
    days = pd.date_range(max(ep.start - 180 * DAY, first), min(ep.start + 180 * DAY, last))
    ok = np.ones(len(days), bool)
    for a, b in busy:
        ok &= (days < a - 13 * DAY) | (days > b + 13 * DAY)
    days = days[ok]
    return days if len(days) <= n else days[np.sort(rng.choice(len(days), n, replace=False))]


def test_b(episodes: pd.DataFrame, incidents: pd.DataFrame, events: pd.DataFrame, news: dict, last: pd.Timestamp,
           seed: int = 42) -> tuple[dict, pd.DataFrame]:
    """`episodes`: every alert episode with `outside` (not overlapping a listed incident); `news`: appid -> days."""
    rng, windows, rows = np.random.default_rng(seed), window_days(events), []
    for ep in episodes[episodes.outside].itertuples():
        own = news[ep.appid]
        busy = list(episodes[episodes.appid == ep.appid][["start", "end"]].itertuples(index=False, name=None)) + \
            list(incidents[incidents.appid == ep.appid][["start_day", "end_day"]].itertuples(index=False, name=None))
        days = random_days(ep, busy, own.min() if len(own) else last, last, rng)
        one = pd.DatetimeIndex([ep.start])
        rows.append({"episode_id": ep.episode_id, "explained": bool(explained(one, windows, own)[0]),
                     "event": bool(one.isin(windows)[0]), "random days": len(days),
                     "expected": float(explained(days, windows, own).mean()) if len(days) else np.nan})
    per = pd.DataFrame(rows)
    used = per[per["random days"] >= 20]
    k, exp = int(used.explained.sum()), float(used.expected.sum())
    p = upper_tail(used.expected, k)
    return {"episodes": len(per), "with at least 20 random days": len(used), "explained": k, "share": k / len(used),
            "expected share on random days": exp / len(used), "difference": (k - exp) / len(used), "p": p,
            "percentage allowed": bool(k > exp and p < .05)}, per


AUTUMN = "Autumn|Award"


def removed_totals(client, periods: pd.DataFrame, days: int = 7) -> pd.DataFrame:
    """Reviews and positives of each period's first `days` days, with Valve's filter off (0) and on (1).
    The answers also carry one review: it is dropped here, unread."""
    from radar.crawl import utc_ts, window_params
    rows = []
    for q in periods.itertuples():
        end = min(q.end_day, q.start_day + (days - 1) * DAY)
        row = {"appid": q.appid, "game": q.game, "start_day": q.start_day.date(), "last_day": end.date()}
        for off in (0, 1):
            t = client.get(window_params(q.appid, utc_ts(q.start_day), utc_ts(end + DAY) - 1, off, 1))["response"]["query_summary"]
            row |= {f"positive_{off}": int(t["total_positive"]), f"negative_{off}": int(t["total_negative"])}
        rows.append(row)
    return pd.DataFrame(rows)


def test_c(totals: pd.DataFrame, events: pd.DataFrame) -> dict:
    """Share of positives among the removed reviews: clusters of periods starting in autumn windows against no window."""
    from scipy.stats import mannwhitneyu
    t = totals.assign(start_day=pd.to_datetime(totals.start_day)).sort_values("start_day")
    t = t[t.start_day.between(events.start_day.min(), events.end_day.max())]
    first = clusters(t.start_day)
    t["cluster"] = [max(c for c in first if c <= d) for d in t.start_day]
    t["pos"], t["neg"] = t.positive_0 - t.positive_1, t.negative_0 - t.negative_1
    c = t.groupby("cluster")[["pos", "neg"]].sum()
    c = c[c.pos + c.neg > 0]
    share = c.pos / (c.pos + c.neg)
    autumn = share[share.index.isin(window_days(events[events.event.str.contains(AUTUMN)]))]
    none = share[~share.index.isin(window_days(events))]
    p = float(mannwhitneyu(autumn, none, alternative="two-sided").pvalue)
    return {"autumn clusters": len(autumn), "median positive share, autumn": float(autumn.median()),
            "range, autumn": [float(autumn.min()), float(autumn.max())], "clusters in no window": len(none),
            "median positive share, no window": float(none.median()), "p": p,
            "sentence allowed": bool(autumn.median() > .5 and p < .05)}


def kinds(totals: pd.DataFrame) -> pd.DataFrame:
    """`whole` = the filter removes at least half of the reviews of the period's first days: Valve marked the period.
    Below that it only removes some reviews of busy days, which our screen (10 a day) also counted as a period."""
    n = totals.positive_0 + totals.negative_0
    gone = 1 - (totals.positive_1 + totals.negative_1) / n
    return totals.assign(start_day=pd.to_datetime(totals.start_day), removed_share=gone, whole=gone >= .5)


def whole_mark(appid: int, start: pd.Timestamp, k: pd.DataFrame):
    m = k[(k.appid == appid) & ((k.start_day - start).abs() <= 7 * DAY)]
    return bool(m.whole.iloc[0]) if len(m) else None


def test_d(totals: pd.DataFrame, per_incident: pd.DataFrame, bursts: pd.DataFrame, cut: float) -> dict:
    """Found after C: the detector and the burst readings, with Valve's whole-period marks and the rest apart."""
    k = kinds(totals)
    c = per_incident[per_incident.group == "causal"].copy()
    c["whole"] = [whole_mark(r.appid, pd.Timestamp(r.start_day), k) for r in c.itertuples()]
    valve = c[c.source_type != "news"]
    count = lambda x: {"found": int(x.detected.sum()), "of": len(x)}                       # noqa: E731
    b = bursts[bursts.source.isin(["incident (valve)", "valve"])].copy()
    b["whole"] = [whole_mark(r.appid, pd.Timestamp(r.start), k) for r in b.itertuples()]
    b = b[b.whole.eq(True)]
    small, big = k[~k.whole].removed_share, k[k.whole].removed_share
    return {"periods": len(k), "whole-period marks": len(big), "smallest share removed in them": float(big.min()),
            "other periods": len(small), "largest share removed in them": float(small.max()),
            "detector, whole-period marks": count(valve[valve.whole.eq(True)]),
            "detector, other Valve periods": count(valve[valve.whole.eq(False)]),
            "detector, news and whole-period marks": count(c[~((c.source_type == "valve") & c.whole.eq(False))]),
            "type of the Valve-only whole-period bursts": {"bursts": len(b), "off-topic, official rule": int((b.share_off >= .5).sum()),
                                                           "off-topic, corrected cut": int((b.share_off >= cut).sum())}}


def fetch_news(appid: int) -> int:
    """All developer announcements of a game: public news only, dates, titles and tags."""
    out, end = {}, int(time.time())
    for _ in range(20):
        url = ("https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?feeds=steam_community_announcements"
               f"&maxlength=1&count=1000&appid={appid}&enddate={end}")
        items = json.load(urllib.request.urlopen(url, timeout=60))["appnews"]["newsitems"]
        new = [i for i in items if i["gid"] not in out]
        out |= {i["gid"]: {"date": i["date"], "title": i["title"], "tags": i.get("tags", [])} for i in new}
        if not new:
            break
        end = min(i["date"] for i in items)
        time.sleep(.5)
    NEWS.mkdir(parents=True, exist_ok=True)
    (NEWS / f"{appid}.json").write_text(json.dumps(list(out.values())), encoding="utf-8")
    return len(out)


def page_data(repo: Path = REPO) -> dict:
    """What note/site/index.html shows, all of it from saved results: waves to replay (noisy counts), what the reader said, removed shares."""
    periods, _, eps, incidents = load(repo)
    k = kinds(pd.read_csv(repo / "note" / "removed.csv"))
    d = pd.read_csv(repo / "results" / "detection_per_incident.csv", parse_dates=["start_day"])
    d["whole"] = [bool(whole_mark(r.appid, r.start_day, k)) for r in d.itertuples()]
    d = d[(d.group == "causal") & ((d.source_type == "news") | d.whole)].merge(
        incidents[["incident_id", "game", "cause"]], on="incident_id").sort_values("start_day")
    cases = [{"game": r.game, "start": f"{r.start_day:%Y-%m-%d}", "mark": r.whole, "peak": int(r.peak_negative), "found": bool(r.detected),
              "what": "Hidden by the off-topic filter" if r.source_type == "valve" else r.cause[:1].upper() + r.cause[1:],
              "delay": int(r.delay_days) if r.detected else None} for r in d.itertuples()]
    from radar.labels import keyword_topic
    dp = pd.read_csv(repo / "release" / "dp_daily_counts.csv", parse_dates=["day"])

    def series(appid, first, last):
        w = dp[(dp.appid == appid) & dp.day.between(first, last)]
        return [[max(0, int(r.n_dp - r.negative_dp)), int(r.negative_dp)] for r in w.itertuples()]
    replay = {}
    for key, appid, first, last, start in REPLAY:
        own = eps[eps.appid == appid]
        alert = {x for e in own.itertuples() for x in pd.date_range(e.start, e.end)}
        shown = pd.date_range(first, last)
        replay[key] = {"from": f"{shown[0] - 28 * DAY:%Y-%m-%d}", "start": start, "days": series(appid, shown[0] - 28 * DAY, last),
                       "alert": [int(d in alert) for d in shown]}
    topics = pd.read_csv(repo / "release" / "dp_topic_counts.csv", parse_dates=["day"])
    seen = {}
    for key, first, last in (("a", "2024-05-03", "2024-05-06"), ("b", "2024-08-06", "2024-08-08")):
        t = topics[(topics.appid == 553850) & topics.day.between(first, last)].groupby("topic").count_dp.sum()
        seen[key] = {k: round(float(v), 3) for k, v in (t / t.sum()).items()}
    bursts = pd.read_csv(repo / "results" / "onoff_bursts.csv")
    press = bursts[bursts.source.isin(["incident (news)", "incident (both)"])].merge(
        incidents[["incident_id", "game", "cause"]], left_on="burst_id", right_on="incident_id").sort_values("share_off")
    read = lambda f: json.loads((repo / "results" / f).read_text(encoding="utf-8"))
    score = pd.read_csv(repo / "results" / "labels_topic_metrics.csv").set_index(["subset", "method"]).macro_f1.round(2)
    news = pd.read_csv(repo / "note" / "removed_news.csv").set_index("game").loc[KEPT]
    names = incidents.set_index("incident_id").game
    kept = [{"game": names[r.Index], "start": r.start_day, "n": int(r.positive_0 + r.negative_0),
             "gone": int(r.positive_0 + r.negative_0 - r.positive_1 - r.negative_1)} for r in news.itertuples()]
    n = k.positive_0 + k.negative_0
    listed = incidents.assign(whole=[bool(whole_mark(r.appid, r.start_day, k)) for r in incidents.itertuples()])
    listed = listed[(listed.source_type != "valve") | listed.whole]
    touch = sum(bool(((listed.appid == e.appid) & (listed.start_day - DAY <= e.end) & (listed.end_day + DAY >= e.start)).any())
                for e in eps.itertuples())
    return {"alerts": [touch, len(eps)], "cases": cases, "kept": kept,
            "sky": series(553850, "2024-02-08", "2024-08-31"), "replay": replay, "topics": seen,
            "waves": [{"game": r.game, "start": r.start, "share": round(float(r.share_off), 3), "off": r.truth == "off_topic",
                       "what": r.cause[:1].upper() + r.cause[1:]} for r in press.itertuples()],
            "cut": round(read("onoff_agreement_corrected.json")["cut"], 4), "read": int(bursts.reviews.sum()),
            "scores": {m: [float(score["all", m]), float(score["other languages", m])] for m in ("keywords", "chat LLM", "decision model")},
            "cards": [{"text": t, "means": m, "game": g, "topic": k, "words": keyword_topic(t)} for t, m, g, k in CARDS],
            
            "gone": [{"game": r.game, "start": f"{r.start_day:%Y-%m-%d}", "share": round(float(r.removed_share), 4), "n": int(m),
                      "gone": int(m - r.positive_1 - r.negative_1)} for r, m in zip(k.itertuples(), n)]}


def load(repo: Path = REPO):
    from radar import detect
    periods = pd.read_csv(repo / "labels" / "valve_periods.csv", parse_dates=["start_day", "end_day"])
    events = pd.read_csv(repo / "labels" / "steam_events.csv", parse_dates=["start_day", "end_day"])
    eps = pd.read_csv(repo / "labels" / "precision_check.csv", parse_dates=["start", "end"],
                      usecols=["episode_id", "appid", "start", "end", "stratum"])      # dates only, not the labels
    return periods, events, eps.assign(outside=eps.stratum != "incident"), \
        detect.load_incidents(repo / "labels" / "incidents.csv")


def main(argv: list[str]) -> None:
    periods, events, eps, incidents = load()
    if argv == ["news"]:
        ids = sorted(eps.appid.unique())
        with ThreadPoolExecutor(3) as pool:
            print({int(a): n for a, n in zip(ids, pool.map(fetch_news, ids))})
        return
    totals = REPO / "note" / "removed.csv"
    if argv == ["page"]:
        page = (REPO / "note" / "page.html").read_text(encoding="utf-8")
        assert page.count("/*DATA*/null") == 1
        data = json.dumps(page_data(), separators=(",", ":")).replace("<", "\\u003c")
        (REPO / "note" / "site" / "index.html").write_text(page.replace("/*DATA*/null", data), encoding="utf-8", newline="\n")
        return
    if argv == ["totals"]:
        from radar.crawl import Client
        q = periods
        removed_totals(Client(), q).to_csv(totals, index=False, lineterminator="\n")
        removed_totals(Client(), incidents[incidents.source_type == "news"]).to_csv(
            REPO / "note" / "removed_news.csv", index=False, lineterminator="\n")
        print(len(q), "periods ->", totals)
        return
    news = {int(f.stem): pd.DatetimeIndex(sorted({pd.Timestamp(i["date"], unit="s").normalize()
                                                  for i in json.loads(f.read_text(encoding="utf-8"))}))
            for f in NEWS.glob("*.json")}
    b, per = test_b(eps, incidents, events, news, pd.Timestamp("2026-12-11"))
    out = {"A. Valve periods and Steam events": test_a(periods, events), "B. alerts with a known cause": b}
    if totals.exists():
        from radar.labels import corrected_cut
        t, read = pd.read_csv(totals), lambda f: pd.read_csv(REPO / "results" / f)
        out["C. what the filter removes"] = test_c(t, events)
        out["D. two kinds of Valve period (seen after C)"] = test_d(
            t, read("detection_per_incident.csv"), read("onoff_bursts.csv"), corrected_cut(read("labels_about_game_confusion.csv"))[0])
    (REPO / "note").mkdir(exist_ok=True)
    (REPO / "note" / "results.json").write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    per.to_csv(REPO / "note" / "known_cause.csv", index=False, lineterminator="\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
