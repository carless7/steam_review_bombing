"""Topic labels of negative reviews and on/off-topic of a burst (docs/plan.md, section 5, pre-registered).

Two typed questions per negative review, as in session 2 (Part 5, decision models):
    about_game  (noul)   is the complaint about playing the game itself?
    topic       (choice) one of the 8 topics of TOPICS
The option descriptions below are the labelling guide for humans AND the criteria sent to the
decision model (tev1:4b-q8_0 on Ollama, /v1/systemone). They are frozen before the 300 hand labels are
compared; they may only be iterated on the separate dev set of 30 reviews.

Baselines: the keyword regexes of the proposal (section 5.2.13) and, optionally, a chat LLM with
JSON output (granite4:3b, temperature 0). A burst is off-topic when at least half of its negative
reviews have about_game = no.

Privacy (README section 4): the labelling sheet has review text and lives only in Drive; the file
committed to git (labels/topics_hand.csv) has review_id, appid, labeler and labels only.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

OLLAMA_URL = "http://localhost:11434"
DECISION_MODEL = "tev1:4b-q8_0"     # chosen on the dev 30, 14 Dec (plan section 5); tev1:0.8b is a comparison row
CHAT_MODEL = "granite4:3b"

# ---------------------------------------------------------------- scheme (plan section 5)

ABOUT_GAME = {
    "true": "The complaint is about playing the game: gameplay, performance, bugs, servers, content, "
            "price or monetisation of the game itself",
    "false": "The complaint is about something outside the game: publisher or company decisions, account "
             "requirements of another platform, exclusivity of another game, politics, DMCA, protests",
}
TOPICS = {
    "performance": "Performance: fps, stutter, crashes, optimisation",
    "bugs": "Bugs: glitches, broken features, save loss",
    "servers": "Servers: connection, matchmaking, queues",
    "price_monetisation": "Price or monetisation: price, microtransactions, battle pass, pay to win, DLC",
    "account_drm": "Account or DRM: login, launcher, PSN or Battle.net account, anti-cheat, DRM",
    "publisher_external": "Publisher or external: company decisions, politics, exclusivity, region locks",
    "content_design": "Content or design: gameplay, balance, story, missing content",
    "other": "Other: jokes, memes, empty, unclear",
}
TOPIC_NAMES = list(TOPICS)
QUESTIONS = {
    "about_game": {"type": "noul", "instructions": "Is this negative Steam review about playing the game itself?",
                   "criteria": ABOUT_GAME},
    "topic": {"type": "choice", "instructions": "What is the main complaint of this negative Steam review?",
              "criteria": TOPICS},
}
SPANISH_ENGLISH = {"english", "spanish", "latam"}     # Steam language codes; latam = Latin American Spanish


def state_text(text: str, game: str | None = None, language: str | None = None) -> str:
    """What the models read: the cleaned review, with the game and the declared language.
    A missing game or language (None, NaN: rows of the deep samples or screened games) is left out."""
    head = f"Game: {game}\n" if isinstance(game, str) and game else ""
    lang = f" ({language})" if isinstance(language, str) and language else ""
    return f"{head}Negative Steam review{lang}: {text}"


# ---------------------------------------------------------------- keyword baseline (proposal 5.2.13)

KEYWORDS = {   # same regexes as the proposal, in the same order; the first match wins
    "performance": r"fps|stutter|crash|optimi[sz]|lag|rendimiento|optimiza",
    "bugs": r"\bbug|glitch|broken|error|fallo",
    "price_monetisation": r"price|microtrans|battle ?pass|cash ?grab|precio|p2w|pay to win",
    "account_drm": r"psn|account|login|launcher|drm|cuenta|anti-?cheat",
    "servers": r"server|servidor|matchmak|disconnect|queue",
}
_KEYWORDS = [(topic, re.compile(rx)) for topic, rx in KEYWORDS.items()]


def keyword_topic(text: str | None) -> str:
    """Topic by keywords on the lower-cased text, first match in KEYWORDS order, else `other`."""
    t = (text or "").lower()
    for topic, rx in _KEYWORDS:
        if rx.search(t):
            return topic
    return "other"


# ---------------------------------------------------------------- sample for hand labels

def negatives(reviews: pd.DataFrame) -> pd.DataFrame:
    """Reviews with voted_up = False (a missing vote is not a negative)."""
    return reviews[reviews.voted_up.astype("boolean").eq(False).fillna(False).astype(bool)]


def in_windows(reviews: pd.DataFrame, incidents: pd.DataFrame, day_col: str = "sample_day") -> pd.Series:
    """True for reviews whose day falls in [S - 1, E + 1] of an incident of the same game."""
    day = pd.to_datetime(reviews[day_col])
    if getattr(day.dt, "tz", None) is not None:
        day = day.dt.tz_localize(None)
    one = pd.Timedelta(days=1)
    mask = pd.Series(False, index=reviews.index)
    for _, inc in incidents.iterrows():
        mask |= (reviews.appid.astype(int) == int(inc.appid)) & (day >= inc.start_day - one) & (day <= inc.end_day + one)
    return mask


def sample_for_labels(reviews: pd.DataFrame, incidents: pd.DataFrame, n_incident: int = 150, n_random: int = 150,
                      n_double: int = 50, seed: int = 42, deep: pd.DataFrame | None = None) -> pd.DataFrame:
    """The 300 negatives to label by hand (plan section 5).

    150 from incident windows [S-1, E+1] (daily samples plus, if given, the deep samples of those days)
    and 150 at random from the other negatives of the daily samples (natural language mix), seed 42;
    `double` marks the 50 chosen for a second set of labels (independence not verified, #39)."""
    neg = negatives(reviews)
    neg = neg[neg.review_clean.notna()].drop_duplicates("review_id")
    pool = neg if deep is None else pd.concat([neg, negatives(deep)], ignore_index=True)
    pool = pool[pool.review_clean.notna()].drop_duplicates("review_id")
    rng = np.random.default_rng(seed)
    a = pool[in_windows(pool, incidents)]
    a = a.iloc[np.sort(rng.choice(len(a), size=min(n_incident, len(a)), replace=False))] if len(a) else a
    rest = neg[~neg.review_id.isin(a.review_id)]
    b = rest.iloc[np.sort(rng.choice(len(rest), size=min(n_random, len(rest)), replace=False))] if len(rest) else rest
    out = pd.concat([a.assign(stratum="incident"), b.assign(stratum="random")], ignore_index=True)
    out["double"] = False
    if len(out):
        out.loc[rng.choice(len(out), size=min(n_double, len(out)), replace=False), "double"] = True
    return out


def sample_dev(reviews: pd.DataFrame, exclude, n: int = 30, seed: int = 7) -> pd.DataFrame:
    """The dev set of 30 negatives (disjoint from the 300) on which the option wording may be iterated."""
    neg = negatives(reviews)
    neg = neg[neg.review_clean.notna() & ~neg.review_id.isin(set(exclude))].drop_duplicates("review_id")
    rng = np.random.default_rng(seed)
    return neg.iloc[np.sort(rng.choice(len(neg), size=min(n, len(neg)), replace=False))].reset_index(drop=True)


# ---------------------------------------------------------------- sheets and committed labels

SHEET_COLUMNS = ["review_id", "appid", "language", "review_clean", "stratum", "double",
                 "labeler", "about_game", "topic", "translated", "notes"]
COMMITTED_COLUMNS = ["review_id", "appid", "labeler", "about_game", "topic", "translated"]
_YES = {"yes", "true", "1", "y", "si", "sí"}
_NO = {"no", "false", "0", "n"}


def write_sheet(sample: pd.DataFrame, path, labeler: str, only_double: bool = False) -> pd.DataFrame:
    """Labelling sheet for one person. It contains review text: keep it in Drive, never in git."""
    s = sample[sample.double] if only_double else sample
    sheet = pd.DataFrame({c: s[c] if c in s else pd.NA for c in SHEET_COLUMNS})
    sheet["labeler"] = labeler
    for c in ("about_game", "topic", "translated", "notes"):
        sheet[c] = pd.NA
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.to_csv(path, index=False)
    return sheet


READ_LANGUAGES = {"english", "spanish", "latam", "catalan"}   # what we read; other rows get a reading translation
TRANSLATE_SYSTEM = ("Translate this Steam review into English for a reader. Keep the meaning and tone, add nothing, "
                    "answer only with the translation.")


def translate_sheet(path, chat, read=READ_LANGUAGES, log=print) -> pd.DataFrame:
    """Adds `translation_en` (local chat model, for reading only) to rows in languages we cannot read.
    The label stays ours; set `translated` = yes when you used it (plan section 5). Rows already
    translated are skipped, so it can be re-run; the file is written only if something was added."""
    path = Path(path)
    s = pd.read_csv(path, dtype=str, keep_default_na=False)
    if "translation_en" not in s:
        s.insert(s.columns.get_loc("review_clean") + 1, "translation_en", "")
    todo = s.index[~s.language.isin(read) & (s.translation_en.str.strip() == "")]
    for i in todo:
        try:
            s.at[i, "translation_en"] = chat.chat([{"role": "system", "content": TRANSLATE_SYSTEM},
                                                   {"role": "user", "content": s.at[i, "review_clean"]}],
                                                  temperature=0, max_tokens=800).strip()
        except Exception as e:
            log(f"review {s.at[i, 'review_id']}: translation failed ({e!r:.80})")
    if len(todo):
        s.to_csv(path, index=False)
        log(f"{path.name}: {len(todo)} rows translated")
    return s


def _bool(x):
    s = str(x).strip().lower()
    if s in _YES:
        return True
    if s in _NO:
        return False
    return None


def read_labels(sheets) -> pd.DataFrame:
    """Filled sheets (paths or DataFrames) as typed labels; raises on values outside the scheme."""
    frames = [pd.read_csv(s, dtype=str) if not isinstance(s, pd.DataFrame) else s.astype(str) for s in sheets]
    lab = pd.concat(frames, ignore_index=True)
    lab = lab[lab.topic.notna() & (lab.topic.str.strip() != "") & (lab.topic != "nan") & (lab.topic != "<NA>")]
    out = pd.DataFrame({
        "review_id": lab.review_id.astype("int64"), "appid": lab.appid.astype("int64"),
        "labeler": lab.labeler.str.strip(),
        "about_game": lab.about_game.map(_bool), "topic": lab.topic.str.strip(),
        "translated": lab.translated.map(lambda x: bool(_bool(x))) if "translated" in lab else False,
    })
    bad = out[out.about_game.isna() | ~out.topic.isin(TOPIC_NAMES)]
    if len(bad):
        raise ValueError(f"{len(bad)} labels outside the scheme, e.g. review {bad.review_id.iloc[0]}")
    if out.duplicated(["review_id", "labeler"]).any():
        raise ValueError("a labeler labelled the same review twice")
    out["about_game"] = out.about_game.astype(bool)
    return out.reset_index(drop=True)


def export_committed(labels: pd.DataFrame, path) -> pd.DataFrame:
    """labels/topics_hand.csv: review_id, appid, labeler, about_game, topic, translated. No text."""
    out = labels[COMMITTED_COLUMNS].sort_values(["review_id", "labeler"]).reset_index(drop=True)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False)
    return out


