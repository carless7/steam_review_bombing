"""Causal review-bomb detector and its evaluation (docs/plan.md, section 4, pre-registered).

Every day is compared only with the 28 days before it, so replaying the history day by day gives
exactly what the detector would have said live. The constants of `PRIMARY` were fixed in the plan
before any result was seen; the other configurations exist only for the sensitivity table.

Primary rule for game g on day t (session 1, robust z / MAD):
    y = log1p(negatives); weekday term w_d = median(y of the baseline days with weekday d)
    - median(y of all baseline days); residual r = y - w_dow
    z_neg = 0.6745 * (r_t - median(r_base)) / max(MAD(r_base), 0.1)
    alert if z_neg > 3.5 and share_t > median(share_base) and negatives_t >= 20,
    unless at least half of the other games with data that day (minimum 2) have z_tot > 3.5,
    where z_tot is the same statistic on log1p(all reviews): a store-wide event (sale, awards).
Cold start (fewer than 21 baseline days, e.g. launch): alert if share_t >= 0.5 and n_t >= 200.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace

import numpy as np
import pandas as pd

from radar import valve


@dataclass(frozen=True)
class Config:
    rule: str = "robust_z"          # "robust_z" (primary), "iqr" or "share" (variants)
    threshold: float = 3.5          # robust z threshold (Iglewicz and Hoaglin)
    window: int = 28                # baseline days before t
    min_days: int = 21              # fewer baseline days than this = cold start
    mad_floor: float = 0.1          # floor on the MAD of log1p counts (about ±10 %)
    iqr_k: float = 1.5              # Tukey's fence for the "iqr" rule
    share_mad_floor: float = 0.02   # floor on the MAD of the negative share ("share" rule)
    min_neg: int = 20               # at least this many negative reviews on the day
    weekday: bool = True            # day-of-week term
    storewide: bool = True          # discount days when most other games jump at once
    storewide_z: float = 3.5
    storewide_frac: float = 0.5
    storewide_min_controls: int = 2
    cold_share: float = 0.5         # cold-start rule
    cold_min_n: int = 200


PRIMARY = Config()

VARIANTS = {
    "primary (robust z > 3.5)": PRIMARY,
    "robust z > 2.5": replace(PRIMARY, threshold=2.5),
    "robust z > 3": replace(PRIMARY, threshold=3.0),
    "robust z > 4": replace(PRIMARY, threshold=4.0),
    "robust z > 5": replace(PRIMARY, threshold=5.0),
    "IQR rule (k = 1.5)": replace(PRIMARY, rule="iqr"),
    "share-only rule": replace(PRIMARY, rule="share"),
    "no day-of-week term": replace(PRIMARY, weekday=False),
    "no store-wide discount": replace(PRIMARY, storewide=False),
}


# ---------------------------------------------------------------- causal statistics

def _residuals(base: np.ndarray, bdow: np.ndarray, yt: float, dt: int, weekday: bool):
    """Remove the day-of-week term estimated on the baseline only."""
    if not weekday:
        return base, yt
    m = np.median(base)
    w = np.zeros(7)
    for k in np.unique(bdow):
        w[k] = np.median(base[bdow == k]) - m
    return base - w[bdow], yt - w[dt]


def causal_stats(y: np.ndarray, dow: np.ndarray, cfg: Config) -> pd.DataFrame:
    """For every day i of a calendar-complete series (missing days = NaN), statistics of the residual
    of y[i] against the days with data among y[i-window:i] (never later days).

    Columns: base_days (days with data in the window), r (residual of day i), med, mad, q1, q3 (of the
    baseline residuals). Days with fewer than cfg.min_days baseline days, or without data, get NaN."""
    n = len(y)
    out = np.full((n, 5), np.nan)
    base_days = np.zeros(n, dtype=int)
    for i in range(n):
        lo = max(0, i - cfg.window)
        b, bd = y[lo:i], dow[lo:i]
        ok = ~np.isnan(b)
        base_days[i] = int(ok.sum())
        if base_days[i] < cfg.min_days or np.isnan(y[i]):
            continue
        rb, rt = _residuals(b[ok], bd[ok], y[i], dow[i], cfg.weekday)
        med = np.median(rb)
        q1, q3 = np.percentile(rb, [25, 75])
        out[i] = (rt, med, np.median(np.abs(rb - med)), q1, q3)
    stats = pd.DataFrame(out, columns=["r", "med", "mad", "q1", "q3"])
    stats.insert(0, "base_days", base_days)
    return stats


def _robust_z(s: pd.DataFrame, floor: float) -> np.ndarray:
    return (0.6745 * (s.r - s.med) / np.maximum(s.mad, floor)).to_numpy()


def _share_baseline(share: np.ndarray, cfg: Config) -> tuple[np.ndarray, np.ndarray]:
    """Causal median and MAD of the negative share (days with reviews only)."""
    n = len(share)
    med, mad = np.full(n, np.nan), np.full(n, np.nan)
    for i in range(n):
        base = share[max(0, i - cfg.window):i]
        base = base[~np.isnan(base)]
        if len(base):
            med[i] = np.median(base)
            mad[i] = np.median(np.abs(base - med[i]))
    return med, mad


# ---------------------------------------------------------------- detector

def detect(series: pd.DataFrame, cfg: Config = PRIMARY) -> pd.DataFrame:
    """Replay the history of every game day by day.

    `series` needs appid, day, n, negative (one row per game and UTC day), as in
    silver/daily_series.parquet. Games crawled in separate windows may have gaps: the baseline is
    always the 28 calendar days before t, so days on the other side of a gap never enter it.
    Returns one row per game and observed day with the scores and flags: raw_alert (rule fired),
    storewide (store-wide day), alert (final), alert_cold (cold-start rule)."""
    parts = []
    for appid, g in series.sort_values(["appid", "day"]).groupby("appid", sort=False):
        g = g[["day", "n", "negative"]]
        g = pd.DataFrame({"day": pd.date_range(g.day.min(), g.day.max())}).merge(g, on="day", how="left")
        g.insert(0, "appid", appid)
        g["observed"] = g.n.notna()
        g["share_neg"] = g.negative / g.n.where(g.n > 0)
        dow = g.day.dt.day_of_week.to_numpy()
        neg = causal_stats(np.log1p(g.negative.to_numpy(float)), dow, cfg)
        tot = causal_stats(np.log1p(g.n.to_numpy(float)), dow, cfg)
        g["base_days"] = neg.base_days
        g["z_neg"] = _robust_z(neg, cfg.mad_floor)
        g["z_tot"] = _robust_z(tot, cfg.mad_floor)
        share = g.share_neg.to_numpy(float)
        share_med, share_mad = _share_baseline(share, cfg)
        g["share_med"] = share_med
        g["z_share"] = 0.6745 * (share - share_med) / np.maximum(share_mad, cfg.share_mad_floor)
        warm = g.base_days >= cfg.min_days
        if cfg.rule == "robust_z":
            fired = g.z_neg > cfg.threshold
        elif cfg.rule == "iqr":
            fence = neg.q3 + cfg.iqr_k * np.maximum(neg.q3 - neg.q1, 2 * cfg.mad_floor)
            fired = neg.r > fence
        elif cfg.rule == "share":
            fired = g.z_share > cfg.threshold
        else:
            raise ValueError(f"unknown rule {cfg.rule}")
        g["raw_alert"] = (warm & fired & (g.share_neg > g.share_med.fillna(0))
                          & (g.negative >= cfg.min_neg)).astype(bool)
        g["alert_cold"] = (g.observed & ~warm & (g.share_neg >= cfg.cold_share) & (g.n >= cfg.cold_min_n)).astype(bool)
        g = g[g.observed].drop(columns="observed").reset_index(drop=True)
        g["n"], g["negative"] = g.n.astype("int64"), g.negative.astype("int64")
        parts.append(g)
    det = pd.concat(parts, ignore_index=True)

    # store-wide discount: the same day, most of the other games jump in volume
    z = det.pivot(index="day", columns="appid", values="z_tot")
    valid, hot = z.notna(), z > cfg.storewide_z
    others_valid = valid.sum(axis=1).to_numpy()[:, None] - valid.to_numpy()
    others_hot = hot.sum(axis=1).to_numpy()[:, None] - hot.to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        sw = (others_valid >= cfg.storewide_min_controls) & (others_hot / others_valid >= cfg.storewide_frac)
    sw = pd.DataFrame(sw, index=z.index, columns=z.columns).stack().rename("storewide").reset_index()
    det = det.merge(sw, on=["day", "appid"], how="left")
    det["storewide"] = det.storewide.fillna(False).astype(bool)
    det["alert"] = (det.raw_alert & ~det.storewide) if cfg.storewide else det.raw_alert.copy()
    return det


def episodes(det: pd.DataFrame, flag: str = "alert") -> pd.DataFrame:
    """Consecutive flagged days of a game form one episode."""
    rows = []
    for appid, g in det[det[flag]].groupby("appid"):
        g = g.sort_values("day")
        block = (g.day.diff() != pd.Timedelta(days=1)).cumsum()
        for _, e in g.groupby(block):
            rows.append({"episode_id": f"{appid}_{e.day.iloc[0]:%Y%m%d}", "appid": appid,
                         "start": e.day.iloc[0], "end": e.day.iloc[-1], "days": len(e),
                         "peak_z": e.z_neg.max(), "peak_negative": int(e.negative.max()),
                         "negative": int(e.negative.sum())})
    cols = ["episode_id", "appid", "start", "end", "days", "peak_z", "peak_negative", "negative"]
    return pd.DataFrame(rows, columns=cols)


# ---------------------------------------------------------------- evaluation

def load_incidents(path) -> pd.DataFrame:
    """labels/incidents.csv with typed columns; end_day defaults to start_day + 2."""
    inc = pd.read_csv(path, dtype={"incident_id": str, "cause": str, "source_url": str, "notes": str})
    inc["appid"] = inc.appid.astype(int)
    inc["start_day"] = pd.to_datetime(inc.start_day)
    inc["end_day"] = pd.to_datetime(inc.end_day).fillna(inc.start_day + pd.Timedelta(days=2))
    inc["launch"] = inc.launch.astype(str).str.lower().isin(["true", "1", "yes"])
    return inc


INCIDENT_COLUMNS = ["incident_id", "appid", "game", "start_day", "end_day", "topic_type", "cause", "launch",
                    "source_type", "source_url", "notes"]


def check_incidents(path, series: pd.DataFrame | None = None, launch_days: int = 28) -> list[str]:
    """Problems of labels/incidents.csv against the rules of labels/README.md (empty list = valid).
    With `series` (silver daily_series), `launch` must be true exactly when the start is within
    `launch_days` of the game's first day with a review (plan D4)."""
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(raw.columns) != INCIDENT_COLUMNS:
        return [f"columns must be {INCIDENT_COLUMNS}, found {list(raw.columns)}"]
    problems = []
    for i, r in raw.iterrows():
        where = f"row {i + 2} ({r.incident_id or 'no id'})"
        if not r.incident_id.strip():
            problems.append(f"{where}: incident_id is empty")
        if not r.appid.strip().isdigit():
            problems.append(f"{where}: appid {r.appid!r} is not a number")
        start, end = pd.to_datetime(r.start_day, errors="coerce"), pd.to_datetime(r.end_day or r.start_day, errors="coerce")
        if pd.isna(start) or pd.isna(end):
            problems.append(f"{where}: start_day/end_day must be YYYY-MM-DD")
        elif end < start:
            problems.append(f"{where}: end_day before start_day")
        if r.topic_type not in ("off_topic", "on_topic"):
            problems.append(f"{where}: topic_type must be off_topic or on_topic")
        if r.launch.lower() not in ("true", "false"):
            problems.append(f"{where}: launch must be true or false")
        if r.source_type not in ("news", "valve", "both"):
            problems.append(f"{where}: source_type must be news, valve or both")
        if not r.source_url.strip():
            problems.append(f"{where}: source_url is required")
    for dup in raw.incident_id[raw.incident_id.duplicated()].unique():
        problems.append(f"incident_id {dup} is duplicated")
    if series is not None and not problems:
        first = series[series.n > 0].groupby("appid").day.min()
        inc = load_incidents(path)
        for _, r in inc[inc.appid.isin(first.index)].iterrows():
            expected = (r.start_day - first[r.appid]).days < launch_days
            if bool(r.launch) != expected:
                problems.append(f"{r.incident_id}: launch should be {str(expected).lower()} (first review "
                                f"{first[r.appid]:%Y-%m-%d}, start {r.start_day:%Y-%m-%d})")
    return problems


