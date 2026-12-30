# Implementation plan · deliverable 2

Approved on Sat 12 Dec 2026. The open questions were decided the same day (section 2). **If you disagree with a decision, say so in the group before the day it is used** (column "used from"); otherwise it stands. Anything that changes later goes to `docs/issues.md` with the date and the reason.

Read this after the README. The proposal (sections 1–7 of `docs/proposal.ipynb`) is still what we promised: nothing here changes a goal or a target, only how we reach them.

## 1. What changed after checking the API (12 Dec)

`IUserReviewsService/GetAppReviews/v1` has date filters, documented on the Steamworks page of the method: `date_range_start` and `date_range_end` (Unix seconds, on the **creation** time of the review, both needed, both ends inclusive), plus `date_range_exclude`, `playtime_min_hours` and `playtime_max_hours`. The page does not say whether they work with the cursor, so we tested it (probe of 12 Dec; the numbers below are not yet from a saved notebook output and must be reproduced in `01_ingest` before they are quoted anywhere):

- With `filter=1` (recent), a date window and the cursor, every page stays inside the window, sorted, without overlaps. Plain query parameters and `input_json` give the same result.
- `query_summary` returns `total_reviews`, `total_positive` and `total_negative` **for the window**. Helldivers 2 on 4 May 2024: 88,584 reviews, 38,174 negative; on 20 Apr 2024: 1,927 and 326. **One call gives one exact day of the series.**
- `num_per_page=0` returns the default 20 reviews, so count-only calls use `num_per_page=1`.
- Valve's filter: Cities: Skylines II 97,412 → 95,789 and Cyberpunk 2077 1,027,149 → 1,019,486 with the filter on; Helldivers 2, 3–6 May 2024, gives 347,209 with and without it: Valve did not flag the PSN bomb.
- `playtime_max_hours=1`: 609 Helldivers 2 reviews on 4 May 2024 were written with ≤ 1 h played.
- Surprise: the Helldivers 2 reviews of 4 May 2024 are 57 % positive **today**. The API returns the current vote, so votes changed after Sony's reversal can hide part of the bomb. To measure with `timestamp_updated` (issue logged).

## 2. Decisions

