"""Where each goal stands, read from results/: python -m radar.goals

Targets are those of README section 3, fixed before the results: never edit them to match a result.
"""
from __future__ import annotations

import pandas as pd

from radar import results


def _load(name):
    try:
        return results.load(name)
    except FileNotFoundError:
        return None


def goals(load=_load) -> pd.DataFrame:
    """One row per promised metric. state: met, NOT MET, done (no threshold was promised) or PENDING (no saved result)."""
    rows = []

    def add(goal, metric, target, source, value, ok=None):
        r = load(source)
        v = None if r is None else value(r)
        state = "PENDING" if v is None or pd.isna(v) else "done" if ok is None else "met" if ok(v) else "NOT MET"
        rows.append({"goal": goal, "metric": metric, "target": target,
                     "now": "-" if state == "PENDING" else f"{v:.3g}", "state": state, "source": f"results/{source}"})

    def f1(method):
        return lambda t: t[(t.subset == "all") & (t.method == method)].macro_f1.iloc[0]

    def auc(features):
        return lambda t: t[(t.features == features) & t.chosen.astype(bool)].test_auc.iloc[0]

    add("Bomb detection", "recall", ">= 0.8", "detection_summary", lambda r: r["recall (causal)"], lambda v: v >= .8)
    add("Bomb detection", "precision by hand (episodes)", "reported", "detection_precision", lambda r: r["precision_event"])
    add("On/off-topic", "agreement", ">= 0.8", "onoff_agreement", lambda r: r["agreement"], lambda v: v >= .8)
    add("On/off-topic", "Cohen's kappa", "reported", "onoff_agreement", lambda r: r["kappa"])
    add("Complaint topics", "macro-F1 minus keywords", "clearly > 0", "labels_topic_metrics",
        lambda t: f1("decision model")(t) - f1("keywords")(t), lambda v: v > .1)
    add("Complaint topics", "kappa between labelers (topic)", "reported", "labels_agreement", lambda r: r.get("topic kappa"))
    if rows[-1]["state"] == "done" and not load("labels_agreement").get("second labels confirmed as independent"):
        rows[-1]["state"] = "unverified"        # nobody can show that the two sets are independent (8.2.3)
    add("Review Q&A", "hit@5, hybrid", ">= 0.8", "rag_hit_at_k",
        lambda t: t[(t.method == "hybrid") & (t.k == 5)]["hit@k"].iloc[0], lambda v: v >= .8)
    add("Vote model", "test AUC, legal features", "> 0.5 (baseline)", "vote_comparison", auc("legal"), lambda v: v > .5)
    add("Vote model", "test AUC with leakage", "reported", "vote_comparison", auc("legal + leaky"))
    add("Privacy release", "smallest published class (k)", ">= 5", "privacy_k_anonymity",
        lambda r: r["smallest published class"], lambda v: v >= 5)
    add("Privacy release", "relative error, days > 100 reviews", "< 0.1", "privacy_target",
        lambda r: r["mean relative error on them"], lambda v: v < .1)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    table = goals()
    print(table.to_string(index=False))
    print("\n" + ", ".join(f"{n} {s}" for s, n in table.state.value_counts().items())
          + ". To do: https://github.com/carless7/steam_review_bombing/issues/44")