def valve_marked(periods: pd.DataFrame, events: list[dict] | None = None) -> pd.DataFrame:
    """labels/valve_periods.csv with the plan D15 columns: cluster_games, store_event, store_wide and
    incident_end_day (see radar.valve.mark_periods). `periods` must hold the whole screen."""
    marked = valve.mark_periods(periods.to_dict("records"), valve.load_events() if events is None else events)
    return pd.DataFrame(marked, columns=list(periods.columns) + ["cluster_games", "store_event", "store_wide",
                                                                  "incident_end_day"])


def valve_incident_rows(periods: pd.DataFrame, incidents: pd.DataFrame,
                        events: list[dict] | None = None) -> pd.DataFrame:
    """Draft incidents.csv rows for the Valve periods of labels/valve_periods.csv (plan D13), for track B
    to review. Plan D15: store-wide periods are left out (valve_marked lists them), and a period longer
    than 30 days keeps its start and its first 30 days. A period that overlaps [S - 1, E + 1] of a listed
    incident of the same game is named in `notes`: merging it (source_type = both, and which dates to keep)
    is a human decision."""
    one = pd.Timedelta(days=1)
    rows = []
    marked = valve_marked(periods, events)
    for _, p in marked[~marked.store_wide.astype(bool)].iterrows():
        s, e = pd.Timestamp(p.start_day), pd.Timestamp(p.incident_end_day)
        cut = pd.Timestamp(p.end_day) > e
        same = incidents[incidents.appid == int(p.appid)] if len(incidents) else incidents
        over = same[(same.start_day - one <= e) & (same.end_day + one >= s)].incident_id.tolist() if len(same) else []
        rows.append({"incident_id": f"valve_{int(p.appid)}_{s:%Y%m%d}", "appid": int(p.appid), "game": p.game,
                     "start_day": f"{s:%Y-%m-%d}", "end_day": f"{e:%Y-%m-%d}", "topic_type": "off_topic",
                     "cause": "Valve off-topic flag", "launch": "false", "source_type": "valve",
                     "source_url": "valve-flag",
                     "notes": f"{int(p.removed)} reviews removed"
                              + (f"; first 30 days of {str(p.start_day)[:10]} .. {str(p.end_day)[:10]} (D15)" if cut else "")
                              + (f"; overlaps {', '.join(over)}: merge?" if over else "")})
    return pd.DataFrame(rows, columns=INCIDENT_COLUMNS)