| # | Decision | Why | Used from |
|---|---|---|---|
| D1 | **Ingestion = daily series + samples** instead of the full history: one call per game and UTC day with `num_per_page=100` (exact daily totals and negatives + up to 100 reviews of the day), plus deep samples of negatives on incident and flagged days (section 3) | ≈ 11,600 calls (one night) instead of ≈ 40,600 (11+ h); the series is exact, which is what the detector needs | 12 Dec |
| D2 | **Valve's filter compared over the full history**, by weeks, then day by day where a week differs | Cheap with counts; gives the exact days Valve removed (weak ground truth for on/off-topic). The proposal only promised "around incidents": this is more, not less | 12 Dec |
| D3 | **Up to 5 extra games**, crawled only in a window around a documented post-launch bomb: Borderlands 2, Firewatch, Total War: Rome II, GTA V, Metro 2033 Redux (candidates; one enters the incident list only if track B finds a source) | The six games have few post-launch incidents; the detection goal needs ≥ 10 | 12 Dec |
| D4 | **Launch incidents are evaluated separately** (Overwatch 2 Aug 2023, Cities: Skylines II Oct 2023, Cyberpunk 2077 Dec 2020, No Man's Sky Aug 2016) with a cold-start rule, and are not counted in the causal recall | A causal detector has no 28 past days at launch; mixing them would hide what the detector can do. They are still reported | 14 Dec |
| D5 | **Detector constants fixed now** (section 4), not tuned on the incidents; other thresholds and rules are reported as a sensitivity analysis | "Incident list fixed before tuning": with no tuning, the evaluation is honest | 14 Dec |
| D6 | **Evaluation definitions fixed now** (section 4): detected, delay, recall per incident, precision by hand with a sampling rule if there are more than 150 alert episodes | The proposal promises hand-checked precision on every flagged day; over 11,600 game-days that may be impossible, so the fallback is decided before seeing results | 14 Dec |
| D7 | **Topic labels:** `about_game` (yes/no) + one topic out of 8 (section 5); the 300 hand labels are frozen before the LLM is evaluated | One scheme for hand labels, LLM and keywords | 13 Dec |
| D8 | **Vote model:** `num_reviews`, `votes_up`, `votes_funny`, `weighted_vote_score`, `comment_count`, `refunded` and edits go to the **leaky** set, next to `playtime_forever`, `playtime_last_two_weeks` and `last_played` | All are measured at crawl time, after the review. The proposal named "number of games reviewed" as a feature: we report it in both sets and explain the change in 8.3 | 13 Dec |
| D9 | **RAG:** multilingual embeddings (`paraphrase-multilingual-MiniLM-L12-v2`), hybrid BM25 + dense with RRF as the primary method, 30 answerable + 10 unanswerable questions | Class used an English-only model; 26–29 languages per game | 15 Dec |
| D10 | **Privacy release has no review text, no `review_id`, no exact time and no author hash** | Any of them links back to the public review and its author | 15 Dec |
| D11 | **Cut:** the players-online collector (5 days of data cannot answer research question 4; explained in 8.3) and the dashboard beyond notebook figures | Time | 12 Dec |
| D12 | **Logistics:** tonight's crawl runs on Carles's laptop into `data/raw/` (gitignored), is uploaded to `MyDrive/BigData/data/raw/` on Sunday and then deleted locally; push to `origin/main` after each step; repo docs in English; **incident list frozen on Sun 13 Dec 20:00** (its git commit is the proof; moved on 13 Dec to the end of the Valve screen, Sun night or Mon 14 morning, see `docs/issues.md`) | Raw pages hold SteamIDs: only our private Drive keeps them | 12 Dec |
| D13 | **More incidents and controls** (decided 12 Dec, night, before any evaluation): (a) **Valve-flagged periods**: screen the games of SteamSpy's public top-100 lists (forever, owned, last two weeks) plus ours; windows of the whole history are halved down to ≤ 7 days (a window longer than 7 days is only split if it holds ≥ 50 removed reviews), a ≤ 7-day window with ≥ 10 reviews removed by Valve's filter is flagged and extended to its neighbouring 7-day windows while they are flagged, flagged windows less than a week apart form a period, a period with ≥ 100 removed reviews is an incident (`off_topic`, `source_type = valve`), its start (end) is the first (last) day with ≥ 10 removed in its first (last) window, scanned day by day; daily series from 60 days before to 14 days after (rule revised on 12 Dec before the screen ran, see issues); (b) **two store-wide controls**, Terraria and Stardew Valley, daily series Jul 2016 – Dec 2026; (c) **six on-topic collapses** of other games with sourced start days (`labels/incident_candidates.md`). The detector's baseline is the 28 *calendar* days before t (games crawled in windows have gaps). Recall is reported overall and by source (news / Valve) and topic type | With ~15 news incidents, mostly Helldivers 2, the recall interval is ~38 points wide; Valve's periods are ground truth we did not choose; the controls make the store-wide discount work every day (before 2020 only No Man's Sky had data); on-topic cases balance the on/off-topic evaluation. Probe of 12 Dec: 5 of 20 popular games have Valve-flagged periods | 13 Dec |
| D14 | **Recall also per game** (decided 13 Dec, before the incident freeze and before any detector run on the real data): next to the pre-registered recall over all causal incidents (the target, ≥ 80 %, unchanged) and the per-incident table, report the recall of each game and its **mean over games** (each game weighs the same), with a 95 % interval from a bootstrap that resamples games (2,000 draws, seed 42), and the largest game's share of the causal incidents | The Valve screen finds many separate periods in a few games (PUBG alone needed over 1,000 calls), so the overall recall could mostly measure one game; the mean over games shows whether the detector works across games. Deciding it now, before any result, keeps it from being a choice made to look better | 14 Dec |
| D15 | **Valve periods that are not incidents** (decided 13 Dec with 39 of the screen's 49 periods seen, before the incident freeze and before any detector run on the real data): (a) a Valve period whose start is within ±3 days of the starts of periods of at least 2 other games (3 games in all) **and** falls inside a Steam store-wide event (a seasonal sale or the Steam Awards nominations, `labels/steam_events.csv`, one source per row, ±1 day for time zones) is **store-wide**: it is left out of `incidents.csv` and reported apart (`detect.valve_marked`); (b) a period longer than 30 days counts by its start: the incident is its first 30 days, and its daily series runs from 60 days before to 14 days after them (`radar.valve`) | Several periods start on the same days in several games at Steam sales, and nine last more than a month (up to 1,465 days: Valve kept filtering, there is no single wave). A store-wide period is not an incident of one game, and the detector discounts store-wide days by design; a period of years has no wave to detect. (b) also cuts `valve-windows` from 7,967 to about 3,100 days. The rule uses Valve's data and a public calendar, never detector output | 13 Dec |

Tracks (proposed, swap if you prefer): **A Carles** (data and detector), **B Matias** (text and LLMs), **C Oriol** (models and privacy).

## 3. Ingestion

| Job | What | Calls (approx.) | Raw file |
|---|---|---|---|
| `daily` | Six core games, every UTC day from the first review to 11 Dec 2026, off-topic reviews **included**, `num_per_page=100` | 11,628 game-days | `raw/daily/<appid>.jsonl` |
| `daily` (extra) | Candidate games of D3, one window each | ≈ 1,400 | same |
| `weekly_valve` | Six core games, every week, filter off and on back to back, `num_per_page=1` | ≈ 3,300 | `raw/weekly_valve/<appid>.jsonl` |
| `valve-days` | Day by day, filter off and on, inside the weeks where Valve removed reviews | hundreds | `raw/daily_valve/<appid>.jsonl` |
| `valve-screen` (D13) | SteamSpy top-100 games: removed reviews over the whole history, windows halved down to ≤ 7 days, first and last window of each period scanned by day → `labels/valve_periods.csv` | ≈ 300 + about 100 per flagged game | `raw/valve_screen/` |
| `valve-windows` (D13, D15) | Daily series 60 days before to 14 after every Valve period (store-wide periods skipped, periods over 30 days cut to their first 30 days), and the list of period days for the deep samples | ≈ 75 + period length per period | `raw/daily/<appid>.jsonl` |
| `controls` (D13) | Terraria and Stardew Valley, every day Jul 2016 – Dec 2026 | ≈ 7,600 | `raw/daily/<appid>.jsonl` |
| `deep` | Up to 5 pages of negatives (`review_type=2`) from each of 4 six-hour windows. Phase 1 (night of 12–13 Dec): the dated incident candidates, `labels/deep_days_candidates.csv` (119 game-days, a superset of the list). Phase 2 (after the freeze and the first `04_detector` run): the first 7 days of every alert episode | ≤ 2,400 + phase 2 | `raw/deep/<appid>.jsonl` |

- Every line of a raw file is one API response **as received**, plus the request and the fetch time. Files are append-only and resumable: a window already in the file is skipped.
- First review day of each game: binary search on `total_matching` with date windows (no hard-coded release dates; Baldur's Gate 3 has early-access reviews from 2020).
- Polite: 1 s between calls, `allow_redirects=False`, any redirect is an error, 429 → wait 30 s × attempt.
- Bronze (`02_clean`, `radar/clean.py`): `day_counts.parquet` and `sample_reviews/` (Parquet by `appid` and month), `author_pid = sha256(f"{SALT}:{steamid}")[:16]` at ingestion, schema check; `hardware`, Steam Deck playtime and developer replies dropped. Silver: `daily_series.parquet` (game, day, n, positive, negative, share_neg, sample_n), `valve_weekly.parquet` (totals with the filter off and on, `removed`) and `reviews/` (deduplicated, cleaned text only, `edited`, `text_len`, `is_short`, `symbol_share`).
- **Limits we accept and declare:** the 100 reviews of a day are its **last** 100 (biased to the end of the UTC day on big days, the same procedure every day); every day gives at most 100 reviews, so **shares estimated from the sample must be weighted by `day_total / sample_n`**, and even then the end-of-day sample is not representative of the day (issue of 12 Dec): **exact shares come only from the daily series**, and the samples are used for comparisons made the same way every day; the vote is the vote **now** (about a quarter of the HD2 sample reviews were edited after writing, smoke test of 12 Dec).

## 4. Bomb detector (pre-registered)

**Series** per game and UTC day: `n_t`, `neg_t`, `share_t = neg_t / n_t`.

**Primary detector** (robust z, session 1):
1. Baseline = the 28 calendar days before `t` (needs ≥ 21 days with data; otherwise the day is "cold start"; D13).
2. `y = log1p(neg)`. Day-of-week term: `w_d` = median of `y` over the baseline days with the weekday of `t` minus the median over all 28 days; residuals `r = y − w_dow`.
3. `z_neg = 0.6745 · (r_t − median(r_base)) / max(MAD(r_base), 0.1)`.
4. Alert if `z_neg > 3.5` **and** `share_t > median(share_base)` (not a positive-volume burst) **and** `neg_t ≥ 20`.
5. **Store-wide discount:** `z_tot` is computed the same way on `log1p(n)` for every game. If at least half of the other games with data that day (minimum 2) have `z_tot > 3.5`, the alert is suppressed (sales, Steam Awards).
6. Consecutive alert days form one **episode**.

**Cold start** (launch incidents, D4): fewer than 21 baseline days → alert if `share_t ≥ 0.5` and `n_t ≥ 200`.

**Variants for the sensitivity table** (not used to choose the primary): thresholds 2.5 / 3 / 3.5 / 4 / 5; IQR rule (residual of `log1p(neg_t)` > Q3 + 1.5 · max(IQR, 0.2) of the weekday-adjusted baseline); share-only rule (robust z of the negative share, MAD floor 0.02, > 3.5); both variants keep the share, ≥ 20 negatives and store-wide conditions; without the weekday term; without the store-wide discount; Isolation Forest on daily reviewer features (share of the day sample with < 1 h at review, share in languages under 1 % of the sample of the previous 28 days, share of the day's negative reviews whose text — lowercase, spaces collapsed, ≥ 10 characters — appears at least twice among that day's negatives, `log1p` of the median `num_reviews`, `log1p(neg)`, `share`), `IsolationForest(n_estimators=200, contamination=0.02, random_state=42)` refitted every 7 days on the previous 90 days (at least 30 days with complete features), alert if `predict == -1` and `neg_t ≥ 20`.

**Evaluation:**
- Incident = game, start day `S`, end day `E` (default `S + 2`), on/off-topic, launch flag, source URL (`labels/incidents.csv`, frozen D12).
- **Detected** if an alert day falls in `[S − 1, S + 1]` (within 48 h; `S − 1` allows for news dated a day late). **Delay** = first alert day − `S`.
- **Recall** = detected / incidents, over non-launch incidents with ≥ 21 baseline days; per incident: detected, delay, peak `z_neg`, share of `[S, E]` flagged. Target ≥ 80 % (unchanged). Also per game and as the mean over games, with a bootstrap interval over games, and the largest game's share of incidents (D14); overall recall stays the headline figure.
- **Precision** per episode and per day: "incident" if it overlaps `[S − 1, E + 1]`; otherwise checked by hand (daily plot, 20 negative reviews of the day, the game's Steam news) as "explained" (launch, update, DLC, sale, free weekend, store event, controversy not in the list) or "unexplained". Report `precision_bomb = incident / all` and `precision_event = (incident + explained) / all`.
- If there are more than 150 episodes: all episodes within ±30 days of an incident + 100 random others (seed 42), with a 95 % Wilson interval.
- The detector is run on the full series **only after** the incident list is frozen. A change after the first run is logged in `issues.md`, and both results are reported.

**Any abnormal surge, and what it is** (15 Dec, **after** the official results and after a trial count of step 1 that found 51 of the 52 causal incidents; exploratory, the official detector and its recall do not change). Two steps:
1. *Surge:* a day with `z_tot > 3.5` (the statistic already computed on `log1p(n)`, same threshold as the primary) and `n_t ≥ 20`, or a day with an official alert. No store-wide discount here: step 2 names those days. It is evaluated like the primary, next to the incidents that alerts placed at random would find (for each incident, the share of 3-day windows of that game with an alert).
2. *Kind of each episode*, first rule that fits: (a) it has an official alert, so it is a **negative wave**, and the burst reading that overlaps it (primary model, corrected share with its 95 % interval, section 5) says **review bomb** if the interval is above 50 %, **about the game** if it is below, **undecided** otherwise or without a reading; (b) it touches a window of `labels/steam_events.csv`, ±1 day: **Steam event**; (c) the rest: **unconfirmed surge** (an update, a launch, a positive campaign: we cannot tell). Only (a) with the interval above 50 % is called a review bomb.
The kinds are compared with the type of the incidents known from the news; the Valve-only ones are shown apart. Positive bombs cannot be confirmed: the deep samples hold only negative reviews.

**The Isolation Forest without the feature measured at crawl time** (15 Dec, night; written and committed **before** running it, but after knowing that the Forest of the sensitivity table finds 42 of the 52 causal incidents; exploratory, the official detector does not change). One of its six features, the authors' median `num_reviews`, is measured when we crawled and not on the day (D8), so the 42 may lean on the future. The same Forest is run with the other five features (`log1p(neg)`, share of negatives, share under 1 h, share in new languages, share of duplicate negatives). Trees, contamination, 90-day history, weekly refit, 20 negatives and seed 42 stay as they are; nothing is searched. Reported for both Forests: recall, recall by source, alert days, episodes, the incidents that alerts placed at random would find (`detect.chance_hits`), and the lowest and highest recall over seeds 0 to 9, because a Forest is random. Whatever it gives is reported. Result: `results/detection_iforest_causal.csv`.

**Who writes the negatives of an incident: research questions 1 to 3 of the proposal** (15 Dec, night; written and committed **before** running it, but after all the official results; descriptive, no target depends on it). `03_explore` showed this per game, and the proposal asks it per incident. For every incident, the negative reviews of the daily samples on its first seven days `[S, min(E, S + 6)]` are compared with those of the same game on the 28 days before `S`, leaving out days of other incidents. Each review weighs `day_total / sample_n`. An incident counts if both sides have at least 30 sampled negatives.
- *Shape (question 1):* days from `S` to the day with most negatives in the window, those negatives over the median of the 28 days before, and the language shift (half the sum of the absolute differences between the two language mixes).
- *Playtime (question 2):* weighted median hours at review, before and during, and the share under 1 hour.
- *Drive-by accounts and audience (question 3):* share of authors with more than 50 reviews; and, over the authors with a sampled negative in an off-topic incident, how many have one in off-topic incidents of two or more games. The samples hold at most 100 reviews per day, so that overlap is a lower bound.
Off-topic and on-topic incidents that the news document are compared by medians over incidents and a two-sided Mann-Whitney test per measure, without correcting for the number of tests (p values are descriptive). Valve-only periods are shown apart. Account age is not in the API, so that part of question 1 cannot be answered. Results: `results/incident_profiles.csv`, `incident_profiles_by_type.csv`, `incident_audience.json`.

## 5. Topic labels and on/off-topic

**Scheme** (`docs/plan.md` is the labelling guide):
- `about_game`: **yes** if the complaint is about playing the game (gameplay, performance, bugs, servers, content, price or monetisation of the game itself); **no** if it is about something outside it (publisher or company decisions, account requirements of another platform, exclusivity of another game, politics, DMCA, protests).
- `topic` (one): `performance` (fps, stutter, crashes, optimisation) · `bugs` (glitches, broken features, save loss) · `servers` (connection, matchmaking, queues) · `price_monetisation` (price, microtransactions, battle pass, pay to win, DLC) · `account_drm` (login, launcher, PSN/Battle.net, anti-cheat, DRM) · `publisher_external` (company decisions, politics, exclusivity, region locks) · `content_design` (gameplay, balance, story, missing content) · `other` (jokes, memes, empty, unclear).
- A review can be `account_drm` with `about_game = no` (the PSN case): the two questions are separate.

**Hand labels:** 300 negative reviews, seed 42: 150 from incident windows and 150 at random from the daily samples, natural language mix. Languages we cannot read are translated by the local chat model for reading only; the label is ours and `translated = true` is recorded. 50 of the 300 were planned to be labelled independently by two people → Cohen's κ for both questions (outcome, 15 Dec: there is a second set, but we could not verify that it was made independently; #39). File `labels/topics_hand.csv`: `review_id, appid, labeler, about_game, topic, translated` (no text, no author fields).

**Models:** decision model `tev1:4b-q8_0` (until 14 Dec: `tev1:0.8b`, see below) (Ollama `/v1/systemone`, session 2 Part 5) with one `noul` and one `choice` question whose option descriptions are the definitions above. The option wording is frozen before the 300 labels are compared; it may only be iterated on a separate dev set of 30 reviews. Keyword baseline of §5.2.13 (first matching topic in its order, else `other`). Optional comparison: `granite4:3b` with `chat_json`, temperature 0. Model versions are recorded with `ollama show`.

**Secondary decision models** (added 14 Dec, before any hand label or official silver existed; only timings on throwaway data had been seen): `tev1:4b-q8_0` and `nimble:9b-q4_K_M`, the two local decision models on Ollama that fit a 10 GB GPU and publish accuracy (jev, pplx-decider-flash and strands-decider ship only MLX builds; laya is English-only; clef is cloud-only and the models never send review text to a cloud service). Same `/v1/systemone` questions and the same frozen option wording, which is iterated on the dev set against `tev1:0.8b` only. They are comparison rows, never used to vote: every target (macro-F1 vs keywords, the ≥ 90 % operating threshold, ≥ 80 % burst agreement) is reported for the primary. For each secondary we report the same metrics on the 300. If time is short they are dropped, nimble first.

**Primary changed on the dev set** (14 Dec, after the 30 dev labels, before any of the 300 was compared with a model): on the dev 30, `tev1:0.8b` reached topic macro-F1 0.18 (it answered only performance or content/design) and κ 0 for `about_game` (it said yes to all 30); three rewordings of the options moved F1 to at most 0.20, so the wording stays as it was. `tev1:4b-q8_0` reached 0.58 (κ 0.20) and `nimble:9b-q4_K_M` 0.55 (κ 0.20); the chat model 0.41. The dev set exists to tune the method, so the primary is now `tev1:4b-q8_0`, chosen there; `tev1:0.8b` and `nimble:9b-q4_K_M` are the comparison rows. This replaces the rule above that secondaries never choose the primary. Every target is reported for `tev1:4b-q8_0` on the 300, which no model has been compared with. Thirty reviews is a small dev set: the 4b vs nimble gap there is noise.

**Second pass on the hand labels** (14 Dec, before any of the 300 was compared with a model): a second review pass with an AI assistant changed 10 of the 30 dev labels and 60 of the 300. The corrected labels are the gold labels and carry the targets; the first pass (`*.orig.csv` on Drive) is reported as a sensitivity row, and labeler agreement is computed on it (`labels.hand_labels`).

**Metrics:** macro-F1 over the 8 topics (argmax, no threshold) for decision model vs keywords, overall and split into English/Spanish vs other languages; accuracy and κ for `about_game`. The auto-accept threshold is a policy: coverage/accuracy curve as in session 2 Exercise 6, operating point at ≥ 90 % accuracy on the automated reviews.

**On/off-topic of a burst:** negatives of the burst's days (deep sample, ≤ 500); off-topic if ≥ 50 % have `about_game = no`. Ground truth: the incident list (from sources), Valve's removed days (D2; days with ≥ 10 removed reviews as in D13, days less than a week apart as one burst, runs already in the incident list not counted twice; clarified 13 Dec, issues log) and a hand label for alert episodes outside incidents (set during the precision check). Agreement and Cohen's κ; target ≥ 80 % agreement (unchanged).

**Second reading of the bursts, and bursts without the detector** (15 Dec, after the 300 were compared and before any burst agreement was computed; the primary's labels of 26,152 burst reviews were already saved, but not read against the truth). On the 300 the primary finds only 25 of the 89 reviews that are not about the game and wrongly flags 12 of the other 211. If that holds in the bursts, even a fully off-topic burst gets a share of about 28 %, under the 50 % of the rule, so we expect the primary to read almost every burst as on-topic. We therefore report a second row on the same bursts and reviews, with the same rule: the `about_game` answers of the chat model `granite4:3b` (64 of 89 found, 56 of 211 wrongly flagged on the 300; on the dev 30 its κ was already higher than the primary's, 0.45 against 0.29). It is chosen after seeing the 300, so **the goal is judged on the primary** and the second row is exploratory. Both rows also give the agreement of always answering the commonest type, because most known bursts are off-topic. Until `04_detector` delivers the alert episodes, the bursts are the incident list and Valve's removed days; the episodes outside incidents are added when their hand check exists.

**The 50 % rule corrected for the model's errors** (15 Dec, **after** the burst agreement was known and after a first calculation of this correction on the committed tables; exploratory, not pre-registered). The rule compares the share of "no" answers with 50 %, but the primary marks only 28 % of the off-topic reviews and 6 % of the others (the 300), so a burst that is half off-topic gets about 17 %. The corrected cut is (tpr + fpr) / 2 with the rates of `labels_about_game_confusion` (adjusted classify and count): no burst is used to set it, and there is nothing else to choose. It is reported for both models with the range that the uncertainty of the rates gives. The goal is still judged on the primary with the 50 % rule. Added the same day, also after seeing the bursts: a 95 % interval of the corrected share for each burst (Rogan-Gladen estimate, Lang-Reiczigel interval, equations 8-12 of Lee et al. 2026, arXiv:2511.21140); a burst whose interval contains 50 % is "undecided", and the undecided ones are always counted next to the right ones.

## 6. Review Q&A (RAG)

- Corpus: deep samples + 50,000 random reviews from the daily samples, six core games, ≥ 20 characters, cleaned of URLs, @mentions, e-mails and profile links. One review = one chunk; reviews over 1,000 characters split with the recursive chunker of session 2.
- Embeddings `paraphrase-multilingual-MiniLM-L12-v2`, computed once and stored; ChromaDB persistent in Drive; BM25 (`rank_bm25`) and RRF as in session 2.
- Answers: `granite4:3b`, temperature 0, answer only from the retrieved reviews, cite `[review_id]`, "I don't know" otherwise.
- Test set, written by B **before** the index is queried: 30 questions, each from one review (source `review_id` recorded) + 10 questions the corpus cannot answer. Primary metric: hit@5 of the hybrid method on the source review (target ≥ 0.8); also dense and BM25 alone, and the refusal rate on the 10.

**Exploratory retrieval** (15 Dec, after the pre-registered result was known: hit@5 0.23; written before any of it was run). The pre-registered hybrid stays the result of the goal. This asks how much better the same task can be done:
- Changes: search only the game the question names (fixed aliases, read from the question, never from the source review; no game or two games: search all); embeddings `BAAI/bge-m3`, which read whole chunks; the reranker `BAAI/bge-reranker-v2-m3` over the top 100 of each search. Corpus, chunks and BM25 stay the same.
- Method choice: 200 new questions drafted by `granite4:3b` from other reviews (seed 7, never the 60 candidate reviews, nobody reads or edits them, the drafter is told the game's name), half dev and half holdout. Among five variants (notebook 06), the best hit@5 on dev wins, a tie goes to the simpler. The chosen one runs once on the holdout and once on the 30 + 10 test questions, next to the pre-registered hybrid.
- Limits: we had read the 30 test questions and their ranks when we chose the changes, so the holdout is the cleaner check; its questions are raw drafts, so its level is not comparable with the 30.
- Second metric, indicative: the share of the 30 with at least one of the five reviews judged to answer the question, by the local `nimble:9b-q4_K_M`, with its yes-rate on the source review, on a random review of the same game and on the other reviews of the top five (dev) as a check of the judge. One wrong yes in five is enough to count, so the figure is an upper bound. It does not replace hit@5.

## 7. Vote model

- Data: daily samples of the six core games. Target `voted_up`.
- Time-based split: train = created before 1 Dec 2025, test = from 1 Dec 2025. Model choice with `TimeSeriesSplit(5)` on train; the official comparison uses the test set once (the exploratory check of edited reviews below uses it again).
- **Legal features** (known when the review is written): `log1p(playtime_at_review)`, `steam_purchase`, `received_for_free`, `written_during_early_access`, language (top 15 + other), game, `log1p(review length)`, weekday, days since the game's first review.
- **Leaky features** (D8): `playtime_forever`, `playtime_last_two_weeks`, days from review to `last_played`, `num_reviews`, `votes_up`, `votes_funny`, `weighted_vote_score`, `comment_count`, edited (`timestamp_updated > timestamp_created`), `refunded`.
- Models: majority baseline (`DummyClassifier`), logistic regression in a `Pipeline`, `HistGradientBoostingClassifier`. Metric: ROC-AUC on the test set, legal vs legal + leaky.

**Does the length of edited reviews leak?** (15 Dec, night, after the official result and before running this; exploratory.) The text we have is the current one, so for an edited review its length, its language and its vote may not be those of the first version. The official AUC does not change. The same gradient boosting is fitted again twice with the legal features: without the text length, and with the length but training and testing only on reviews never edited. Both test AUCs are reported: `results/vote_edit_check.csv`.

## 8. Privacy release

- **DP daily counts** per game and day: total (ε = 0.5) and negatives (ε = 0.3), Laplace with scale 1/ε, rounded and clipped at 0 (post-processing); topic counts of flagged days with ε = 0.2. Sensitivity 1: one review per account and game, each review in one day (parallel composition across days, sequential across the two daily counts).
- **Stated honestly:** the guarantee is ε = 0.8 per account and game, for the daily counts on a fixed list of games and days; an account that reviewed k of our games has 0.8k in total. *Corrected on 15 Dec, night, after a review (it said ε = 1 for the three products):* the topic counts spend ε = 0.2 on a fixed sample of fixed days, but the days are the alert days of the exact data and the sample has a random cap of 500 per burst, so their sensitivity to one review is not 1 end to end. The noise and the files do not change.
- **Review-level table (k-anonymous):** game, month, language (rare languages → `other`), `voted_up`, playtime-at-review band, `num_reviews` band, purchase flags. k ≥ 5 on (game, month, language, both bands); classes below 5 are suppressed and the suppression rate is reported. No text, `review_id`, exact time or author hash (D10).
- **Information loss:** relative error by day size (target < 10 % on days with > 100 reviews), uniqueness before/after as in §5.2.14, and recall of the detector on DP counts vs exact counts.
- The noise is drawn once, without a fixed seed (a seed in a public repo would let anyone remove it); the saved release file is the reproducible record and later runs read it back (13 Dec, issues log).
- Laplace is implemented with numpy for teaching; production would use OpenDP (session 0, 7.4).

## 9. Schedule

| Day | A · data and detector (Carles) | B · text and LLMs (Matias) | C · models and privacy (Oriol) |
|---|---|---|---|
| **Sat 12** | Repo skeleton, crawler, live test, crawl runs overnight | — | — |
| **Sun 13** | Upload raw to Drive; `02_clean`: bronze (hash) and silver; Valve weekly → daily diff | `labels/incidents.csv` with sources, **frozen when the Valve screen ends** (planned 20:00); sample of the 300 | `07_vote` on the proposal sample (30k) while the crawl runs |
| **Mon 14** | `04_detector`: primary + replay + evaluation; `deep` crawl of incident and alert days | 300 hand labels (50 double with C); `05_labels` on Colab T4 | `07_vote` on silver + leakage experiment; `08_privacy` k-anonymous table |
| **Tue 15** | Variants, Isolation Forest, store-wide discount; hand precision check (with C) | Topic F1; on/off-topic; `06_rag` | DP counts, information loss, detector on DP counts |
| **Wed 16** | All: section 8 of `deliverable2.ipynb`, 8.3 from `issues.md`, "Use of generative AI" note, slides, rehearsal | | |
| **Thu 17** | Delivery and talk | | |

## 10. Risks and what we cut first

| Risk | What we do |
|---|---|
| Fewer than 10 usable incidents | Extra games (D3); launch incidents reported apart (D4) |
| Rate limit or API change during the crawl | Resumable crawl started on day 0; the daily series alone already saves the detector |
| Too many flagged days to check by hand | Sampling rule fixed in advance (D6) |
| Current votes and end-of-day samples | Declared as limitations; edits measured with `timestamp_updated` |
| Colab GPU quota | Small decision model; labels computed once and saved to Drive |
| Notebook conflicts | One owner per stage notebook; `deliverable2.ipynb` assembled on Wed |

Cut order if late: (1) players collector (already cut), (2) dashboard polish, (3) hybrid/rerank in RAG → dense only, (4) RAG entirely, reported as not done, (5) Isolation Forest → robust z and IQR only, (6) fewer reviews for the LLM. **Never cut:** incident list + causal detector evaluated on it, vote model with the leakage experiment, privacy release.

## 11. Rules for everyone

- Same salt for the three of us (Colab secret `STEAM_SALT` or `MyDrive/BigData/salt.txt`); never in code, notebooks or the repo.
- Raw pages only in the private Drive folder; never in git, never in a shared link.
- Hand-label files: `review_id` + labels only.
- Every number in the notebook, slides or talk comes from a saved notebook output.
- Every problem goes to `docs/issues.md` the day it happens (date, what happened, what we changed).
- One owner per stage notebook; code in `src/radar/`; commit messages in English, short and imperative.

---

## After the delivery: a note for Valve (written 30 Dec 2026, before running either test)

The delivered notebook, results and slides stay as they were. This section is exploratory and nobody labels anything by hand: the 130 checked episodes are not used, because their draft came from an AI assistant reading public news.

**What we already knew.** 12 of the 17 missed incidents start in a sale or award window, and 11 of the 37 Valve-only bursts start between 21 and 27 November. Test A is therefore not blind: it asks whether chance explains what we saw.

**Test A. Do Valve's off-topic periods start during Steam sales and awards more often than chance?**
- Data: `labels/valve_periods.csv` (all the periods of the screen, the store-wide ones included; the screen halves the whole history, so it does not look at the calendar) and `labels/steam_events.csv`. Only periods that start between the first and the last day of the event list.
- A start is "in a window" if it falls in `[event start - 1, event end + 1]`.
- Chance: each start could have been any day of its calendar year (within the event list), so its probability is the share of days of that year in a window. The p-value is the exact upper tail of the sum (Poisson-binomial).
- **Primary:** one unit per cluster of starts (all games together; a start within 3 days of the previous one joins its cluster, dated by its first start), because one sale can move several games. Also: every period as a unit, and leaving out each game in turn.
- Decision: the note makes the claim only if the primary p < 0.05 and it stays below 0.05 without any single game. Otherwise the note does not make it.

**Test B. Does "this alert has a known cause" mean anything?**
- Rule, by code: an episode is explained if its first day is in a window (as in A), or the developer published a Steam announcement in the two days before or on that day (public news API, developer feed only).
- Units: the 174 alert episodes outside incidents. Comparison: the same rule on up to 200 random days of the same game, within 180 days of the episode, at least 14 days from every alert episode and every listed incident of that game (seed 42). Clarified before running: no random day is earlier than the game's first announcement (before its release nothing could explain a day), and an episode needs at least 20 random days to count.
- Report: explained share of the episodes, expected share from the random days, the difference, and the exact upper tail with each episode's own expected probability.
- Decision: if the difference is not positive with p < 0.05, no "known cause" percentage goes in the note. If it is, the note gives both shares, never the first one alone.

**Seen after running A (descriptive, not planned).** The excess is in the autumn sale and awards windows (8 of 35 clusters, 1.1 expected); the other windows hold 5 against 4.1 expected (p = 0.40). The note may only speak of the autumn.

**Test C. What does the filter remove in those periods?** Written after A and before asking the API.
- For each period inside the event list, the review totals of its first 7 days (or of the whole period if shorter), with Valve's filter off and on. Only the totals are kept; the reviews in the answers are discarded unread.
- Measure: share of positive reviews among the removed ones. Groups: periods that start in an autumn sale or awards window, and periods that start in no window.
- Unit: the cluster of A (removed reviews of its periods added up). Two-sided Mann-Whitney test.
- Decision: the note says "in autumn the filter mostly removes positive reviews" only if the median of the autumn clusters is above 50 % and p < 0.05. Otherwise it gives the two medians without that sentence.

**Result of C, and what it changes (30 Dec, all of it seen after the data).** The sentence on positive reviews is not allowed (63 % against 48 %, p = 0.20). The totals show something more important: our "Valve periods" are two different things. In 18 of the 49 the filter removes at least 76 % of the reviews of the first days (all of them in 17): Valve marked the period. In the other 31 it removes at most 13 %, usually 1 or 2 %: some reviews of a busy day, which our screen (10 removed a day, 100 in all) also counted as a period. All 15 periods that start in autumn windows are of the second kind.

So the claim of test A is **withdrawn, although its test passed**: the excess in autumn is in the 31, where a sale brings enough reviews for a small removed share to reach 10 a day. None of the 17 whole-period marks inside the event list starts in an autumn window (the 18th is from September 2026, after the list ends). We do not know what removes the small share.

Test D (`radar.note.test_d`) reports the detector with both kinds apart. The cut at one half was chosen after seeing the shares, but nothing lies between 13 % and 76 %. It is a correction of our ground truth found after the results: the delivered recall (35 of 52) stays the official one, and the note says so when it gives the other.
