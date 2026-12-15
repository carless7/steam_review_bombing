# Status: what is done and what is left

Last update: Tue 15 Dec 2026, afternoon (track A: 8.2.1 text, laptop raw deleted). Deadline: Thu 17 Dec. Decisions are in `docs/plan.md` (D1–D15), problems in `docs/issues.md`, the run order of the notebooks in the README. Tick a box and update the date when something changes. **Who does what until Thu, and the prompts for our agents: `docs/parallel.md`.**

**What is left is in the GitHub issues, with priorities: start at [#44](https://github.com/carless7/steam_review_bombing/issues/44).** This file records what was done. `python -m radar.goals` shows the state of each goal.

Legend: [x] done · [~] in progress · [ ] to do. "Code" means written and tested offline (124 tests); "run" means executed on the real data with the team salt, with saved outputs.

## 1. Done

**Plan and records**
- [x] Implementation plan with decisions D1–D15, pre-registered detector (plan §4) and protocols for every goal (plan §5–8)
- [x] Issues log (`docs/issues.md`), the source of section 8.3
- [x] Run order of the notebooks (README §6)

**Code (`src/radar/`, tested offline)**
- [x] `crawl.py`: daily series by date window, Valve weekly comparison, extra-game windows, Valve days, deep samples of negatives, Valve screen of SteamSpy's top games, windows around Valve periods, store-wide controls (D13); resumable
- [x] `clean.py`: raw → bronze (SteamID hashed at ingestion, schema check, `hardware` dropped) → silver (daily series, Valve tables, cleaned reviews, deep reviews)
- [x] `detect.py`: causal detector (baseline = 28 calendar days, gaps allowed), store-wide discount, cold-start rule, Isolation Forest variant, evaluation, precision sampling, sensitivity table
- [x] `labels.py`: topic scheme, keyword baseline, 300-review sample, labelling sheets, decision-model and chat clients, macro-F1, κ, thresholds, on/off-topic of bursts
- [x] `rag.py`: corpus, multilingual embeddings, ChromaDB, BM25 (CJK-aware), hybrid RRF, hit@k, grounded answers with citations and refusals
- [x] `vote.py`: legal vs leaky features, time split, baseline, logistic regression, gradient boosting, leakage experiment
- [x] `privacy.py`: Laplace DP daily counts, k ≥ 5 review table, information loss, detector on DP counts, uniqueness
- [x] `results.py`: every notebook saves its metrics to `results/` (with time and commit) for the deliverable
- [x] `publish.py`: copies the publishable outputs (results, privacy release, ID-only labels) into the repo after a safety check; `results.load` reads them from a plain clone
- [x] Gap review of 13 Dec (issues log): series start at the first review (cold start in Valve windows), incident-list check and Valve-row drafts, Valve ground truth by days, per-day precision and intervals, DP release drawn once without a seed, DP topic counts, no "Game: nan" in the model input

**Notebooks (`notebooks/`, no outputs yet)**
- [x] 01 ingest · 02 clean · 03 explore · 04 detector · 05 labels · 06 RAG · 07 vote · 08 privacy
- [x] 02, 03, 04, 07 and 08 executed end to end on a temporary copy of the data with a dummy salt (code check only, not results)
- [x] 05 (except the bursts) and 06 ran on the official silver on Matias's own GPU (14 Dec; see the runs below). Before that, their smoke-test cells pass on CPU (14 Dec): 06's embedding model; 05 on stock Ollama 0.40.22 with `/v1/systemone` (`tev1:0.8b` digest `abc31fdb0bf5…`, Q8_0; `granite4:3b` digest `89962fcc7523…`, Q4_K_M; 3 made-up reviews in 18 s, no errors). If Colab pulls other digests, `labels_model_versions` records them: note it in the issues log. 05's smoke test also passes on Matias's own GPU (RTX 3080, same Ollama version and digests, no errors; 14 Dec), so 05 and 06 can run there instead of a T4
- [x] 02, 03, 07 and 08 executed on a synthetic copy of round 1 only (no `deep/`, `daily_valve/`, `valve_screen/`, empty incident list): 0 problems, every cell runs (13 Dec, afternoon)
- [x] Freeze gate: `INCIDENTS_FROZEN` in `radar/config.py` (see `labels/README.md`); `04_detector`, the detector cell of `08_privacy`, the 300 sample of `05_labels` (also needs the deep samples) and the RAG corpus of `06_rag` (deep samples) refuse to run before

**Labels and inputs**
- [x] `labels/incident_candidates.md`: candidates with sources (news incidents of the six games, off-topic bombs of the extra games, six on-topic collapses of other games), UTC start days and an inclusion rule written before the freeze
- [x] `labels/deep_days_candidates.csv`: the days of the dated candidates for the deep crawl
- [x] Templates: `labels/incidents.csv`, `labels/rag_questions.csv` (headers only)

## 2. In progress

- [x] Overnight crawl (12 Dec 22:05 → 13 Dec 03:23 UTC, 16,409 calls): full daily series of the six games, Valve weekly totals, five extra games; then Metro: Last Light Redux and the six on-topic games (1,539 calls)
- [x] Restarted chain, part 1 (13 Dec 10:53 → 15:58 UTC, after a Windows Update reboot at 04:13 UTC stopped the first one): the **Valve screen**, 12,204 calls
- [x] Chain, part 2 (13 Dec 16:05 → 23:44 UTC, paused 16:19–17:36 for a laptop suspend; 14,293 calls after the restart), every step exit 0 and every raw file parses: deep samples of the candidates (778 calls) → rest of the Valve days (1,737) → windows around the Valve periods (2,918; 40 periods, the 9 store-wide ones skipped, D15) → deep samples of the Valve periods (1,228; 259 days) → the two store-wide controls, Terraria and Stardew Valley, 3,816 days each (7,632)

## 3. Left to do

**Data**
- [x] Check the crawl logs (`data/logs/`, 13 logs, 14 Dec 01:00): every job finished, in its own run or in a later resumed one (the runs cut by the 04:13 reboot, the D15 restart and the laptop suspend); one HTTP 502, retried; every raw file parses
- [x] Valve screen done (13 Dec 15:58 UTC): 49 periods in 17 games, `labels/valve_periods.csv`
- [x] `labels/steam_events.csv` (48 Steam sales and award windows, each with a Valve source, plan D15): 9 of the 49 Valve periods are store-wide (Autumn Sale 2018, Summer Sale 2019, Autumn Sale 2021, three games each); `detect.valve_incident_rows` drafts 40 Valve rows (7 cut to 30 days, 5 overlap a news incident)
- [x] Upload round 1: only `raw/weekly_valve/` was still needed (round 2 replaced `raw/daily/`). Uploaded on Mon 14 Dec as `weekly_valve.zip` (no manifest), checked locally: 6 files, 3,330 lines that all parse (1,665 weeks, filter off and on), `radar.clean` 0 problems, 172 weeks with removed reviews (the 107 + 65 weeks of round 2's `daily_valve/`), `03_explore` runs end to end with the Valve section. Now in `BigData/data/raw/weekly_valve/` (md5 checked), zip deleted
- [x] Upload round 2: on Drive since Mon 14 Dec, extracted into `BigData/data/{raw,labels,work}`; all 180 files match the manifest-checked copy (md5). `data/upload/round2_raw.zip` on Carles's laptop was **ready and checked** (355 MB, 179 files: `raw/daily/` again (replace), `raw/daily_valve/`, `raw/deep/`, `raw/valve_screen/`, `raw/first_day.json`, `labels/valve_periods.csv`, `work/deep_days_valve.csv`; rounds 1 + 2 unzipped together, `radar.clean` with a dummy salt: 0 problems, 24,931 game-days in 31 games), steps in `docs/data_upload.md`; then `02_clean` again. A second copy was checked off Drive on Mon 14 Dec: all 179 sha256 match the manifest, `radar.clean` with a throwaway salt gave the same counts (24,931 game-days, 1,204 Valve days, 185,187 deep and 1,985,654 sampled reviews, 0 problems), and 03, 07 and 08 ran end to end on round 2 alone (03 skips the Valve weekly section without round 1's `raw/weekly_valve/`; 08 skips its detector cell). Deep days missing from that silver: HD2 2025-05-27 (crawl pending, below), four pre-launch S−1 days, and ROME II 2021-05-26, which had 0 negatives. That copy is gitignored; delete it with the laptop copy after round 3 The local copy of `data/raw/` stays until round 3 is checked (deep phase 2 appends to `raw/deep/`), then it is deleted (it holds SteamIDs)
- [x] G0 + G2 (Mon 14 Dec, 20:33–20:58): `BigData` (owned by Matias's account, Carles and Oriol as editors, no link sharing) has a new salt; the official `02_clean` ran on Matias's own machine with it: **salt fingerprint `8577bf5b`**, 0 problems (manifests: 179 files, 0 problems), 24,931 game-days and 8,196,226 reviews in the daily series. Bronze (942 files) and silver (63 files) uploaded to `BigData/data/`, checksums match. Carles and Oriol: compare the fingerprint in Colab (`02_clean` cell "Salt") before using silver
- [x] Deep samples phase 2 and round 3 (Tue 15 Dec): the official `04_detector` gives the 215 episodes and 1,078 deep days of Carles's preview (0 missing, 0 extra), so `round3_raw.zip` was unpacked; `02_clean` again: 0 problems, 326,345 deep reviews in 31 games, `daily_series` unchanged. Raw, bronze and silver on Drive are the new ones (checked file by file) and the zip is deleted from Drive. The laptop copies of `data/raw/` and `data/upload/` were deleted on Tue 15 Dec (only the three manifests are kept, in `data/work/manifests/`, without SteamIDs)

**Human work**
- [x] Incident list frozen (Mon 14 Dec, evening): 59 rows (19 news, 35 Valve, 5 both; 45 off-topic, 14 on-topic), `INCIDENTS_FROZEN = True`. HD2 anti-cheat stays `on_topic`, OW2 launch is `off_topic`, `hd2_roadmap_2026` checked (issues log, 14 Dec)
- [x] Deep crawl of 2025-05-27 (HD2): fetched with phase 2 (15 Dec)
- [~] Hand labels: the 300 negatives and the 30 dev reviews are labelled (Matias, 14 Dec) and `labels/topics_hand.csv` is committed. The 50 second labels (`data/labels_work/sheet_oriol.csv` on Drive) are not done and the text says so; if they arrive, run the agreement cell of `05_labels` and update 8.1.6 and 8.2.3
- [x] RAG test set in `labels/rag_questions.csv`: 10 unanswerable (`u01`–`u10`) and 30 answerable questions (each with its source review), committed before the index was queried (14 Dec)
- [ ] Precision check by hand of the detector episodes (verdict, cause, on/off-topic for episodes outside incidents); commit `labels/precision_check.csv`. **The sheet is ready on Drive** (`data/labels/precision_check.csv`, 130 of the 215 episodes to check: fill `verdict`, `cause`, `topic_type`; do not look at `results/onoff_bursts*.csv` before, it holds the models' answers)

**Runs on the real data (Colab, in the README order)**
- [x] `03_explore` (15 Dec, on the official silver, outside Colab)
- [~] `04_detector`: official run done (Tue 15 Dec, on Matias's own machine, before `02_clean` for round 3): 215 episodes, causal recall 35 of 52 (67 %, target 80 %: not met), mean over games 82 %, sensitivity table saved. The text of 8.2.1 is written (15 Dec), except its precision line. Missing: the hand check of `labels/precision_check.csv`, then the precision cell, then that line
- [~] `05_labels`: decision model on the 300, topic F1 vs keywords and thresholds done (14 Dec). On/off-topic of the bursts done for the incidents and Valve's days (15 Dec). Run again with round 3 (15 Dec): all bursts are labelled, the alert episodes included. Missing: the hand check in `labels/precision_check.csv`, then run the burst cells again (the labels are saved, so it is quick) and update 8.2.2; and κ between labelers
- [x] `06_rag`: index, hit@5 for dense / BM25 / hybrid, refusals (14 Dec; target not met, hybrid hit@5 0.23)
- [x] `07_vote`: AUC legal vs leaky on the time split (15 Dec: 0.80 and 0.92)
- [~] `08_privacy`: DP counts, information loss and k-anonymous table done (15 Dec; the DP daily counts are in `release/`, do not draw them again). Missing: the topic counts with ε = 0.2, which need `labels_work/pred_bursts.parquet` from the GPU machine

**Deliverable and talk**
- [~] `deliverable2.ipynb` section 8 drafted (14 Dec): 8.1 written from the code; 8.2 has one cell per saved result (it prints "not run yet" until the run), the text of 8.2.1 (except precision), 8.2.2, 8.2.3 and 8.2.4 is written (15 Dec), 8.2.5, 8.2.6 and 8.4 are drafted (the topic counts and the precision are missing); the title and the sections table now say deliverable 2 (15 Dec); 8.3 summarises `docs/issues.md` up to 15 Dec (add later issues); 8.4 after the results
- [~] "Use of generative AI" note, of `deliverable2.ipynb` updated (15 Dec); the three of us have to confirm the note
- [ ] After the runs: `python -m radar.publish`, then commit `results/`, `release/` and `labels/` (README §6)
- [ ] Every number in the text and the slides checked against a saved output
- [ ] Slides and a 10–15 min talk; rehearsal
- [ ] Delivery on Thu 17 Dec

## 4. Open points to keep in mind

- Baldur's Gate 3 is not a clean control: a documented off-topic wave on 13 Dec 2024 (issues log).
- The daily samples are the last 100 reviews of each day: exact shares only from the daily series (issues log).
- The vote is the current vote; about a quarter of HD2's sample reviews were edited (issues log).
- If a goal is not met, it is reported as it is in 8.2 and explained in 8.3; targets are never changed after seeing results.