def hand_labels(sheets, independent: bool) -> tuple[pd.DataFrame, dict]:
    """Final labels of the sheets, and labeler agreement on the first pass.

    A sheet corrected after labelling keeps its first pass as `<name>.orig.csv`; agreement is
    computed on that file, so a later correction never raises the kappa. `independent`: the second
    labeler confirmed labelling by hand without seeing the first; False marks the kappa as unverified."""
    sheets = [Path(s) for s in sheets]
    first = []
    for s in sheets:
        orig = s.with_name(s.stem + ".orig.csv")
        # an .orig without labels is a backup of the blank sheet, not a first pass
        first.append(orig if orig.exists() and len(read_labels([orig])) else s)
    return read_labels(sheets), {**labeler_agreement(read_labels(first)),
                                  "second labels confirmed as independent": independent}


def gold_labels(labels: pd.DataFrame, primary: str) -> pd.DataFrame:
    """One label per review: the primary labeler's, else the other's (for the F1 against models)."""
    l = labels.assign(_p=(labels.labeler != primary).astype(int)).sort_values(["review_id", "_p"])
    return l.drop_duplicates("review_id").drop(columns="_p").reset_index(drop=True)


# ---------------------------------------------------------------- model clients

def extract_json(text: str) -> str:
    m = re.search(r"\{.*\}", text or "", flags=re.S)
    return m.group(0) if m else (text or "")