def evaluate(det: pd.DataFrame, incidents: pd.DataFrame, cfg: Config = PRIMARY) -> tuple[dict, pd.DataFrame]:
    """Per incident: detected (an alert in [S-1, S+1]), delay, peak z and share of [S, E] flagged.

    Causal recall uses non-launch incidents with at least cfg.min_days baseline days; the others are
    "cold" and are judged with the cold-start rule as well (plan D4)."""
    one = pd.Timedelta(days=1)
    rows = []
    for _, inc in incidents.iterrows():
        g = det[det.appid == inc.appid].set_index("day")
        S, E = inc.start_day, inc.end_day
        row = {"incident_id": inc.incident_id, "appid": inc.appid, "start_day": S, "end_day": E,
               "topic_type": inc.get("topic_type"), "source_type": inc.get("source_type", "news"),
               "launch": inc.launch}
        if S not in g.index:
            rows.append(row | {"group": "no data"})
            continue
        cold = bool(inc.launch) or g.loc[S, "base_days"] < cfg.min_days
        flag = (g.alert | g.alert_cold) if cold else g.alert
        hits = flag.loc[S - one:S + one]
        span = g.loc[S:E]
        row |= {"group": "cold start" if cold else "causal",
                "detected": bool(hits.any()),
                "delay_days": (hits[hits].index[0] - S).days if hits.any() else np.nan,
                "peak_z_neg": span.z_neg.max(), "peak_negative": int(span.negative.max()),
                "share_of_days_flagged": float(flag.loc[S:E].mean())}
        rows.append(row)
    per = pd.DataFrame(rows, columns=["incident_id", "appid", "start_day", "end_day", "topic_type", "source_type", "launch",
                                      "group", "detected", "delay_days", "peak_z_neg", "peak_negative",
                                      "share_of_days_flagged"])
    causal = per[per["group"] == "causal"]
    cold = per[per["group"] == "cold start"]
    hit = int(causal.detected.sum()) if len(causal) else 0
    summary = {"incidents": len(per), "no data": int((per["group"] == "no data").sum()),
               "causal incidents": len(causal),
               "detected (causal)": hit,
               "recall (causal)": float(causal.detected.mean()) if len(causal) else np.nan,
               "recall (causal) 95% CI": tuple(round(x, 3) for x in wilson(hit, len(causal))),
               "median delay, days": float(causal.delay_days.median()) if len(causal) else np.nan,
               "cold-start incidents": len(cold),
               "detected (cold start)": int(cold.detected.sum()) if len(cold) else 0,
               "alert days": int(det.alert.sum()), "episodes": len(episodes(det))}
    summary |= game_recall(per)[0]
    return summary, per


