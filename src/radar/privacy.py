"""Privacy release (docs/plan.md, section 8, decision D10; session 0).

Two public products, and how much information they lose:
- DP daily counts per game and day: total reviews (ε = 0.5) and negatives (ε = 0.3), Laplace noise with
  scale sensitivity/ε, rounded, clipped at 0, negatives ≤ total (post-processing keeps the guarantee).
  Sensitivity 1: one review per account and game, each review in one day, so the days compose in parallel
  and the two counts add up to ε = 0.8 per account and game (0.8k for one that reviewed k of our games),
  for a fixed list of games and days (a series starts on the day of the first review, which is exact data).
  Topic counts of flagged days use ε = 0.2 (`dp_topic_counts`) for the counting step only: the days and the
  sample (at most 500 random negatives per burst) come from the exact data, outside the guarantee.
- A k-anonymous review-level table (k ≥ 5) on (game, month, language, playtime band, reviews band), with
  no text, review_id, exact time or author hash: any of them links back to the public review (D10).

Laplace is implemented with numpy for teaching; production would use OpenDP (session 0, 7.4).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from radar import detect
from radar.config import ALL_GAMES

EPSILON = {"daily total": 0.5, "daily negatives": 0.3, "topic counts": 0.2}   # sum 0.8 for the daily counts; topic counts: counting step only
SEED = None    # fresh OS entropy for every release: a seed in a public repo would let anyone replay the noise
K = 5
RARE_LANGUAGE_SHARE = 0.01      # languages under 1 % of the released records are published as "other"
QI = ["game", "month", "language", "playtime_band", "reviews_band"]
FORBIDDEN = {"review", "review_clean", "review_id", "author_pid", "created", "updated", "last_played",
             "sample_day", "fetched_at", "playtime_at_review", "num_reviews", "playtime_forever"}

# Bands of proposal §5.2.14 (right-closed): hours played and number of reviews of the author
HOURS_EDGES, HOURS_LABELS = [-1, 1, 10, 100, 1000, np.inf], ["≤1 h", "1-10 h", "10-100 h", "100-1000 h", ">1000 h"]
REVIEWS_EDGES, REVIEWS_LABELS = [-1, 0, 10, 50, 200, 1000, np.inf], ["0", "1-10", "11-50", "51-200", "201-1000", ">1000"]
SIZE_BINS = [0, 10, 100, 1000, 10_000, np.inf]


# ---------------------------------------------------------------- differential privacy

def laplace_noise(size, epsilon: float, rng: np.random.Generator, sensitivity: float = 1.0) -> np.ndarray:
    """Laplace(0, sensitivity/ε) noise; its standard deviation is √2 · sensitivity/ε."""
    return rng.laplace(0.0, sensitivity / epsilon, size)


def dp_counts(counts, epsilon: float, rng: np.random.Generator) -> np.ndarray:
    """ε-DP version of non-negative counts (sensitivity 1): noise, then rounding and clipping at 0."""
    c = np.asarray(counts, dtype=float)
    return np.clip(np.rint(c + laplace_noise(c.shape, epsilon, rng)), 0, None).astype(np.int64)


def dp_daily_counts(series: pd.DataFrame, eps_total: float = EPSILON["daily total"],
                    eps_negative: float = EPSILON["daily negatives"], seed: int | None = SEED) -> pd.DataFrame:
    """Exact and DP daily counts side by side (the exact ones never leave the project; see public_counts).
    Pass a seed only in tests: the published draw must not be reproducible from the code."""
    rng = np.random.default_rng(seed)
    s = series[["appid", "day", "n", "negative"]].sort_values(["appid", "day"]).reset_index(drop=True)
    s["n_dp"] = dp_counts(s.n, eps_total, rng)
    s["negative_dp"] = np.minimum(dp_counts(s.negative, eps_negative, rng), s.n_dp)   # post-processing
    return s


def dp_topic_counts(labelled: pd.DataFrame, epsilon: float = EPSILON["topic counts"],
                    seed: int | None = SEED) -> pd.DataFrame:
    """ε-DP topic counts per game and flagged day (plan section 8). `labelled`: one row per review with
    appid, day, topic. Every topic of every (game, day) is released, zeros included: leaving out the
    empty cells would reveal which topics nobody wrote about. Sensitivity 1: each review has one topic
    and one day, so the cells compose in parallel."""
    from radar.labels import TOPIC_NAMES
    r = labelled.drop_duplicates("review_id") if "review_id" in labelled else labelled
    counts = r.groupby(["appid", "day", "topic"]).size()
    keys = r[["appid", "day"]].drop_duplicates()
    grid = pd.MultiIndex.from_tuples([(a, d, t) for a, d in keys.itertuples(index=False) for t in TOPIC_NAMES],
                                     names=["appid", "day", "topic"])
    out = counts.reindex(grid, fill_value=0).rename("count").reset_index()
    out["count_dp"] = dp_counts(out["count"], epsilon, np.random.default_rng(seed))
    return out


def public_counts(dp: pd.DataFrame) -> pd.DataFrame:
    """The file that is published: DP counts only, never the exact ones."""
    out = dp[["appid", "day", "n_dp", "negative_dp"]].copy()
    out.insert(1, "game", out.appid.map(ALL_GAMES))
    return out


def budget_table(series: pd.DataFrame) -> pd.DataFrame:
    """ε of the daily counts per game and month: parallel across days, sequential across totals and negatives.
    The topic counts are not in the sum: their days and sample come from the exact data (module docstring)."""
    s = series.assign(month=series.day.dt.strftime("%Y-%m"))
    b = s.groupby(["appid", "month"]).size().rename("days").reset_index()
    b.insert(1, "game", b.appid.map(ALL_GAMES))
    daily = {k: v for k, v in EPSILON.items() if k.startswith("daily")}
    for name, eps in daily.items():
        b[f"ε {name}"] = eps
    b["ε daily counts"] = sum(daily.values())
    return b


def noise_table() -> pd.DataFrame:
    """Laplace scale and standard deviation of each query."""
    return pd.DataFrame({"ε": EPSILON, "Laplace scale 1/ε": {k: 1 / v for k, v in EPSILON.items()},
                         "std √2/ε": {k: np.sqrt(2) / v for k, v in EPSILON.items()}})


def information_loss(dp: pd.DataFrame, bins=SIZE_BINS) -> tuple[pd.DataFrame, dict]:
    """Relative error |DP − exact| / exact by day size, and the target of plan section 8:
    relative error < 10 % on days with more than 100 reviews."""
    d = dp[dp.n > 0].copy()
    d["rel_error_n"] = (d.n_dp - d.n).abs() / d.n
    d["rel_error_negative"] = ((d.negative_dp - d.negative).abs() / d.negative.where(d.negative > 0))
    d["day size"] = pd.cut(d.n, bins)
    g = d.groupby("day size", observed=True)
    table = pd.DataFrame({
        "days": g.size(),
        "mean rel. error, total": g.rel_error_n.mean(),
        "95th pct rel. error, total": g.rel_error_n.quantile(0.95),
        "mean rel. error, negatives": g.rel_error_negative.mean(),
    })
    big = d[d.n > 100]
    target = {"days with > 100 reviews": len(big),
              "mean relative error on them": float(big.rel_error_n.mean()) if len(big) else np.nan,
              "share of them under 10 %": float((big.rel_error_n < 0.10).mean()) if len(big) else np.nan,
              "max relative error on them": float(big.rel_error_n.max()) if len(big) else np.nan}
    return table, target


def detector_on_dp(series: pd.DataFrame, incidents: pd.DataFrame, seed: int | None = SEED,
                   cfg: detect.Config = detect.PRIMARY, dp: pd.DataFrame | None = None) -> tuple[pd.DataFrame, float]:
    """The detector on exact vs DP counts: evaluation summaries and Jaccard agreement of alert days.
    Pass `dp` (dp_daily_counts output) to evaluate the draw that is actually published."""
    dp = dp_daily_counts(series, seed=seed) if dp is None else dp
    exact = detect.detect(dp[["appid", "day", "n", "negative"]], cfg)
    noisy = detect.detect(dp[["appid", "day"]].assign(n=dp.n_dp, negative=dp.negative_dp), cfg)
    se, _ = detect.evaluate(exact, incidents, cfg)
    sn, _ = detect.evaluate(noisy, incidents, cfg)
    a = set(map(tuple, exact.loc[exact.alert, ["appid", "day"]].itertuples(index=False)))
    b = set(map(tuple, noisy.loc[noisy.alert, ["appid", "day"]].itertuples(index=False)))
    jaccard = len(a & b) / len(a | b) if a | b else 1.0
    return pd.DataFrame({"exact counts": se, "DP counts": sn}), jaccard


# ---------------------------------------------------------------- k-anonymity

def hours_band(minutes) -> pd.Series:
    return pd.cut(pd.Series(minutes, dtype="Float64").astype(float) / 60, HOURS_EDGES, labels=HOURS_LABELS)


def reviews_band(n) -> pd.Series:
    return pd.cut(pd.Series(n, dtype="Float64").astype(float), REVIEWS_EDGES, labels=REVIEWS_LABELS)


def generalise(reviews: pd.DataFrame, rare_share: float = RARE_LANGUAGE_SHARE) -> pd.DataFrame:
    """Review-level table with generalised quasi-identifiers and no identifying column (D10)."""
    r = reviews.reset_index(drop=True)
    lang = r.language.astype(str)
    share = lang.value_counts(normalize=True)
    keep = share[share >= rare_share].index
    created = pd.to_datetime(r.created, utc=True)
    return pd.DataFrame({
        "game": r.appid.astype(int).map(ALL_GAMES).astype(str),
        "month": created.dt.strftime("%Y-%m"),
        "language": lang.where(lang.isin(keep), "other"),
        "voted_up": r.voted_up.astype("boolean"),
        "playtime_band": hours_band(r.playtime_at_review.to_numpy()).astype(str),
        "reviews_band": reviews_band(r.num_reviews.to_numpy()).astype(str),
        "steam_purchase": r.steam_purchase.astype("boolean"),
        "received_for_free": r.received_for_free.astype("boolean"),
    })


def class_sizes(table: pd.DataFrame, qi=QI) -> pd.Series:
    """Size of the equivalence class (same quasi-identifiers) of every record."""
    return table.groupby(qi, observed=True, dropna=False)[qi[0]].transform("size")


def release_table(reviews: pd.DataFrame, k: int = K, qi=QI) -> tuple[pd.DataFrame, dict]:
    """k-anonymous release: records in classes smaller than k are suppressed (session 0, Ex3)."""
    t = generalise(reviews)
    size = class_sizes(t, qi)
    # sorted by its own columns: in the source order (time), rows could be matched one by one to the public reviews
    published = t[size >= k].sort_values(list(t.columns), kind="stable").reset_index(drop=True)
    report = {"records": len(t), "published": len(published), "suppressed": int((size < k).sum()),
              "suppression rate": float((size < k).mean()) if len(t) else np.nan,
              "classes published": int(published.groupby(qi, observed=True, dropna=False).ngroups) if len(published) else 0,
              "smallest published class": int(class_sizes(published, qi).min()) if len(published) else np.nan,
              # the purchase flags are published but are not in qi (plan section 8): what k would be with them
              "published records in classes under k if the purchase flags count":
                  int((class_sizes(published, qi + [c for c in ("steam_purchase", "received_for_free") if c in published]) < k).sum())
                  if len(published) else 0}
    return published, report


def is_k_anonymous(table: pd.DataFrame, k: int = K, qi=QI) -> bool:
    return bool(len(table) == 0 or class_sizes(table, qi).min() >= k)


def uniqueness(d: pd.DataFrame, qi: list[str]) -> float:
    """Share of records alone in their class (proposal §5.2.14, session 0 `uniqueness`)."""
    return float((d.groupby(qi, observed=True, dropna=False)[qi[0]].transform("size") == 1).mean())


def uniqueness_table(reviews: pd.DataFrame, published: pd.DataFrame) -> pd.Series:
    """Uniqueness before and after: author profiles as in §5.2.14, then the release quasi-identifiers."""
    authors = reviews.drop_duplicates("author_pid").reset_index(drop=True)
    a = pd.DataFrame({"language": authors.language.astype(str),
                      "num_reviews": authors.num_reviews.astype("Float64"),
                      "playtime_forever": authors.playtime_forever.astype("Float64"),
                      "reviews_band": reviews_band(authors.num_reviews.to_numpy()).astype(str),
                      "hours_band": hours_band(authors.playtime_forever.to_numpy()).astype(str)})
    combos = {"authors: language": ["language"],
              "authors: language + num_reviews": ["language", "num_reviews"],
              "authors: language + num_reviews + playtime_forever": ["language", "num_reviews", "playtime_forever"],
              "authors: language + bands": ["language", "reviews_band", "hours_band"]}
    out = {name: uniqueness(a, qi) for name, qi in combos.items()}
    out["reviews: release quasi-identifiers, before suppression"] = uniqueness(generalise(reviews), QI)
    out["reviews: release quasi-identifiers, published"] = uniqueness(published, QI) if len(published) else 0.0
    return (pd.Series(out, name="% unique") * 100).round(2)