class DecisionClient:
    """Typed questions with probabilities through the System One API (session 2, 5.3)."""

    def __init__(self, url: str = OLLAMA_URL + "/v1/systemone", model: str = DECISION_MODEL,
                 session: requests.Session | None = None, headers: dict | None = None, timeout: float = 300):
        self.url, self.model, self.headers, self.timeout = url, model, headers or {}, timeout
        self.session = session or requests.Session()

    def ask(self, state: str, questions: dict = QUESTIONS) -> dict:
        t0 = time.time()
        r = self.session.post(self.url, headers={"Content-Type": "application/json", **self.headers},
                              timeout=self.timeout, json={"model": self.model, "state": state, "questions": questions})
        r.raise_for_status()
        data = r.json()
        data = data.get("result", data)            # Cloudflare envelope
        data["latency_ms"] = round((time.time() - t0) * 1000)
        return data

    def classify(self, state: str) -> dict:
        a = self.ask(state)["answers"]
        topic = a["topic"]
        probs = topic.get("probabilities", {})
        return {"p_about_game": float(a["about_game"]["noul"]), "topic": topic["choice"],
                "topic_conf": float(topic.get("confidence", probs.get(topic["choice"], np.nan)))} | \
               {f"p_{k}": float(probs.get(k, np.nan)) for k in TOPIC_NAMES}


