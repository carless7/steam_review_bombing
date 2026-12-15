"""Who writes the negatives of an incident (research questions 1 to 3, plan section 4; descriptive)."""
from __future__ import annotations

import numpy as np
import pandas as pd

MEASURES = ["days_to_peak", "peak_over_before", "language_shift", "hours_before", "hours_during", "hours_ratio",
            "under_1h_before", "under_1h_during", "over_50_reviews_before", "over_50_reviews_during"]


def weighted_median(x, w) -> float:
    x, w = np.asarray(x, float), np.asarray(w, float)
    order = np.argsort(x)
    return float(x[order][np.searchsorted(np.cumsum(w[order]), w.sum() / 2)])


def _side(r: pd.DataFrame) -> dict:
    share = lambda mask: float((r.w * mask).sum() / r.w.sum())
    return {"hours": weighted_median(r.playtime_at_review, r.w) / 60, "under_1h": share(r.playtime_at_review < 60),
            "over_50_reviews": share(r.num_reviews > 50)}


def incident_profiles(reviews: pd.DataFrame, series: pd.DataFrame, incidents: pd.DataFrame, before: int = 28,
                      first: int = 7, min_reviews: int = 30) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(one row per incident, the sampled negatives of the first days of every incident).

    reviews: silver daily samples; series: exact daily counts. Measures are NaN for an incident with
    fewer than `min_reviews` sampled negatives on either side."""
    day = pd.Timedelta(days=1)
    neg = reviews[~reviews.voted_up.astype(bool) & reviews.playtime_at_review.notna()].copy()
    neg["day"] = pd.to_datetime(neg.sample_day)
    neg["language"] = neg.language.astype(str)
    neg = neg.merge(series[["appid", "day", "n", "sample_n"]], on=["appid", "day"])
    neg["w"] = neg.n / neg.sample_n
    rows, during_all = [], []
    for inc in incidents.itertuples():
        own = incidents[(incidents.appid == inc.appid) & (incidents.incident_id != inc.incident_id)]
        def window(t, a, b):
            return t[(t.appid == inc.appid) & t.day.between(a, b)]
        start, end = inc.start_day, min(inc.end_day, inc.start_day + (first - 1) * day)
        during, past = window(neg, start, end), window(neg, start - before * day, start - day)
        s_during, s_past = window(series, start, end), window(series, start - before * day, start - day)
        for o in own.itertuples():
            past = past[~past.day.between(o.start_day, o.end_day)]
            s_past = s_past[~s_past.day.between(o.start_day, o.end_day)]
        row = {"incident_id": inc.incident_id, "appid": inc.appid, "topic_type": inc.topic_type,
               "source_type": inc.source_type, "negatives_before": len(past), "negatives_during": len(during)}
        during_all.append(during.assign(incident_id=inc.incident_id, topic_type=inc.topic_type))
        if min(len(past), len(during)) >= min_reviews:
            peak = s_during.loc[s_during.negative.idxmax()]
            mix = [x.groupby("language").w.sum() / x.w.sum() for x in (past, during)]
            b, d = _side(past), _side(during)
            row |= {"days_to_peak": (peak.day - start).days,
                    "peak_over_before": peak.negative / max(s_past.negative.median(), 1),
                    "language_shift": float(mix[0].sub(mix[1], fill_value=0).abs().sum() / 2),
                    **{f"{k}_before": v for k, v in b.items()}, **{f"{k}_during": v for k, v in d.items()},
                    "hours_ratio": d["hours"] / b["hours"] if b["hours"] else np.nan}
        rows.append(row)
    return pd.DataFrame(rows).reindex(columns=["incident_id", "appid", "topic_type", "source_type", "negatives_before",
                                               "negatives_during", *MEASURES]), pd.concat(during_all)


def by_type(profiles: pd.DataFrame) -> pd.DataFrame:
    """Median of each measure over the incidents of each type, and the Mann-Whitney p of off- against on-topic (news)."""
    from scipy.stats import mannwhitneyu
    p = profiles.dropna(subset=["hours_during"])
    news = p.source_type != "valve"
    groups = {"off-topic (news)": p[news & (p.topic_type == "off_topic")],
              "on-topic (news)": p[news & (p.topic_type == "on_topic")], "Valve only": p[~news]}
    out = pd.DataFrame({name: g[MEASURES].median() for name, g in groups.items()})
    off, on = list(groups.values())[:2]
    out["p, off against on"] = [mannwhitneyu(off[m].dropna(), on[m].dropna()).pvalue if len(off) and len(on) else np.nan
                                for m in MEASURES]
    out.loc["incidents"] = [len(g) for g in groups.values()] + [np.nan]
    return out.rename_axis("measure").reset_index()


def audience(during: pd.DataFrame) -> dict:
    """Authors with a sampled negative in off-topic incidents of two or more games, over every off-topic incident
    (also those with too few reviews for a profile). The count is a lower bound; the share is of the sampled authors."""
    games = during[during.topic_type == "off_topic"].groupby("author_pid").appid.nunique()
    return {"authors with a negative in an off-topic incident": len(games),
            "in two or more games": int((games >= 2).sum()),
            "share in two or more games": float((games >= 2).mean()) if len(games) else None,
            "most games of one author": int(games.max()) if len(games) else 0}