def game_recall(per: pd.DataFrame, n_boot: int = 2000, seed: int = 42) -> tuple[dict, pd.DataFrame]:
    """Recall of each game over its causal incidents, and the mean over games, where each game weighs the
    same (plan D14), with a 95 % percentile interval from a bootstrap that resamples games."""
    causal = per[per["group"] == "causal"]
    by = (causal.assign(detected=causal.detected.astype(bool)).groupby("appid")
          .detected.agg(incidents="size", detected="sum"))
    by["recall"] = by.detected / by.incidents
    if by.empty:
        return {"games (causal)": 0, "recall, mean over games": np.nan,
                "recall, mean over games 95% CI": (np.nan, np.nan), "largest game's share of causal incidents": np.nan}, by
    r = by.recall.to_numpy(float)
    boots = np.random.default_rng(seed).choice(r, size=(n_boot, len(r)), replace=True).mean(axis=1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"games (causal)": len(by), "recall, mean over games": float(r.mean()),
            "recall, mean over games 95% CI": (round(float(lo), 3), round(float(hi), 3)),
            "largest game's share of causal incidents": float(by.incidents.max() / by.incidents.sum())}, by


def sensitivity(series: pd.DataFrame, incidents: pd.DataFrame, variants: dict = VARIANTS,
                features: pd.DataFrame | None = None) -> pd.DataFrame:
    """The sensitivity table of plan section 4: every variant evaluated the same way.
    With `features` (daily_features output) the Isolation Forest variant is added."""
    rows = []
    for name, cfg in variants.items():
        summary, _ = evaluate(detect(series, cfg), incidents, cfg)
        rows.append({"variant": name} | summary)
    if features is not None:
        det = iforest_alerts(detect(series), features)
        det["alert"] = det.alert_iforest
        summary, _ = evaluate(det, incidents)
        rows.append({"variant": "Isolation Forest (reviewer features)"} | summary)
    return pd.DataFrame(rows).set_index("variant")