class ChatClient:
    """OpenAI-compatible chat (Ollama, LM Studio...). `client` is injectable for offline tests."""

    def __init__(self, client=None, base_url: str = OLLAMA_URL + "/v1", api_key: str = "ollama",
                 model: str = CHAT_MODEL):
        if client is None:
            from openai import OpenAI       # only where it is installed (Colab)
            client = OpenAI(base_url=base_url, api_key=api_key)
        self.client, self.model = client, model

    def chat(self, messages, temperature: float = 0, max_tokens: int = 600, **kwargs) -> str:
        if isinstance(messages, str):
            messages = [{"role": "user", "content": messages}]
        r = self.client.chat.completions.create(model=self.model, messages=messages, temperature=temperature,
                                                max_tokens=max_tokens, **kwargs)
        return r.choices[0].message.content or ""


LABEL_SCHEMA = {"type": "object",
                "properties": {"about_game": {"type": "boolean"}, "topic": {"type": "string", "enum": TOPIC_NAMES}},
                "required": ["about_game", "topic"]}
CHAT_SYSTEM = ("Label a negative Steam review. about_game = true if: " + ABOUT_GAME["true"] + "; false if: "
               + ABOUT_GAME["false"] + ". topic = one of " + json.dumps(TOPICS) + ". Answer only with JSON.\n"
               "JSON schema:\n" + json.dumps(LABEL_SCHEMA))


def chat_label(state: str, chat: ChatClient) -> dict:
    """Chat-LLM baseline with JSON output (session 2, 1.7), validated by hand against LABEL_SCHEMA."""
    messages = [{"role": "system", "content": CHAT_SYSTEM}, {"role": "user", "content": state}]
    try:
        out = chat.chat(messages, temperature=0, response_format={
            "type": "json_schema", "json_schema": {"name": "TopicLabel", "schema": LABEL_SCHEMA}})
    except Exception:                       # servers without json_schema: rely on the prompt only
        out = chat.chat(messages, temperature=0)
    d = json.loads(extract_json(out))
    if not isinstance(d.get("about_game"), bool) or d.get("topic") not in TOPICS:
        raise ValueError(f"answer outside the schema: {out[:80]!r}")
    return {"about_game": d["about_game"], "topic": d["topic"]}


def classify_frame(df: pd.DataFrame, decision: DecisionClient | None = None, chat: ChatClient | None = None,
                   text_col: str = "review_clean", game_col: str | None = "game", log=print) -> pd.DataFrame:
    """Decision model, keywords and (optionally) chat labels for every row; a failed call is retried once,
    then recorded in `dm_error` / `llm_error`, not fatal."""
    def twice(f):
        try:
            return f()
        except Exception:
            return f()

    rows = []
    t0 = time.time()
    for i, (_, r) in enumerate(df.iterrows(), 1):
        text = r[text_col]
        state = state_text(text, r[game_col] if game_col and game_col in df else None, r.get("language"))
        row = {"review_id": int(r.review_id), "kw_topic": keyword_topic(text)}
        if decision is not None:
            try:
                row |= {f"dm_{k}": v for k, v in twice(lambda: decision.classify(state)).items()}
            except Exception as e:
                row["dm_error"] = repr(e)[:120]
        if chat is not None:
            try:
                row |= {f"llm_{k}": v for k, v in twice(lambda: chat_label(state, chat)).items()}
            except Exception as e:
                row["llm_error"] = repr(e)[:120]
        rows.append(row)
        if i % 100 == 0:
            log(f"  {i:,}/{len(df):,} classified, {(time.time() - t0) / i:.2f} s per review")
    return pd.DataFrame(rows)


