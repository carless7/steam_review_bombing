"""Vote model (docs/plan.md, section 7, decision D8): predict `voted_up` from what we planned as known
when the review is written (edited reviews carry the length of their current text: `edit_check`), and measure how much leaky features (measured at crawl time) inflate the score.

- Data: silver sample reviews of the six core games.
- Time-based split: train = created before 1 Dec 2025, test = from 1 Dec 2025. Model choice with
  TimeSeriesSplit(5) on train only (rows sorted by creation time); the official comparison uses the test set
  once; the exploratory `edit_check` uses the same test period again.
- Models: majority baseline, logistic regression (one-hot + scaler in a Pipeline), gradient boosting.
- Metric: ROC-AUC. Feature sets: legal, legal + num_reviews (the borderline feature of D8), legal + leaky.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import TimeSeriesSplit, cross_val_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from radar.clean import read_silver_reviews
from radar.config import CORE_GAMES

CUTOFF = pd.Timestamp("2025-12-01", tz="UTC")
SEED = 42
TOP_LANGUAGES = 15
CV_MAX_ROWS = 300_000          # cross-validation on a random subsample of train (kept in time order)

# Known when the review is written (for an edited review the length is that of the current text: see edit_check)
LEGAL_NUMERIC = ["log_playtime_at_review", "log_text_len", "days_since_first_review",
                 "steam_purchase", "received_for_free", "early_access"]
LEGAL_CATEGORICAL = ["language_top", "game", "weekday"]
LEGAL = LEGAL_NUMERIC + LEGAL_CATEGORICAL

# Measured at crawl time, after the review (D8)
LEAKY = ["log_playtime_forever", "log_playtime_last_two_weeks", "days_to_last_played", "log_num_reviews",
         "log_votes_up", "log_votes_funny", "weighted_vote_score", "log_comment_count", "edited", "refunded"]

FEATURE_SETS = {
    "legal": LEGAL_NUMERIC,
    "legal + num_reviews": LEGAL_NUMERIC + ["log_num_reviews"],
    "legal + leaky": LEGAL_NUMERIC + LEAKY,
}

# Silver columns each feature comes from (used to check that no legal feature uses a crawl-time column)
SOURCE = {
    "log_playtime_at_review": "playtime_at_review", "log_text_len": "text_len", "days_since_first_review": "created",
    "steam_purchase": "steam_purchase", "received_for_free": "received_for_free", "early_access": "early_access",
    "language_top": "language", "game": "appid", "weekday": "created",
    "log_playtime_forever": "playtime_forever", "log_playtime_last_two_weeks": "playtime_last_two_weeks",
    "days_to_last_played": "last_played", "log_num_reviews": "num_reviews", "log_votes_up": "votes_up",
    "log_votes_funny": "votes_funny", "weighted_vote_score": "weighted_vote_score",
    "log_comment_count": "comment_count", "edited": "updated", "refunded": "refunded",
}
CRAWL_TIME_COLUMNS = {"playtime_forever", "playtime_last_two_weeks", "last_played", "num_reviews", "votes_up",
                      "votes_funny", "weighted_vote_score", "comment_count", "updated", "refunded"}

READ_COLUMNS = ["review_id", "created", "updated", "voted_up", "language", "text_len", "steam_purchase",
                "received_for_free", "early_access", "refunded", "edited", "playtime_at_review", "playtime_forever",
                "playtime_last_two_weeks", "last_played", "num_reviews", "votes_up", "votes_funny",
                "weighted_vote_score", "comment_count"]


# ---------------------------------------------------------------- data

def first_review_days(data: Path) -> dict[int, pd.Timestamp]:
    """First UTC day with a review per game: from silver/daily_series.parquet, else raw/first_day.json."""
    path = data / "silver" / "daily_series.parquet"
    if path.exists():
        s = pd.read_parquet(path, columns=["appid", "day", "n"])
        return {int(a): pd.Timestamp(d) for a, d in s[s.n > 0].groupby("appid").day.min().items()}
    cache = json.loads((data / "raw" / "first_day.json").read_text())
    return {int(a): pd.Timestamp(d) for a, d in cache.items()}


def load_reviews(data: Path) -> pd.DataFrame:
    """Silver sample reviews of the six core games, only the columns the model needs."""
    r = read_silver_reviews(data, columns=READ_COLUMNS + ["appid"])
    r["appid"] = r.appid.astype(int)
    return r[r.appid.isin(list(CORE_GAMES))].reset_index(drop=True)


def _as_float(s: pd.Series) -> np.ndarray:
    """Booleans and nullable numbers as float, missing values as NaN (imputed inside the pipelines)."""
    if s.dtype == object or str(s.dtype) in ("bool", "boolean"):
        s = s.astype("boolean")
    return s.astype("Float64").to_numpy(dtype=float, na_value=np.nan)


def _log1p(s: pd.Series) -> np.ndarray:
    return np.log1p(np.clip(_as_float(s), 0, None))


def build_features(reviews: pd.DataFrame, first_day: dict[int, pd.Timestamp], cutoff: pd.Timestamp = CUTOFF,
                   top_languages: int = TOP_LANGUAGES) -> pd.DataFrame:
    """One row per review: target `y`, `created`, `appid` and every legal and leaky feature.

    The top languages are counted on the training period only, so the test period adds nothing."""
    r = reviews
    created = pd.to_datetime(r.created, utc=True)
    out = pd.DataFrame({"appid": r.appid.astype(int).to_numpy(), "created": created,
                        "y": _as_float(r.voted_up)})
    lang = r.language.astype(str)
    top = lang[created < cutoff].value_counts().head(top_languages).index
    first = r.appid.astype(int).map(first_day)
    first = pd.to_datetime(first).dt.tz_localize("UTC")

    out["log_playtime_at_review"] = _log1p(r.playtime_at_review)
    out["log_text_len"] = _log1p(r.text_len)
    out["days_since_first_review"] = (created.dt.floor("D") - first).dt.days.astype(float)
    for col in ["steam_purchase", "received_for_free", "early_access"]:
        out[col] = _as_float(r[col])
    out["language_top"] = lang.where(lang.isin(top), "other").to_numpy()
    out["game"] = r.appid.astype(int).map(CORE_GAMES).astype(str).to_numpy()
    out["weekday"] = created.dt.day_of_week.astype(str).to_numpy()

    out["log_playtime_forever"] = _log1p(r.playtime_forever)
    out["log_playtime_last_two_weeks"] = _log1p(r.playtime_last_two_weeks)
    last_played = pd.to_datetime(r.last_played, utc=True)
    out["days_to_last_played"] = ((last_played - created).dt.total_seconds() / 86400).to_numpy(dtype=float)
    out["log_num_reviews"] = _log1p(r.num_reviews)
    out["log_votes_up"] = _log1p(r.votes_up)
    out["log_votes_funny"] = _log1p(r.votes_funny)
    out["weighted_vote_score"] = _as_float(r.weighted_vote_score)
    out["log_comment_count"] = _log1p(r.comment_count)
    out["edited"] = _as_float(r.edited)
    out["refunded"] = _as_float(r.refunded)
    out = out[~np.isnan(out.y)]
    return out.sort_values("created", kind="stable").reset_index(drop=True)


def time_split(features: pd.DataFrame, cutoff: pd.Timestamp = CUTOFF) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Train = created before the cutoff, test = from the cutoff on; both in time order."""
    f = features.sort_values("created", kind="stable")
    return f[f.created < cutoff].reset_index(drop=True), f[f.created >= cutoff].reset_index(drop=True)