# ---------------------------------------------------------------- Isolation Forest variant

IFOREST_FEATURES = ["log_neg", "share_neg", "share_under_1h", "share_new_lang", "share_dup_neg", "log_median_reviews"]
IFOREST_CAUSAL = IFOREST_FEATURES[:-1]      # num_reviews is measured at crawl time, after the day (D8)


def daily_features(reviews: pd.DataFrame, window: int = 28, rare: float = 0.01, min_chars: int = 10) -> pd.DataFrame:
    """Reviewer features per game and day from the daily samples (silver reviews). They use no later day,
    except that `num_reviews` was measured when we crawled (IFOREST_CAUSAL leaves it out).

    share_under_1h: reviews written with < 60 min played; share_new_lang: reviews in languages with
    < 1 % of the sample of the previous 28 days; share_dup_neg: negative reviews whose text (lowercase,
    spaces collapsed, >= 10 characters) appears at least twice among that day's negatives;
    median_reviews: median `num_reviews` of the authors. Same sample procedure every day (last 100)."""
    r = reviews[["appid", "sample_day", "language", "voted_up", "playtime_at_review", "num_reviews",
                 "review_clean"]].copy()
    r["appid"] = r.appid.astype(int)
    r["day"] = pd.to_datetime(r.sample_day)
    r["under_1h"] = r.playtime_at_review.astype(float) < 60
    r["negative"] = ~r.voted_up.astype(bool)
    norm = r.review_clean.astype("string").str.lower().str.replace(r"\s+", " ", regex=True).str.strip()
    r["norm"] = norm.where(norm.str.len() >= min_chars)
    neg = r[r.negative & r.norm.notna()]
    times = neg.groupby(["appid", "day", "norm"]).norm.transform("size")
    r["dup_neg"] = False
    r.loc[times.index, "dup_neg"] = (times >= 2).to_numpy()
    g = r.groupby(["appid", "day"])
    feats = pd.DataFrame({
        "share_under_1h": g.under_1h.mean(),
        "median_reviews": g.num_reviews.median().astype(float),
    })
    feats["share_dup_neg"] = r[r.negative].groupby(["appid", "day"]).dup_neg.mean()
    feats["share_dup_neg"] = feats.share_dup_neg.fillna(0.0)   # no negative review in the sample: no duplicate
    parts = []
    for appid, x in r.groupby("appid"):
        counts = x.groupby(["day", "language"], observed=True).size().unstack(fill_value=0)
        counts = counts.asfreq("D", fill_value=0)
        base = counts.shift(1).rolling(window, min_periods=1).sum()
        base_share = base.div(base.sum(axis=1), axis=0)
        is_rare = (base_share < rare) | base_share.isna()
        today = counts.div(counts.sum(axis=1).where(counts.sum(axis=1) > 0), axis=0)
        new = (today * is_rare).sum(axis=1, min_count=1).where(base.sum(axis=1) > 0)
        parts.append(pd.DataFrame({"appid": appid, "day": new.index, "share_new_lang": new.to_numpy()}))
    feats = feats.reset_index().merge(pd.concat(parts), on=["appid", "day"], how="left")
    return feats