def model_versions(models=(DECISION_MODEL, CHAT_MODEL), url: str = OLLAMA_URL,
                   session: requests.Session | None = None) -> pd.DataFrame:
    """Pinned versions: Ollama version, digest (/api/tags) and size details (/api/show) of each model."""
    s = session or requests.Session()
    version = s.get(url + "/api/version", timeout=10).json().get("version")
    tags = {m.get("name"): m for m in s.get(url + "/api/tags", timeout=10).json().get("models", [])}
    rows = []
    for m in models:
        t = tags.get(m) or tags.get(m + ":latest") or {}
        details = s.post(url + "/api/show", json={"model": m}, timeout=30).json().get("details", {})
        rows.append({"model": m, "ollama": version, "digest": t.get("digest"), "modified_at": t.get("modified_at"),
                     "parameter_size": details.get("parameter_size"),
                     "quantization": details.get("quantization_level")})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- metrics

def macro_f1(y_true, y_pred, labels=None) -> float:
    """Macro-F1 over the topics present in the gold labels (a topic nobody labelled has no F1);
    predictions of other topics still count as errors of the true topic."""
    from sklearn.metrics import f1_score
    y_true, y_pred = list(y_true), list(y_pred)
    labels = labels or [t for t in TOPIC_NAMES if t in set(y_true)]
    return float(f1_score(y_true, y_pred, labels=labels, average="macro", zero_division=0))


def kappa(a, b) -> float:
    from sklearn.metrics import cohen_kappa_score
    return float(cohen_kappa_score(list(a), list(b)))


def labeler_agreement(labels: pd.DataFrame) -> dict:
    """Agreement between the two labelers on the reviews both labelled (the 50 double)."""
    both = labels[labels.duplicated("review_id", keep=False)]
    names = sorted(both.labeler.unique())
    if len(names) != 2:
        return {"reviews": 0}
    w = both.pivot(index="review_id", columns="labeler", values=["about_game", "topic"])
    a, b = names
    return {"reviews": len(w), "labelers": f"{a} vs {b}",
            "about_game agreement": float((w[("about_game", a)] == w[("about_game", b)]).mean()),
            "about_game kappa": kappa(w[("about_game", a)], w[("about_game", b)]),
            "topic agreement": float((w[("topic", a)] == w[("topic", b)]).mean()),
            "topic kappa": kappa(w[("topic", a)], w[("topic", b)])}


def evaluate_topics(gold: pd.DataFrame, pred: pd.DataFrame, reviews: pd.DataFrame | None = None) -> pd.DataFrame:
    """Macro-F1 of each method against the gold labels, overall and split into English/Spanish vs other.

    gold: review_id, about_game, topic. pred: review_id plus kw_topic, dm_topic, dm_p_about_game, llm_topic...
    reviews: review_id, language (for the split; may already be in gold)."""
    d = gold.merge(pred, on="review_id", how="inner")
    if "language" not in d and reviews is not None:
        d = d.merge(reviews[["review_id", "language"]].drop_duplicates("review_id"), on="review_id", how="left")
    d["lang_group"] = np.where(d.language.astype(str).isin(SPANISH_ENGLISH), "english+spanish", "other")
    methods = {"keywords": ("kw_topic", None), "decision model": ("dm_topic", "dm_p_about_game"),
               "chat LLM": ("llm_topic", "llm_about_game")}
    rows = []
    for subset, s in [("all", d), ("english+spanish", d[d.lang_group == "english+spanish"]),
                      ("other languages", d[d.lang_group == "other"])]:
        for name, (tcol, acol) in methods.items():
            if tcol not in s or s[tcol].isna().all():
                continue
            ok = s[s[tcol].notna()]
            row = {"subset": subset, "method": name, "reviews": len(ok),
                   "macro_f1": macro_f1(ok.topic, ok[tcol]) if len(ok) else np.nan}
            if acol and acol in ok:
                pa = ok[acol] >= 0.5 if ok[acol].dtype.kind == "f" else ok[acol].astype(bool)
                row["about_game accuracy"] = float((pa == ok.about_game).mean())
                row["about_game kappa"] = kappa(ok.about_game, pa) if ok.about_game.nunique() > 1 else np.nan
            rows.append(row)
    return pd.DataFrame(rows)