# ---------------------------------------------------------------- models

def models(numeric: list[str], categorical: list[str] = LEGAL_CATEGORICAL) -> dict:
    """The three models of plan section 7. All preprocessing lives inside the pipelines (session 1)."""
    def prep(scale: bool):
        num = [("impute", SimpleImputer(strategy="median"))] + ([("scale", StandardScaler())] if scale else [])
        return ColumnTransformer([
            ("num", Pipeline(num), numeric),
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), categorical)])
    return {
        "majority baseline": DummyClassifier(strategy="prior"),
        "logistic regression": Pipeline([("prep", prep(True)), ("model", LogisticRegression(max_iter=2000))]),
        "gradient boosting": Pipeline([("prep", prep(False)),
                                       ("model", HistGradientBoostingClassifier(random_state=SEED))]),
    }


def cv_scores(train: pd.DataFrame, numeric: list[str], n_splits: int = 5, max_rows: int = CV_MAX_ROWS) -> pd.DataFrame:
    """ROC-AUC of every model with TimeSeriesSplit on train (a random subsample kept in time order)."""
    t = train
    if len(t) > max_rows:
        t = t.sample(n=max_rows, random_state=SEED).sort_values("created", kind="stable")
    X, y = t[numeric + LEGAL_CATEGORICAL], t.y.astype(int)
    rows = []
    for name, model in models(numeric).items():
        s = cross_val_score(model, X, y, cv=TimeSeriesSplit(n_splits=n_splits), scoring="roc_auc")
        rows.append({"model": name, "cv_auc_mean": s.mean(), "cv_auc_std": s.std()})
    return pd.DataFrame(rows)


