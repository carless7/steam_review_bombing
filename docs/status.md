# Status: what is done and what is left

Last update: Mon 14 Dec 2026, evening. Deadline: Thu 17 Dec. Decisions are in `docs/plan.md` (D1–D15), problems in `docs/issues.md`, the run order of the notebooks in the README. Tick a box and update the date when something changes. **Who does what until Thu, and the prompts for our agents: `docs/parallel.md`.**

Legend: [x] done · [~] in progress · [ ] to do. "Code" means written and tested offline (110 tests); "run" means executed on the real data with the team salt, with saved outputs.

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
- [ ] 05 and 06 not yet run on the data (Ollama and a T4 GPU in Colab). Their smoke-test cells pass on CPU (14 Dec): 06's embedding model; 05 on stock Ollama 0.40.22 with `/v1/systemone` (`tev1:0.8b` digest `abc31fdb0bf5…`, Q8_0; `granite4:3b` digest `89962fcc7523…`, Q4_K_M; 3 made-up reviews in 18 s, no errors). If Colab pulls other digests, `labels_model_versions` records them: note it in the issues log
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
- [x] Upload round 1: only `raw/weekly_valve/` was still needed (round 2 replaced `raw/daily/`). Uploaded on Mon 14 Dec as `weekly_valve.zip` (no manifest), checked on the homelab: 6 files, 3,330 lines that all parse (1,665 weeks, filter off and on), `radar.clean` 0 problems, 172 weeks with removed reviews (the 107 + 65 weeks of round 2's `daily_valve/`), `03_explore` runs end to end with the Valve section. Now in `BigData/data/raw/weekly_valve/` (md5 checked), zip deleted
- [x] Upload round 2: on Drive since Mon 14 Dec, extracted into `BigData/data/{raw,labels,work}`; all 180 files match the manifest-checked copy (md5). `data/upload/round2_raw.zip` on Carles's laptop was **ready and checked** (355 MB, 179 files: `raw/daily/` again (replace), `raw/daily_valve/`, `raw/deep/`, `raw/valve_screen/`, `raw/first_day.json`, `labels/valve_periods.csv`, `work/deep_days_valve.csv`; rounds 1 + 2 unzipped together, `radar.clean` with a dummy salt: 0 problems, 24,931 game-days in 31 games), steps in `docs/data_upload.md`; then `02_clean` again. A second copy was checked off Drive on Mon 14 Dec: all 179 sha256 match the manifest, `radar.clean` with a throwaway salt gave the same counts (24,931 game-days, 1,204 Valve days, 185,187 deep and 1,985,654 sampled reviews, 0 problems), and 03, 07 and 08 ran end to end on round 2 alone (03 skips the Valve weekly section without round 1's `raw/weekly_valve/`; 08 skips its detector cell). Deep days missing from that silver: HD2 2025-05-27 (crawl pending, below), four pre-launch S−1 days, and ROME II 2021-05-26, which had 0 negatives. That copy is gitignored; delete it with the laptop copy after round 3 The local copy of `data/raw/` stays until round 3 is checked (deep phase 2 appends to `raw/deep/`), then it is deleted (it holds SteamIDs)
- [ ] Run `02_clean` in Colab with the team salt; the three of us compare the salt fingerprint. Before it: `BigData` set to Restricted (three of us by email) and a new salt in `salt.txt`. Since 14 Dec `02_clean` deletes its own old outputs first (bronze reviews, silver reviews and Valve tables), so the old `bronze/` on Drive does not mix into the new one
- [ ] Deep samples phase 2 (alert days): after the incident freeze and the first `04_detector` run, the "deep samples" cells of `01_ingest`, then `02_clean` again

**Human work**
- [~] Draft of `labels/incidents.csv` complete (14 Dec): 24 news rows checked against sources, 35 Valve rows, 5 merged (`both`), 7 launch rows; `check_incidents` passes. Left before the freeze: the `topic_type` of HD2 anti-cheat and OW2 launch (`on_topic` in the draft; Valve did not flag either), a hand check of `hd2_roadmap_2026`, then the commit with `INCIDENTS_FROZEN = True`
- [ ] Deep crawl of 2025-05-27 (HD2, added to `deep_days_candidates.csv`): re-run the candidates' `deep` cell with phase 2
- [ ] Verify the candidates and fill `labels/incidents.csv` (draft the Valve rows with `detect.valve_incident_rows`, check with `detect.check_incidents`: the test suite fails on a malformed row) (one row per incident, source URL required); add every Valve period of `valve_periods.csv` that is not store-wide, cut to its first 30 days if longer (plan D15: `detect.valve_incident_rows` does both, `detect.valve_marked` lists the store-wide ones) (`source_type = valve`, merged with a news incident of the same game when they overlap); decide the `topic_type` of the ambiguous ones (Helldivers 2 anti-cheat, Rome II, Overwatch 2 launch); **freeze: when the Valve rows are in** (planned Sun 13 Dec 20:00, moved because the Valve screen is late: `docs/issues.md`, 13 Dec), committed with `INCIDENTS_FROZEN = True`
- [ ] Hand labels: 300 negatives with `05_labels`, 50 of them labelled twice; commit `labels/topics_hand.csv` (ids and labels only)
- [ ] RAG test set: 30 answerable questions (each with its source review) + 10 unanswerable, written **before** the index is queried, in `labels/rag_questions.csv`
- [ ] Precision check by hand of the detector episodes (verdict, cause, on/off-topic for episodes outside incidents); commit `labels/precision_check.csv`

**Runs on the real data (Colab, in the README order)**
- [ ] `03_explore`
- [ ] `04_detector`: evaluation on the frozen list (overall and by source: news / Valve), sensitivity table with the Isolation Forest
- [ ] `05_labels` (T4): decision model on the 300 and on the burst negatives; topic F1 vs keywords; on/off-topic agreement and κ
- [ ] `06_rag` (T4): index, hit@5 for dense / BM25 / hybrid, refusals
- [ ] `07_vote`: AUC legal vs leaky on the time split
- [ ] `08_privacy`: DP counts, information loss, k-anonymous table; topic counts with ε = 0.2 once `05_labels` has run

**Deliverable and talk**
- [~] `deliverable2.ipynb` section 8 drafted (14 Dec): 8.1 written from the code; 8.2 has one cell per saved result (it prints "not run yet" until the run), the text of each result is still to write; 8.3 summarises `docs/issues.md` up to 14 Dec (add later issues); 8.4 after the results
- [ ] Update the "Use of generative AI" note at the top of `deliverable2.ipynb`
- [ ] After the runs: `python -m radar.publish`, then commit `results/`, `release/` and `labels/` (README §6)
- [ ] Every number in the text and the slides checked against a saved output
- [ ] Slides and a 10–15 min talk; rehearsal
- [ ] Delivery on Thu 17 Dec

## 4. Open points to keep in mind

- Baldur's Gate 3 is not a clean control: a documented off-topic wave on 13 Dec 2024 (issues log).
- The daily samples are the last 100 reviews of each day: exact shares only from the daily series (issues log).
- The vote is the current vote; about a quarter of HD2's sample reviews were edited (issues log).
- If a goal is not met, it is reported as it is in 8.2 and explained in 8.3; targets are never changed after seeing results.