def coverage_curve(conf, correct, thresholds=None) -> pd.DataFrame:
    """Automate when confidence >= threshold: coverage and accuracy of the automated ones (session 2, 5.4)."""
    conf, correct = np.asarray(conf, float), np.asarray(correct, bool)
    rows = []
    for t in (np.linspace(0, 1, 101) if thresholds is None else thresholds):
        sel = conf >= t
        rows.append({"threshold": round(float(t), 4), "coverage": float(sel.mean()),
                     "accuracy of automated": float(correct[sel].mean()) if sel.any() else np.nan})
    return pd.DataFrame(rows)


def lowest_threshold(conf, correct, target: float = 0.9) -> dict | None:
    """Lowest threshold whose automated reviews reach `target` accuracy (session 2, exercise 6)."""
    c = coverage_curve(conf, correct)
    ok = c[c["accuracy of automated"] >= target]
    return None if ok.empty else ok.iloc[0].to_dict()


# ---------------------------------------------------------------- on/off-topic of a burst

def burst_windows(incidents: pd.DataFrame, episodes: pd.DataFrame | None = None,
                  check: pd.DataFrame | None = None, valve: pd.DataFrame | None = None) -> pd.DataFrame:
    """Bursts to label, with their ground truth: incidents (topic_type from the sources), alert episodes
    outside incidents (topic_type from the hand check sheet) and Valve's removed days (off_topic by Valve).

    `valve` is silver/valve_daily.parquet (appid, day, removed). As in the Valve screen (plan D13), only
    days with at least VALVE_MIN_DAY removed reviews count; days less than a week apart form one burst, and a run
    that overlaps a listed incident of the same game is skipped (it is already scored as that incident)."""
    from radar.config import VALVE_LEAF_DAYS, VALVE_MIN_DAY
    one = pd.Timedelta(days=1)

    def overlaps(appid, start, end):
        return bool(((incidents.appid == appid) & (incidents.start_day - one <= end)
                     & (incidents.end_day + one >= start)).any()) if len(incidents) else False

    rows = [{"burst_id": i.incident_id, "appid": int(i.appid), "start": i.start_day, "end": i.end_day,
             "truth": i.get("topic_type"),
             "source": f"incident ({i.source_type})" if "source_type" in incidents else "incident"} for _, i in incidents.iterrows()]
    if episodes is not None and len(episodes):
        truth = check.set_index("episode_id").topic_type if check is not None and "topic_type" in check else pd.Series(dtype=str)
        for _, e in episodes.iterrows():
            if not overlaps(e.appid, e.start, e.end):
                rows.append({"burst_id": e.episode_id, "appid": int(e.appid), "start": e.start, "end": e.end,
                             "truth": truth.get(e.episode_id, pd.NA), "source": "episode"})
    if valve is not None and len(valve):
        v = valve[valve.removed >= VALVE_MIN_DAY].sort_values(["appid", "day"])
        # as in the Valve screen, flagged days less than a week apart form one period
        run = ((v.appid.diff() != 0) | (v.day.diff() > pd.Timedelta(days=VALVE_LEAF_DAYS))).cumsum()
        for _, r in v.groupby(run):
            appid, start, end = int(r.appid.iloc[0]), r.day.iloc[0], r.day.iloc[-1]
            if not overlaps(appid, start, end):
                rows.append({"burst_id": f"valve_{appid}_{start:%Y%m%d}", "appid": appid, "start": start,
                             "end": end, "truth": "off_topic", "source": "valve"})
    return pd.DataFrame(rows, columns=["burst_id", "appid", "start", "end", "truth", "source"])


def assign_bursts(reviews: pd.DataFrame, bursts: pd.DataFrame, day_col: str = "sample_day") -> pd.DataFrame:
    """Negative reviews of each burst's days (a review can belong to several bursts)."""
    neg = negatives(reviews)
    day = pd.to_datetime(neg[day_col])
    if getattr(day.dt, "tz", None) is not None:
        day = day.dt.tz_localize(None)
    parts = []
    for _, b in bursts.iterrows():
        m = (neg.appid.astype(int) == b.appid) & (day >= b.start) & (day <= b.end)
        parts.append(neg[m].assign(burst_id=b.burst_id))
    return pd.concat(parts, ignore_index=True) if parts else neg.iloc[0:0].assign(burst_id=None)


BURST_KEYS = ["review_id", "burst_id", "appid", "sample_day"]