def compare(features: pd.DataFrame, cutoff: pd.Timestamp = CUTOFF, n_splits: int = 5,
            max_rows: int = CV_MAX_ROWS) -> pd.DataFrame:
    """The table of plan section 7: for every feature set and model, cross-validated AUC on train and
    ROC-AUC on the test set (computed once, here). `chosen` marks the best CV model of each set."""
    train, test = time_split(features, cutoff)
    if train.y.nunique() < 2 or test.y.nunique() < 2:
        raise ValueError("train and test need both classes")
    rows = []
    for set_name, numeric in FEATURE_SETS.items():
        cv = cv_scores(train, numeric, n_splits, max_rows)
        best = cv[cv.model != "majority baseline"].sort_values("cv_auc_mean").model.iloc[-1]
        for name, model in models(numeric).items():
            cols = numeric + LEGAL_CATEGORICAL
            model.fit(train[cols], train.y.astype(int))
            p = model.predict_proba(test[cols])[:, 1]
            c = cv[cv.model == name].iloc[0]
            rows.append({"features": set_name, "model": name, "cv_auc_mean": c.cv_auc_mean,
                         "cv_auc_std": c.cv_auc_std, "test_auc": roc_auc_score(test.y.astype(int), p),
                         "chosen": name == best})
    return pd.DataFrame(rows)


def split_summary(features: pd.DataFrame, cutoff: pd.Timestamp = CUTOFF) -> pd.DataFrame:
    """Rows, period and share of positive votes in train and test."""
    train, test = time_split(features, cutoff)
    return pd.DataFrame({name: {"reviews": len(d), "from": d.created.min(), "to": d.created.max(),
                                "% positive": round(100 * d.y.mean(), 1) if len(d) else np.nan}
                         for name, d in [("train", train), ("test", test)]}).T


def edit_check(features: pd.DataFrame, cutoff: pd.Timestamp = CUTOFF) -> pd.DataFrame:
    """Exploratory (plan section 7): the length of an edited review is that of its current text, not of the
    one first written. Test AUC of the legal gradient boosting as it is, without the length, and on unedited reviews."""
    rows = []
    for name, f, numeric in [("legal features", features, LEGAL_NUMERIC),
                             ("without the text length", features, [c for c in LEGAL_NUMERIC if c != "log_text_len"]),
                             ("only reviews never edited", features[features.edited == 0], LEGAL_NUMERIC)]:
        train, test = time_split(f, cutoff)
        cols = numeric + LEGAL_CATEGORICAL
        model = models(numeric)["gradient boosting"].fit(train[cols], train.y.astype(int))
        rows.append({"check": name, "train reviews": len(train), "test reviews": len(test),
                     "test_auc": roc_auc_score(test.y.astype(int), model.predict_proba(test[cols])[:, 1])})
    return pd.DataFrame(rows)
