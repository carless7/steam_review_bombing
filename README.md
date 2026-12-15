# Steam Review Radar · deliverable 2 (implementation)

This repository builds the project that our proposal described. To get up to speed, read this README, then `docs/digest.md` (the proposal on two pages, with every number) and `docs/proposal.ipynb` (the proposal we delivered on 3 Dec 2026). Sections 1–7 of the proposal are what we promised; this repository delivers it.

**Then read `docs/plan.md`:** the implementation plan and the decisions D1–D15 taken on 12–13 Dec 2026 (they complete section 3 below). **What is done and what is left: `docs/status.md`** (keep it updated). The split of the work by tracks ended on 15 Dec (`docs/parallel.md` is kept as a record). Problems go to `docs/issues.md`.

**To do, with priorities:** [issue #44](https://github.com/carless7/steam_review_bombing/issues/44). State of the goals: `PYTHONPATH=src python -m radar.goals`. Agents start at `AGENTS.md`.

- Course: Big Data Projects (Projecte Big Data, 103090-2627), MSc in Informatics Engineering, Universitat de Lleida.
- Group of 3: Carles Sánchez, Matias Medina, Oriol Soldevila.
- Proposal repository (read-only reference): https://github.com/TheSmuks/bigdata-proposal
- **Deadline for deliverable 2: 17 December 2026.** The proposal planned two weeks from 3 Dec; from 12 Dec that leaves five days, so follow the priorities in section 10.

## 1. What the assignment asks for deliverable 2

> "That second deliverable will add the implementation and results of the project, altogether with the issues you found during it."

Delivered as a Jupyter notebook plus a 10–15 min talk in class. The proposal says deliverable 2 **extends the same notebook**: `deliverable2.ipynb` is a copy of the proposal, and section 8 is filled in:

- **8.1 Implementation:** one subsection per pipeline step, code plus a short explanation.
- **8.2 Results:** one subsection per goal, with the metric fixed in §6.4.
- **8.3 Issues found:** what did not work as planned and what we changed.
- **8.4 Conclusions and future work.**

The course values using its own methods (session 0 privacy, session 1 outliers/visualisation/ML, session 2 LLMs/RAG/decision models). Reuse how class did things (see `resources/`, section 7 below).

## 2. The project in one paragraph

Steam shows a review score label per game, and it drives sales. A **review bomb** is a coordinated wave of negative reviews about something outside the game (off-topic, coordinated, temporary), such as Helldivers 2 and the PSN account requirement in May 2024. A **real collapse** is about the game itself (on-topic, sustained), such as the Cities: Skylines II performance in 2023. Valve flags off-topic periods by hand. The radar collects reviews, **detects** abnormal days, **classifies** what the reviews are about (bomb or real problem, which topic), lets an analyst **ask the reviews** with RAG, and **publishes** data with privacy guarantees. It changes no score: it publishes the evidence.

## 3. Decisions already taken (do not re-decide without asking the team)

**Six case-study games** (Steam appid):

| Game | appid | Role |
|---|---|---|
| Helldivers 2 | 553850 | off-topic bomb (PSN account, May 2024) |
| Overwatch 2 | 2357570 | bomb at Steam release (Aug 2023), free to play |
| Cities: Skylines II | 949230 | on-topic collapse (performance, 2023) |
| Cyberpunk 2077 | 1091500 | bad launch, then recovery |
| No Man's Sky | 275850 | redemption arc |
| Baldur's Gate 3 | 1086940 | planned as the control without incidents; it has a documented off-topic wave (Dec 2024) |

The detection goal needs **≥ 10 documented incidents** over different games. The six have 13 incidents, 9 of them with enough history to judge. So 23 more games are followed only around their incidents, and two others (Terraria and Stardew Valley) as store-wide controls (D3, D13). The incident list has 59 rows.

**Goals and metrics** (§1.3 and §6.4 of the proposal, fixed before implementation):

| Goal | Ground truth / baseline | Metric to report |
|---|---|---|
| Bomb detection | Incident list (≥ 10 incidents), fixed before tuning; history replayed day by day with past data only | Recall ≥ 80 % (overall and per incident), detection within 48 h, precision checked by hand on every flagged day (done on a sample: D6) |
| On/off-topic of a burst | Valve's off-topic periods + our hand labels | Agreement ≥ 80 %, Cohen's κ |
| Complaint topics | 300 hand-labelled negative reviews (50 labelled by two of us → Cohen's κ); keyword baseline from §5.2.13, split English/Spanish vs other languages | Macro-F1, clearly above keywords |
| Review Q&A (RAG) | 30 questions with known source reviews | hit@5 ≥ 0.8; answers "I don't know" when absent |
| Vote model | Majority baseline; same model with leaky features | ROC-AUC on a time-based test split, with and without leakage |
| Privacy release | Non-private statistics | No published record with k < 5; DP daily counts, relative error < 10 % on days with > 100 reviews; ε documented |

If a goal is not met, report it honestly in 8.2 and explain in 8.3. Never adjust a target after seeing results.

**Pipeline** (§6.2): Ingest → Clean → Incident list → Explore → Bomb detector → Topic labels → On/off-topic of a burst → Review Q&A → Vote model → Privacy release. The incident agent (P10) is **out**.

- **Bomb detector:** robust z (median/MAD) and IQR on daily negatives and on their share; Isolation Forest on reviewer features (share under 1 h played, new languages, duplicate text, account activity). It must be **causal**: each day compared only with the 28 days before it, with a day-of-week term and a floor on the MAD. It discounts store-wide events with the control games (sales, Steam Awards). It is evaluated on the incident list by replaying the history day by day.
- **Topic labels:** an LLM / decision model with typed outputs: *about the game?* (yes/no) and *topic* (choice), with probabilities. Auto-accept above a threshold; the rest goes to manual labelling. Fixed model version, temperature 0.
- **On/off-topic:** aggregate the topic labels over the reviews of each flagged day.
- **Review Q&A:** embeddings + ChromaDB, hybrid with BM25, grounded answers with citations, hit@k on 30 questions.
- **Vote model:** target `voted_up`, features planned as known at review time (edited reviews carry the length of their current text), time-based split, majority baseline, logistic regression, gradient boosting, leakage experiment.
- **Privacy release:** author fields in bands, k ≥ 5, drop rare languages from public tables, Laplace noise on daily counts, measure information loss.

**Architecture** (§6.1): raw (JSON pages as received, never modified) → bronze (Parquet by appid and month, SteamID hashed, schema check) → silver (typed, dedup, daily series, topic labels, embeddings) → products. pandas for one game, DuckDB across games. LLMs run locally (Ollama), so the models of the pipeline send no review text to a third party; two review passes of the labels and question drafts did use cloud assistants (8.1.6).

**Cut to fit the time** (§6.6): Kaggle dump only as a backup; Valve's filter on/off compared only around known incidents; the players-online collector was cut (D11); the LLM reads negatives of flagged days plus a random sample, not every review; no incident agent.

**Team tracks** (§6.6), as planned in the proposal; the split ended on 15 Dec and the player collector was cut:
- A, data and detector: full crawl and player collector → detector on the incident list → control games and thresholds.
- B, text and LLMs: incident list → 300 hand labels and LLM topics → on/off-topic, topic evaluation, RAG.
- C, models and privacy: silver tables → vote model → privacy release.
- The last days: all three on results, issues and the talk.

## 4. Privacy rules (non-negotiable)

- The SteamID is a direct identifier. Replace it with `sha256(f"{SALT}:{steamid}")[:16]` **at ingestion**. The salt comes from the Colab secret `STEAM_SALT`, or from `MyDrive/BigData/salt.txt`. All three of us must use **the same salt**. Never write the salt in code, notebooks or the repo.
- Raw pages contain SteamIDs: they stay in our private Drive folder, **never in git**, never in a shared link.
- Never download profile names or avatars.
- Strip URLs, @mentions, e-mails and profile links from review text before embeddings or RAG answers.
- Hand-label files committed to git hold `review_id` + labels only, no review text and no author fields.
- ε budget: 0.5 daily counts + 0.3 daily negatives = **0.8 per account and game**, for a fixed list of games and days (sensitivity 1: one review per account per game, disjoint days). The topic counts use ε = 0.2 for the counting step only: their days and their sample of up to 500 negatives per burst come from the exact data, so they do not add up to a guarantee of 1 (8.2.6).
- Exact author fields are a fingerprint: language + num_reviews + exact playtime_forever make 97.3 % of authors unique; bands make 0.2 %.

## 5. Data access: what we already learned (§5.2 of the proposal)

**Reviews:** `GET https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/`, no key. The old `store.steampowered.com/appreviews` was retired on 22 Oct 2026 and now redirects to the store home, so use `allow_redirects=False` and treat any redirect as an error.

These parameters worked as plain query parameters on 1 Dec 2026:

```python
params = {"appid": appid, "cursor": cursor, "num_per_page": 100,
          "filter": 1,           # most recent first (needed to page through the history)
          "review_type": 0,      # all
          "purchase_type": 1,    # all
          "languages[0]": "all", "day_range": 0,
          "filter_offtopic_activity": 0}   # 1 = Valve's off-topic filter on
# response JSON: r.json()["response"] -> {"query_summary": {...}, "reviews": [...], "cursor": "..."}
```

- Start with `cursor="*"`. Stop when there are no reviews, or when the cursor is empty or repeats. Dedup by `recommendationid`.
- Be polite: sleep about 1 s between calls; on HTTP 429 back off (30 s × attempt). Cache every raw page as one JSON line, so the crawl is resumable.
- The Steamworks page for this API says parameters can also go in `input_json` and that it has **date filters**. Check the docs: crawling only windows around incidents (plus control windows) could replace the full history for the big games and save many hours.
- Volume: the six games total about **4.06 M reviews** (HD2 1.20 M, CP77 1.02 M, BG3 0.88 M, OW2 0.43 M, NMS 0.43 M, CS2 0.10 M). That is about 40,600 calls, more than 11 hours at 1 call/s, and about 3–4 GB of raw JSON. Colab disconnects, so the crawler must resume, and it may be better to run it outside Colab or across several sessions.
- Fields per review: `recommendationid`, `language`, `review`, `timestamp_created`, `timestamp_updated`, `voted_up`, `votes_up`, `votes_funny`, `weighted_vote_score`, `comment_count`, `steam_purchase`, `received_for_free`, `written_during_early_access`, and `author.{steamid, num_reviews, playtime_forever, playtime_last_two_weeks, playtime_at_review, last_played}`.
- **Totals:** `query_summary` (`total_reviews`, `total_positive`, `total_negative`, `review_score_desc`) with `filter_offtopic_activity` 0 vs 1. The two totals are fetched seconds apart, so new reviews make small differences (HD2 +10) that are noise. The proposal advised comparing review IDs; we compare the removed counts per day instead (D2).
- **Players online:** `https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/?appid=…` returns one number, with no history. Not collected (D11).
- **Metadata:** `https://store.steampowered.com/api/appdetails?appids=…&cc=es&l=english`.

**Findings that shape the implementation:**
- 5,000 recent reviews cover about 1 week for popular games and 3 months for CS2. The naive baseline (§5.2.9, whole-window median, MAD floor of 1) flagged 9 days, all CS2 (529 negatives on 24 Sep 2026). It uses future days, so the real detector must be causal.
- **Store-wide events:** the Steam Awards nominations (23 Nov 18:00 → 30 Nov 18:00 UTC, 2026) tripled Overwatch 2's reviews, 79 % positive, and moved CS2 too. Sales and awards move every game at once: compare with control games.
- **Leakage:** `playtime_forever`, `playtime_last_two_weeks` and `last_played` are measured at crawl time, after the review (`playtime_forever > playtime_at_review` in 58.1 % of reviews). Only `playtime_at_review` is legal for the vote model.
- **Text:** median 34 characters, 38 % under 20 characters, 26–29 languages per game, memes and ASCII art. The keyword baseline (English + Spanish regex, 5 topics) matches at most a third of negative reviews.
- Valve's filter removed 7,670 reviews (Cyberpunk) and 1,627 (CS2) but **0** for Helldivers 2 and Overwatch 2. Valve's labels are weak ground truth only.

## 6. Environment and storage

- The notebooks run in **Google Colab** with Google Drive mounted. Data lives in `MyDrive/BigData/data/` (`raw/`, `bronze/`, later `silver/`). The proposal's raw sample (50 pages per game, 1 Dec 2026) is already there and can be reused.
- The Drive folder is shared only with the three of us, never "anyone with the link".
- To use code from this repo in Colab: `!git clone` the repo (or pull it) and add `src/` to `sys.path`.
- LLMs in Colab: use a T4 GPU runtime and run Ollama inside the VM, exactly as session 2 does (`resources/s2`, Part 0: backend `colab_ollama`, chat model `granite4:3b`, light fallback `granite4:1b`, OpenAI-compatible client at `http://localhost:11434/v1`). Decision models as in session 2 Part 5 (System One API, `tev1:4b-q8_0` on Ollama; `tev1:0.8b` is a comparison row). Pin model versions and use temperature 0.
- Embeddings: a multilingual sentence-transformers model, computed once and stored.
- `requirements.txt` lists the Python packages.
- Outside Colab, run from the repository root with `src` on the path (PowerShell: `$env:PYTHONPATH = "src"`; bash: `export PYTHONPATH=src`):
  - tests: `python -m unittest discover -s tests -v`
  - crawl (resumable, plan §3): `python -m radar.crawl all --last 2026-12-11`; data goes to `$RADAR_DATA`, the Drive folder in Colab, or `./data`.
  - raw → bronze → silver: `python -m radar.clean` (needs the team salt in `$STEAM_SALT` or `salt.txt` next to the data folder; never a new one).
- **Run order in Colab** (each notebook reads what the previous ones saved in Drive):
  1. `01_ingest` (crawl; resumable) → `02_clean` (bronze and silver; the three of us must see the same salt fingerprint) → `03_explore`.
  2. After `labels/incidents.csv` is frozen: `04_detector` → the "deep samples" cells of `01_ingest` → `02_clean` again (adds `silver/deep_reviews`).
  3. `05_labels` and `06_rag` on a **T4 GPU** runtime (Ollama in the VM; we ran them on our own GPU instead) → `07_vote` → `08_privacy` (topic counts need `05_labels`).
  4. `deliverable2.ipynb` reads the saved outputs.
  5. **Publish into the repo:** `python -m radar.publish` (in Colab: `!cd /content/steam_review_bombing && PYTHONPATH=src python -m radar.publish`, or locally with `$RADAR_DATA` pointing at a copy of the Drive folder), then commit `results/`, `release/` and `labels/`. It copies only the metric tables, the privacy release and the ID-only label files, and refuses to write anything with a SteamID, text or author column, a `review_id` outside `labels/`, or exact counts in `release/` (the test suite runs the same check on what is committed). `results.load` reads the repo's `results/` when the data folder is absent, so a clone has every result without a rerun. Raw, bronze and silver never go into git.

## 7. Course material (`resources/`, not in git)

- `resources/s0/`: privacy (identifiers vs quasi-identifiers, uniqueness, k-anonymity, Laplace DP, composition, information loss). PDFs only.
- `resources/s1/`: visualisation, **outliers** (IQR, z/MAD, Isolation Forest, remove vs keep vs flag) and **end-to-end ML** (types and memory, Parquet, leakage, baselines, thresholds, test set). Notebooks with solutions.
- `resources/s2/`: **local LLMs, embeddings, ChromaDB, RAG with hit@k and hybrid BM25, decision models with probabilities**. Reuse its backend and helper code.
- `resources/s3/`: probabilistic sketches. Not used (a side note only).

## 8. Proposed repository layout

```
README.md                 this file
deliverable2.ipynb        THE deliverable: the proposal (sections 1–7) + section 8 filled in, runs in Colab
notebooks/                one notebook per stage (01_ingest, 02_clean, 03_explore, 04_detector, 05_labels, 06_rag, 07_vote, 08_privacy)
src/radar/                importable code used by the notebooks (crawl, clean, detect, profiles, labels, rag, vote, privacy)
labels/                   incidents.csv (with a source URL per incident), hand labels (review_id + label only)
results/                  metric tables of every stage notebook, copied by `python -m radar.publish`
release/                  the privacy release (DP counts, k-anonymous table), copied by `python -m radar.publish`
docs/                     proposal.ipynb, digest.md, plan.md (plan and decisions), status.md (done / left), issues.md (log every problem the day it happens, for 8.3)
resources/                course material (gitignored)
data/                     local scratch only (gitignored)
```

`.gitignore` must cover `data/`, `resources/`, `*.parquet`, `*.jsonl`, `salt.txt`, `.env`, the ChromaDB folder and Ollama logs.

## 9. How to work in this repo

- **Plan before coding.** Agree on each step with the team before implementing it.
- One pipeline step at a time: code in `src/radar/`, a stage notebook that runs it in Colab, a quick check of the output, a commit.
- **Notebooks are hard to merge:** one person edits a stage notebook at a time. `deliverable2.ipynb` is assembled at the end from the stage results (it can read saved outputs from Drive).
- Every number written in text, slides or the talk must come from a saved notebook output. Never invent or estimate a result.
- Log every problem in `docs/issues.md` with a date, what happened and what we changed. It becomes section 8.3.
- Keep the proposal's numbers reproducible (same salt, same raw pages).
- Update the "Use of generative AI" note at the top of `deliverable2.ipynb`.
- Commit messages in English, short and imperative.

## 10. Priorities if time runs short (suggested; confirm with the team)

1. Ingest (full history or incident windows) + incident list + causal detector evaluated on it (detection goal). This is the core.
2. Vote model with the leakage experiment, and the privacy release. Both are cheap: no LLM needed.
3. LLM topic labels on a sample + on/off-topic of flagged bursts (topics and on/off-topic goals).
4. RAG over reviews with hit@5 on 30 questions.
5. The player collector, extra games, the dashboard polish.