def classify_bursts(neg: pd.DataFrame, decision: DecisionClient | None, path, log=print,
                    chat: ChatClient | None = None) -> pd.DataFrame:
    """Labels of the burst negatives (assign_bursts output) by the decision model and/or the chat model,
    cached in `path` (Drive), one file per model.
    Each review is classified once even if it is in two bursts. A later run (round 3) classifies only
    the reviews not yet in the cache and rebuilds the rows for the current bursts, so new reviews are
    never skipped. appid and sample_day are kept for 08_privacy. The file is rewritten only if it changes."""
    path = Path(path)
    old = pd.read_parquet(path) if path.exists() else None
    done = (pd.DataFrame({"review_id": pd.Series(dtype="int64")}) if old is None else
            old.drop(columns=BURST_KEYS[1:], errors="ignore").drop_duplicates("review_id"))
    for c in {"dm_error", "llm_error"} & set(done):       # a failed call is not an answer: ask again
        done = done[done[c].isna()]
    todo = neg.drop_duplicates("review_id")
    todo = todo[~todo.review_id.isin(done.review_id)]
    if len(todo):
        new = classify_frame(todo, decision, chat, log=log)
        errors = {c: f"{new[c].notna().mean():.2%}" for c in new if c.endswith("_error")}
        log(f"{len(todo):,} new reviews classified; model errors after one retry: {errors or 'none'}")
        done = pd.concat([done, new], ignore_index=True)
    out = done.merge(neg[BURST_KEYS], on="review_id")
    key = lambda d: d[BURST_KEYS].astype(str).sort_values(BURST_KEYS).reset_index(drop=True)
    if old is None or len(todo) or not key(old).equals(key(out)):
        path.parent.mkdir(parents=True, exist_ok=True)
        out.to_parquet(path, index=False)
    return out


def burst_topic_type(pred: pd.DataFrame, p_col: str = "dm_p_about_game", min_reviews: int = 1) -> pd.DataFrame:
    """Per burst: share of negatives with about_game = no (p < 0.5); off_topic if that share >= 0.5.
    `p_col` may be a probability or a yes/no answer (`llm_about_game` of the chat model)."""
    p = pred.dropna(subset=[p_col])
    g = p.assign(off=(p[p_col].astype(float) < 0.5)).groupby("burst_id")
    out = pd.DataFrame({"reviews": g.size(), "share_off": g.off.mean()}).reset_index()
    out = out[out.reviews >= min_reviews]
    out["predicted"] = np.where(out.share_off >= 0.5, "off_topic", "on_topic")
    return out


def corrected_cut(confusion: pd.DataFrame, method: str = "decision model") -> tuple[float, float, float]:
    """Cut on a burst's share of "not about the game" answers once the model's errors on the hand labels are
    taken into account (adjusted classify and count; exploratory, plan section 5).

    If a share q of the reviews is off-topic the model answers "no" to q * tpr + (1 - q) * fpr of them, so
    q >= 0.5 is the same as share_off >= (tpr + fpr) / 2. `confusion` = labels_about_game_confusion, from the
    300 hand labels: no burst is read. Returns (cut, tpr, fpr)."""
    c = confusion[confusion.method == method].set_index("hand label")
    rate = c["model no"] / (c["model yes"] + c["model no"])
    tpr, fpr = float(rate["no"]), float(rate["yes"])
    if tpr <= fpr:
        raise ValueError(f"{method} does not separate the two answers (tpr {tpr:.2f}, fpr {fpr:.2f})")
    return (tpr + fpr) / 2, tpr, fpr


def corrected_share_interval(share, reviews, tpr: float, positives: int, fpr: float, negatives: int, z: float = 1.96):
    """95 % interval of the true off-topic share of a burst, from the share the model marks (Rogan-Gladen estimate
    with the Lang-Reiczigel interval, equations 8-12 of Lee et al. 2026, arXiv:2511.21140). It counts both the
    sampling of the burst and that of the hand labels, and assumes the error rates are the same in every burst."""
    p, n = np.asarray(share, dtype=float), np.asarray(reviews, dtype=float)
    p, n = (n * p + z * z / 2) / (n + z * z), n + z * z
    q1, m1 = (positives * tpr + 1) / (positives + 2), positives + 2
    q0, m0 = (negatives * (1 - fpr) + 1) / (negatives + 2), negatives + 2
    theta = (p + q0 - 1) / (q0 + q1 - 1)
    v0, v1 = q0 * (1 - q0) / m0, q1 * (1 - q1) / m1
    centre = theta + 2 * z * z * (-(1 - theta) * v0 + theta * v1)
    half = z * np.sqrt(p * (1 - p) / n + (1 - theta) ** 2 * v0 + theta ** 2 * v1) / (q0 + q1 - 1)
    return np.clip(centre - half, 0, 1), np.clip(centre + half, 0, 1)