def iforest_alerts(det: pd.DataFrame, features: pd.DataFrame, history: int = 90, refit_every: int = 7,
                   min_history: int = 30, contamination: float = 0.02, seed: int = 42, min_neg: int = 20,
                   columns: list[str] = IFOREST_FEATURES) -> pd.DataFrame:
    """Causal Isolation Forest (session 1): refitted every 7 days on the previous 90 days of each game,
    alert if predict == -1 and at least 20 negatives. Adds `iforest_score` and `alert_iforest`.
    `columns`: the features used (IFOREST_CAUSAL leaves out the one measured at crawl time)."""
    from sklearn.ensemble import IsolationForest
    d = det.merge(features, on=["appid", "day"], how="left").sort_values(["appid", "day"]).reset_index(drop=True)
    d["log_neg"] = np.log1p(d.negative)
    d["log_median_reviews"] = np.log1p(d.median_reviews)
    d["iforest_score"] = np.nan
    d["alert_iforest"] = False
    # contiguous segments of days (games crawled in separate windows): the model never spans a gap
    segment = (d.groupby("appid").day.diff() != pd.Timedelta(days=1)).cumsum()
    for _, g in d.groupby(segment):
        X = g[columns].to_numpy(float)
        ok = ~np.isnan(X).any(axis=1)
        idx = g.index.to_numpy()
        for i in range(min_history, len(g), refit_every):
            train = X[max(0, i - history):i][ok[max(0, i - history):i]]
            if len(train) < min_history:
                continue
            model = IsolationForest(n_estimators=200, contamination=contamination, random_state=seed).fit(train)
            block = np.arange(i, min(i + refit_every, len(g)))
            block = block[ok[block]]
            if len(block):
                d.loc[idx[block], "iforest_score"] = model.score_samples(X[block])
                d.loc[idx[block], "alert_iforest"] = model.predict(X[block]) == -1
    d["alert_iforest"] = d.alert_iforest & (d.negative >= min_neg)
    return d


def _iforest_run(det, features, incidents, columns, seed):
    d = iforest_alerts(det, features, seed=seed, columns=columns)
    d["alert"] = d.alert_iforest
    return d, *evaluate(d, incidents)


def iforest_comparison(det: pd.DataFrame, features: pd.DataFrame, incidents: pd.DataFrame, seeds=range(10),
                       jobs: int = 1) -> pd.DataFrame:
    """The Forest of the sensitivity table next to the one without the crawl-time feature (plan section 4,
    exploratory): seed 42, and the range of the recall over `seeds`. `jobs`: processes (about 3,500 fits per run)."""
    from joblib import Parallel, delayed
    seeds = tuple(seeds)                        # used more than once: a generator would be empty the second time
    if not seeds:
        raise ValueError("iforest_comparison needs at least one seed")
    forests = {"all features": IFOREST_FEATURES, "without the crawl-time feature": IFOREST_CAUSAL}
    keys = [(name, seed) for name in forests for seed in (42, *seeds)]
    runs = dict(zip(keys, Parallel(n_jobs=jobs)(delayed(_iforest_run)(det, features, incidents, forests[n], s) for n, s in keys)))
    rows = []
    for name in forests:
        d, summary, per = runs[name, 42]
        causal = per[per.group == "causal"]
        found = [runs[name, s][1]["detected (causal)"] for s in seeds]
        rows.append({"forest": name, **summary, "causal incidents found by chance": chance_hits(d, per),
                     **{f"detected, {s}": f"{int(g.detected.sum())} of {len(g)}" for s, g in causal.groupby("source_type")},
                     "fewest detected over the seeds": min(found), "most detected over the seeds": max(found)})
    return pd.DataFrame(rows)


def surges(det: pd.DataFrame, cfg: Config = PRIMARY) -> pd.DataFrame:
    """Exploratory (plan section 4): `alert` = any abnormal surge of reviews, negative or not, or an official
    alert. The official flag is kept in `negative_wave`."""
    out = det.copy()
    out["negative_wave"] = out.alert.astype(bool)
    out["alert"] = out.negative_wave | ((out.z_tot > cfg.threshold) & (out.n >= cfg.min_neg))
    return out


def chance_hits(det: pd.DataFrame, per_incident: pd.DataFrame) -> float:
    """Causal incidents that alerts placed at random would find: for each one, the share of the 3-day windows
    of its game that hold an alert. A detector that alerts more finds more by luck."""
    share = {a: g.sort_values("day").alert.astype(float).rolling(3).max().mean() for a, g in det.groupby("appid")}
    return float(per_incident[per_incident.group == "causal"].appid.map(share).sum())


BOMB, ABOUT_GAME, UNDECIDED = "negative wave: review bomb", "negative wave: about the game", "negative wave: undecided"
STEAM_EVENT, UNCONFIRMED = "Steam event", "unconfirmed surge"


def surge_kinds(det: pd.DataFrame, readings: pd.DataFrame, events: list[dict]) -> pd.DataFrame:
    """What each surge episode is (plan section 4). `det` = surges(...); `readings` = appid, start, end, reviews,
    low, high (95 % interval of the off-topic share of each burst). Only a negative wave whose interval is above
    one half is a review bomb."""
    eps, one = episodes(det), pd.Timedelta(days=1)
    waves = det[det.negative_wave]
    kinds = []
    for e in eps.itertuples():
        if ((waves.appid == e.appid) & waves.day.between(e.start, e.end)).any():
            r = readings[(readings.appid == e.appid) & (readings.start <= e.end) & (readings.end >= e.start)]
            r = r.sort_values("reviews").iloc[-1] if len(r) else None
            kinds.append(UNDECIDED if r is None else BOMB if r.low > 0.5 else ABOUT_GAME if r.high < 0.5 else UNDECIDED)
        elif any(pd.Timestamp(v["start"]) - one <= e.end and e.start <= pd.Timestamp(v["end"]) + one for v in events):
            kinds.append(STEAM_EVENT)
        else:
            kinds.append(UNCONFIRMED)
    return eps.assign(kind=kinds)


def share_at_start(alerts: pd.DataFrame, per_incident: pd.DataFrame) -> pd.DataFrame:
    """Causal incidents, detected or not: did the negative share stay at or below its baseline median on both
    S and S+1? The primary rule cannot alert on such a day, whatever the volume (explains misses; tunes nothing)."""
    rows = []
    for inc in per_incident[per_incident.group == "causal"].itertuples():
        start = pd.Timestamp(inc.start_day)
        w = alerts[(alerts.appid == inc.appid) & alerts.day.between(start, start + pd.Timedelta(days=1))]
        rows.append({"incident_id": inc.incident_id, "source_type": inc.source_type, "detected": bool(inc.detected),
                     "share not above baseline": bool(len(w) and (w.share_neg <= w.share_med).all())})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- precision (hand check)