def corrected_agreement(types: pd.DataFrame, bursts: pd.DataFrame, confusion: pd.DataFrame,
                        method: str = "decision model", draws: int = 2000, seed: int = 42) -> dict:
    """burst_agreement with the corrected cut, and the 95 % range of the cut and of the agreement when the two
    error rates are redrawn (binomial): they come from few hand labels."""
    def agreement(cut):
        p = types[["burst_id", "share_off"]].assign(predicted=np.where(types.share_off >= cut, "off_topic", "on_topic"))
        return burst_agreement(p, bursts)
    cut, tpr, fpr = corrected_cut(confusion, method)
    c = confusion[confusion.method == method].set_index("hand label")
    n = c["model yes"] + c["model no"]
    rng = np.random.default_rng(seed)
    cuts = (rng.binomial(n["no"], tpr, draws) / n["no"] + rng.binomial(n["yes"], fpr, draws) / n["yes"]) / 2
    known = types[["burst_id", "share_off", "reviews"]].merge(bursts[["burst_id", "truth", "source"]], on="burst_id").dropna(subset=["truth"])
    right = (known.share_off.to_numpy()[None, :] >= cuts[:, None]) == (known.truth == "off_topic").to_numpy()[None, :]
    news = known.source.isin(["incident (news)", "incident (both)"]).to_numpy()
    episodes = (known.source == "episode").to_numpy()          # alert episodes outside incidents, typed in the hand check
    low, high = corrected_share_interval(known.share_off, known.reviews, tpr, int(n["no"]), fpr, int(n["yes"]))
    reading = np.where(low > 0.5, "off_topic", np.where(high < 0.5, "on_topic", "undecided"))
    def decided(group):
        r, t = reading[group], known.truth.to_numpy()[group]
        return {"bursts": int(group.sum()), "undecided": int((r == "undecided").sum()),
                "decided": int((r != "undecided").sum()), "decided and right": int((r == t).sum())}
    interval = lambda x: [round(float(v), 3) for v in np.percentile(x, [2.5, 97.5])]
    return {"cut": cut, "cut 95% range": interval(cuts), "tpr": tpr, "fpr": fpr, **agreement(cut),
            "agreement 95% range (cut only)": interval(right.mean(axis=1)),
            "news bursts": int(news.sum()),
            "agreement, news bursts": float((((known.share_off >= cut) == (known.truth == "off_topic"))[news]).mean()) if news.any() else np.nan,
            "agreement, news bursts 95% range (cut only)": interval(right[:, news].mean(axis=1)) if news.any() else None,
            "only bursts whose 95% interval excludes one half": {"news": decided(news), "Valve only": decided(~news & ~episodes),
                                                                 "episodes": decided(episodes)}}


def burst_agreement(predicted: pd.DataFrame, bursts: pd.DataFrame) -> dict:
    """Agreement and Cohen's kappa of the predicted on/off-topic against the ground truth, overall and with
    the number of bursts per source (news and Valve incidents apart, the two halves of the target)."""
    bad = set(bursts.truth.dropna()) - {"on_topic", "off_topic"}
    if bad:
        raise ValueError(f"unknown topic_type {sorted(bad)}: use on_topic or off_topic")
    d = predicted.merge(bursts[["burst_id", "truth", "source"]], on="burst_id").dropna(subset=["truth"])
    if d.empty:
        return {"bursts": 0}
    return {"bursts": len(d), "agreement": float((d.predicted == d.truth).mean()),
            "agreement of always answering the commonest type": float(d.truth.value_counts(normalize=True).max()),
            "kappa": kappa(d.truth, d.predicted) if d.truth.nunique() > 1 or d.predicted.nunique() > 1 else np.nan,
            "by source": {s: {"bursts": len(g), "agreement": float((g.predicted == g.truth).mean())}
                          for s, g in d.groupby("source")},
            "truth -> predicted": {f"{t} -> {p}": int(n) for (t, p), n in d.groupby(["truth", "predicted"]).size().items()},
            "bursts without classified negatives": int((~bursts[bursts.truth.notna()].burst_id.isin(predicted.burst_id)).sum())}