def precision_sample(eps: pd.DataFrame, incidents: pd.DataFrame, max_all: int = 150, near_days: int = 30,
                     n_random: int = 100, seed: int = 42) -> pd.DataFrame:
    """Which episodes are checked by hand (plan D6).

    `incident` = overlaps [S-1, E+1] of an incident of the same game (no hand check needed).
    If there are at most `max_all` episodes, all others are checked; otherwise all episodes within
    ±near_days of an incident and n_random of the rest (fixed seed)."""
    one = pd.Timedelta(days=1)
    eps = eps.copy()
    eps["stratum"] = "far"
    for _, inc in incidents.iterrows():
        same = eps.appid == inc.appid
        overlap = same & (eps.start <= inc.end_day + one) & (eps.end >= inc.start_day - one)
        near = same & (eps.start <= inc.end_day + pd.Timedelta(days=near_days)) & \
            (eps.end >= inc.start_day - pd.Timedelta(days=near_days))
        eps.loc[near & (eps.stratum == "far"), "stratum"] = "near"
        eps.loc[overlap, "stratum"] = "incident"
    eps["check"] = eps.stratum != "incident"
    if len(eps) > max_all:
        far = eps.index[eps.stratum == "far"]
        rng = np.random.default_rng(seed)
        keep = set(rng.choice(far, size=min(n_random, len(far)), replace=False)) if len(far) else set()
        eps.loc[far, "check"] = [i in keep for i in far]
    return eps


def wilson(k: float, n: float, z: float = 1.96) -> tuple[float, float]:
    """95 % Wilson interval of a proportion k / n."""
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (centre - half, centre + half)


def precision(checked: pd.DataFrame) -> dict:
    """Precision from the hand check. `checked` = precision_sample output plus a `verdict` column
    ("explained" or "unexplained") on the checked rows. Far episodes not checked are represented
    by the checked ones (weight = far episodes / far checked).

    Per episode and per alert day (plan section 4): the per-day figures weight each episode by its
    `days`. The interval uses the episodes actually judged (incident + checked) as its n, so a
    sampled far stratum widens it instead of pretending every episode was checked. It is approximate:
    it treats them as one simple random sample, although only the far stratum was sampled."""
    total = len(checked)
    inc = int((checked.stratum == "incident").sum())
    judged = inc
    days = checked["days"].astype(float) if "days" in checked else pd.Series(1.0, index=checked.index)
    explained = explained_days = 0.0
    for stratum in ("near", "far"):
        s = checked[checked.stratum == stratum]
        c = s[s.check & s.verdict.notna()]
        judged += len(c)
        if len(c):
            ok = c.verdict == "explained"
            explained += ok.sum() * len(s) / len(c)
            explained_days += days[c.index][ok].sum() * days[s.index].sum() / days[c.index].sum()
    p_event = (inc + explained) / total if total else np.nan
    lo, hi = wilson(p_event * judged, judged) if total else (np.nan, np.nan)
    all_days, inc_days = days.sum(), days[checked.stratum == "incident"].sum()
    return {"episodes": total, "incident episodes": inc, "explained (estimated)": round(explained, 1),
            "precision_bomb": inc / total if total else np.nan,
            "precision_event": p_event,
            "precision_event 95% CI": (round(lo, 3), round(hi, 3)),
            "alert days": int(all_days),
            "precision_bomb (days)": inc_days / all_days if all_days else np.nan,
            "precision_event (days)": (inc_days + explained_days) / all_days if all_days else np.nan}


CHECK_COLUMNS = ["verdict", "cause", "topic_type", "notes"]


def merge_check_file(sampled: pd.DataFrame, path) -> pd.DataFrame:
    """Write the hand-check sheet (one row per episode), keeping whatever was already filled in.

    verdict: explained / unexplained (only rows with check = True); cause: a few words;
    topic_type: on_topic / off_topic (plan section 5, ground truth for bursts outside the incident list)."""
    from pathlib import Path
    out = sampled.copy()
    for c in CHECK_COLUMNS:
        out[c] = pd.NA
    path = Path(path)
    if path.exists():
        old = pd.read_csv(path, dtype=str).set_index("episode_id")
        for c in CHECK_COLUMNS:
            if c in old:
                out[c] = out.episode_id.map(old[c])
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False)
    return out


def config_table(cfg: Config = PRIMARY) -> pd.DataFrame:
    """The constants in force, for the notebook."""
    return pd.Series(asdict(cfg), name="value").to_frame()
