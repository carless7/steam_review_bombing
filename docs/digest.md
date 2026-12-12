# Steam Review Radar · defence digest

Everything in the proposal on two pages, so you can defend any part of it. Numbers come from the saved notebook outputs. Reviews were crawled on 1 Dec 2026. § points to where to open the notebook. Likely questions and answers are in `script_matias.md`.

## 1. The project in 30 seconds

Steam shows a score label for every game, and that label drives sales. A **review bomb** is a coordinated wave of negative reviews about something *outside* the game: off-topic, coordinated, temporary. A **real collapse** is about the game itself: on-topic, sustained. Valve separates them by hand: manual, slow and opaque. Our radar collects reviews as a stream, **detects** abnormal days, **classifies** what the reviews are about (is it a bomb?), lets an analyst **ask the reviews** questions with RAG, and **publishes** the data with privacy guarantees. It is big data because there are millions of reviews, 25+ languages, arriving continuously.

**The key tension (§2):** studios want reviews to count *less*, players want them to count *more*. Our answer is transparency: the radar **changes no score**, it publishes the evidence, and the authors stay anonymous.

## 2. Goals and how each is judged (§1.3, §6.4)

| Goal | What it does | Ground truth / baseline | Metric |
|---|---|---|---|
| Bomb detection | Detect bomb days | Incident list (≥ 10 incidents) | Recall ≥ 80 %, alert within 48 h; precision checked by hand on every flagged day |
| On/off-topic | Is a burst on-topic or off-topic? | Valve's off-topic periods + our hand labels | Agreement ≥ 80 %, Cohen's κ |
| Complaint topics | Topic of each negative review | 300 hand-labelled reviews; keyword baseline (§5.2.13) | Macro-F1, clearly above keywords |
| Review Q&A | Q&A over reviews (RAG) | 30 questions with known source reviews | hit@5 ≥ 0.8; says "I don't know" when the answer is absent |
| Vote model | Predict the vote from behaviour | Majority baseline; same model with leaky features | ROC-AUC, time-based split, with and without leakage |
| Privacy release | Privacy-safe release | Non-private statistics | No record with k < 5; DP counts, relative error < 10 % on days with > 100 reviews |

**Research questions (§1.4):**
1. Do bombs have a recognisable shape (speed, language mix, playtime, account age)?
2. Do bombers play the game?
3. How many are drive-by accounts, and how much do the audiences of bombed games overlap?
4. Do players leave during a bomb?

**Out of scope (§1.5):** consoles and other stores; private profile data; judging individual players. The radar reports patterns, not people.

## 3. Stakeholders (§2), in one line each

- **Studios:** want early warning; tempted to call criticism a bomb; results can feed PR wars.
- **Valve:** owns the data. The API is undocumented and rate-limited, the terms limit commercial use, and off-topic periods aren't exposed per review.
- **Reviewers:** a public SteamID is personal data under GDPR. They didn't write for research (purpose limitation), and many write memes.
- **Buyers:** want one simple number and distrust "corrected" scores.
- **Journalists:** need fast, citable evidence, and may cherry-pick.
- **Bomb organisers:** adversarial. They will adapt if the detector is public, and could attack the project itself.

## 4. Obstacles (§3) → what we do

| Obstacle | Mitigation |
|---|---|
| Rate limits, undocumented API, cursor loops | Polite crawler, cache every raw page, resume, dedup by review ID, Kaggle backup |
| No ground truth for "bomb" | Own incident list, filter on/off comparison, hand labels |
| Messy text (25+ languages, memes, ASCII art, copy-paste) | Multilingual embeddings, decision models with probabilities, near-duplicate detection |
| Personal data | Salted hash at ingestion, quasi-identifier analysis, only aggregated or k-anonymous output |
| Leakage in the vote model | Only `playtime_at_review`, time-based split, with/without experiment |
| Selection bias (few players review) | Reported as a limitation; players online as a second view |
| Volume doesn't fit in RAM with embeddings | Parquet by game and month, DuckDB, embeddings computed once |
| LLMs on a laptop are slow | Small models with Ollama; classify negatives on flagged days + a random sample; batching |
| Players online has no public history | Our own collector every 15–30 min from day 1 |

## 5. Course methods (§4)

- **Session 0, privacy:** identifiers vs quasi-identifiers, uniqueness, k-anonymity, differential privacy with an ε budget → the privacy release.
- **Session 1, visualisation:** daily series, distributions, small multiples.
- **Session 1, outliers:** IQR, z-score/MAD, Isolation Forest. **This is the core of the detector:** a bomb is an outlier in the daily series.
- **Session 1, end-to-end ML:** data types and memory, Parquet, leakage, baselines first → the vote model.
- **Session 2, LLMs, embeddings, RAG, decision models:** on/off-topic, topics, Q&A.
- **Session 3, sketches:** not used. Exact counts fit in memory with six games; HyperLogLog and Count-Min are the next step at whole-store scale.

## 6. Data (§5.1)

| Source | Role |
|---|---|
| Reviews: `IUserReviewsService/GetAppReviews/v1`: text, language, vote, timestamps, author playtime. No key, 100/page. The old `/appreviews` was retired 22 Oct 2026 | Core table |
| Same endpoint, totals with `filter_offtopic_activity` 0/1 | Weak ground truth for detection and on/off-topic |
| Players online: `GetNumberOfCurrentPlayers`, one number per call | Players-online series |
| Store `appdetails` + SteamSpy | Context |
| Kaggle *Steam Reviews 2021*, ≈ 21 M reviews, ~8 GB CSV | Backup only |
| Incident list built by us, ~20–40 rows with a source URL | Labels for detection and on/off-topic |

**Six games, chosen for contrast:**
- Helldivers 2: off-topic bomb, PSN, May 2024. Paid, 39.99 €.
- Overwatch 2: bomb at its Steam release, Aug 2023. Free to play.
- Cities: Skylines II: on-topic collapse, performance.
- Cyberpunk 2077: bad launch, then recovery.
- No Man's Sky: the redemption arc.
- Baldur's Gate 3: positive control.

**Five Vs:**
- Volume: millions of reviews, plus 21 M in Kaggle.
- Variety: author data, text, player series, metadata.
- Velocity: a stream, and bombs play out in hours.
- Veracity: memes, bots, copy-paste, people who never played.
- Value: early warning, evidence, honest information for buyers.

## 7. Every number (§5.2)

**Crawl (§5.2.2–5.2.7)**
- 50 pages × 100 per game → **29,995 reviews**, 0 duplicates, **29,937 authors**.
- Memory 18.3 → 16.1 MB after typing; the text dominates.
- No missing values in the main columns.
- The window covered by 5,000 recent reviews: about **1 week** for BG3, CP77, HD2 and NMS (from 21–25 Nov), **4 weeks** for OW2 (from 3 Nov), almost **3 months** for CS2 (from 8 Sep). **No historical incident falls inside.**

**Valve's filter (§5.2.3), totals and % positive**

| Game | Total | Removed by filter | % positive all-time | Recent % positive (§5.2.7) |
|---|---|---|---|---|
| Baldur's Gate 3 | 875,827 | 0 | 96.8 | 98.6 |
| Cities: Skylines II | 97,015 | **1,627 (1.7 %)** | 55.8 | **54.2** ← only game worse now |
| Cyberpunk 2077 | 1,021,421 | **7,670 (0.8 %)** | 86.8 | 93.3 |
| Helldivers 2 | 1,197,159 | **0** | 73.2 | 75.2 |
| No Man's Sky | 431,869 | 0 | 85.6 | 99.4 |
| Overwatch 2 | 434,080 | **0** | **32.6** (Mostly Negative) | **64.4** |

Total ≈ 4.06 M reviews. HD2 shows +10 and BG3 +1 with the filter on: new reviews arrived between the two queries. That is noise, so the table shows "0 removed".

**Daily series and detector (§5.2.8, §5.2.9)**
- CS2: **529 negative on 24 Sep**; 65–90 a day on 13–16 Nov.
- Robust z = 0.6745·(x − median)/MAD > 3.5 → **9 days, all CS2** (23–27 Sep, peak z ≈ 87; 13–16 Nov).

**Steam Awards (§5.2.8b), Overwatch 2, nominations 23 Nov 18:00 → 30 Nov 18:00 UTC**

| | reviews/day | % positive | median h at review | % < 1 h | % Russian |
|---|---|---|---|---|---|
| before | 120.8 | 50.3 | 95.3 | 6.8 | 5.3 |
| nominations | **348.9 (×2.9)** | **79.3** | 206.4 | 3.7 | 13.2 |
| after | 107.1 | 48.5 | 117.1 | 6.8 | 4.9 |

CS2 the same week: 56 → 75 reviews a day, 71 → 89 % positive. **This is a store-wide event, not a bomb.**

**Reviewers and leakage (§5.2.10, §5.2.11)**
- **2.4 %** of reviews are written with < 1 h played. 0.06 % come from accounts with > 500 reviews.
- Median hours at review: 30 h (CS2) to 164 h (BG3).
- **58.1 %**: `playtime_forever` > `playtime_at_review`.
- Spearman with the vote: at review **0.096**, forever 0.098, last two weeks **0.170**.

**Text (§5.2.12, §5.2.13)**
- **Median 34 characters**. 38.1 % are under 20 characters, 0.9 % over 2,000, and 2.2 % are mostly symbols.
- **26–29 languages per game.**
- Top repeats: "good" 236, "." 234, "好玩" ("fun") 231. These are praise, not a bomb signal on their own.
- Keywords, top topic per game: CP77 bugs **17.1 %**, CS2 performance **15.8 %**, OW2 servers **9.7 %**, HD2 account/DRM 6.4 %.
- The topics add up to at most 31.5 % (CS2), so **at least 2/3 match no keyword**.

**Privacy (§5.2.14), unique authors out of 29,937**

| Fields | Unique authors |
|---|---|
| language | 0.0 % |
| + number of reviews | 1.5 % |
| + exact total playtime | **97.3 %** |
| language + bands of reviews and hours | **0.2 %** |

Column roles (§5.2.6): the SteamID is a direct identifier (hashed); language, num_reviews, playtime_forever, created and last_played are quasi-identifiers.

**Players and metadata (§5.2.15–16)**
- Players online on 3 Dec 13:17 UTC: CP77 65,767; OW2 35,757; BG3 30,461; HD2 22,378; CS2 9,232; NMS 6,435.

## 8. How we build it (§6)

**Architecture (§6.1)**

```
sources → raw (JSON as received) → bronze (Parquet by game and month, SteamID hashed, schema check)
             → silver (typed, dedup, daily series, topics, embeddings) → 3 products
```

The three products are the incident dashboard, review Q&A (RAG), and an open release (k-anonymous + DP counts).
- **Storage:** Parquet partitioned by `appid` and month; raw is kept so any step can be recomputed.
- **Processing:** pandas for one game, **DuckDB** across games. Kaggle only as a backup.
- **Velocity:** a collector polls every 15–30 min and stops at the last known review ID, so the detector updates **incrementally**.
- **LLMs:** run locally with Ollama, so no text goes to a third party. ChromaDB for vectors, multilingual sentence-transformers for embeddings.
- **Reproducibility:** fixed seeds, `requirements.txt`, games and dates as parameters.

**Pipeline (§6.2)**

| Step | What it does |
|---|---|
| Ingest | Full history, hash |
| Clean | Types, dedup, language |
| Incident list | From news and Valve notices |
| Explore | Daily series, playtime, languages |
| **Bomb detector** | Robust z/IQR on negatives and their share, plus Isolation Forest on reviewer features; each day compared only with the 28 days before it, day-of-week term, floor on the MAD; control games for store-wide events; evaluated by replaying the history |
| Topic labels | Typed LLM questions with probabilities; sure cases automatic, the rest manual; fixed model, temperature 0; 50 reviews labelled twice (Cohen's κ) |
| On/off-topic | Per burst, from the topic labels |
| Review Q&A | ChromaDB + hybrid BM25, hit@k on 30 questions |
| Vote model | Features at review time only, time-based split, logistic regression and gradient boosting, leakage experiment |
| Privacy release | Bands, k ≥ 5, drop rare languages, Laplace noise, measure information loss |

**Privacy (§6.3)**
- Pseudonymise at ingestion; the salt is kept outside the repo.
- Never download names or avatars.
- Strip URLs, @mentions and e-mails from the text before embeddings.
- **ε = 1 per game and month**, split 0.5 for daily counts, 0.3 for negatives, 0.2 for topics.
- Why one ε covers a month: one review per account per game means sensitivity 1, and the days are disjoint, so they compose in parallel. The three query types add up sequentially.
- Laplace noise at ε = 0.5 has a standard deviation of about 2.8 reviews.

**Plan (§6.6): two weeks, three parallel tracks**
- **A, data and detector:** full crawl in the background + collector → detector on the incident list → control games and thresholds.
- **B, text and LLMs:** incident list → 300 labels + LLM topics → on/off-topic, topic evaluation, RAG.
- **C, models and privacy:** silver tables → vote model → privacy release.
- The last two days are for all three of us: results, issues, the presentation.
- **Cut:** extra games (only if the crawl ends early), Kaggle (backup only), Valve's filter (compared only around known incidents), players (only our two weeks), LLM (negatives on flagged days + a sample).

## 9. Conclusions (§7)

1. **The all-time score hides the present:** OW2 is 32.6 % all-time, 64.4 % in the last four weeks, and 50.3 % even before the awards week.
2. **Valve's filter misses the famous bombs:** HD2 and OW2 have 0 reviews removed, so they are what our detector must catch.
3. **CS2 is the opposite of a bomb:** 54.2 % now vs 55.8 % all-time, performance is the top complaint, two bursts flagged. We expect it to be labelled on-topic.
4. **Not every bomb looks the same:** free-to-play OW2 should show accounts with almost no playtime; HD2 protesters had bought the game. This is an expectation.
5. **Keywords can't read the reviews:** 34 characters, up to 29 languages, at least 2/3 match nothing.
6. **Removing the SteamID doesn't anonymise:** 97.3 % unique, 0.2 % with bands.
7. **Not every burst is a bomb, or negative:** the Steam Awards; compare with control games.

## 10. Weak spots: admit them, then show the fix in the notebook

| Weak spot | Say |
|---|---|
| The naive detector uses the median of the whole window, including the future | It's a baseline (§5.3). The real detector is causal: each day is compared only with the 28 days before it, and evaluation replays the history day by day (§6.2, §6.4) |
| Keywords are English + Spanish only | Part of the 2/3 gap is language (§5.3, §7); deliverable 2 reports the baseline split into English/Spanish and other languages (§6.4) |
| Sample = the 5,000 most recent reviews, mostly the Steam Awards week | A first look, not evaluation data (§5.3); deliverable 2 crawls the full history |
| The incident list has only ~10–40 incidents | Recall is also reported per incident, plus detection delay and hand-checked precision (§1.3, §6.4) |
| On/off-topic "agreement" flatters with unbalanced classes | Cohen's κ as well (§1.3, §6.4) |
| Hand labels could be unreliable | 50 of the 300 labelled by two of us, Cohen's κ (§1.3, §6.2) |
| LLM labels are not reproducible | Fixed model version, temperature 0 (§6.1, §6.2) |
| Six games can't generalise | Case studies chosen for contrast, reported per game (§1.5) |
| Weekday and sale effects | A day-of-week term plus the control games (§6.2) |
| MAD can be 0 on quiet days | 5.2.9 uses 1 (`or 1`); the real detector puts a floor on the MAD (§6.2) |
| §5.2.5 Parquet *with* text vs CSV *without* text | 5.2.5 also prints Parquet vs CSV on the same columns (needs the Colab re-run) |
| k-anonymity doesn't stop attribute disclosure | Stated in §6.3: votes and texts are public anyway; we protect the link between an author's records, and the release has no author-level link between games |
| Generative AI use | Declared at the top of the notebook: text, data-access code, tables, slides and talk script; every number checked against the outputs |

## 11. Definitions in one line

- **Robust z / MAD:** the median absolute deviation, scaled by 0.6745. A bomb can't inflate it the way it inflates the mean and the standard deviation. 3.5 is the threshold from Iglewicz & Hoaglin.
- **Isolation Forest:** finds points that are easy to isolate with random splits, i.e. unusual combinations, without labels.
- **Leakage:** a feature measured after the event you predict.
- **Time-based split:** train on the past, test on the future.
- **Macro-F1:** the F1 averaged per class, so rare topics count equally.
- **hit@5:** the right review is in the top 5 retrieved.
- **RAG:** retrieve reviews, then answer with citations from them.
- **Decision model:** a typed question with probabilities; sure answers are automated and the rest go to a person.
- **Pseudonymisation vs anonymisation:** a salted hash is pseudonymisation, so GDPR still applies.
- **Quasi-identifier:** not identifying alone, but identifying in combination.
- **k-anonymity:** each published combination of quasi-identifiers is shared by ≥ k people.
- **Differential privacy:** adding or removing one person barely changes the output. ε is the budget: smaller means more noise.
- **Laplace scale:** sensitivity / ε.
- **Hash width:** 16 hex characters of SHA-256 = 64 bits. Collision probability at about 30 k authors is around 10⁻¹¹.
- **HyperLogLog / Count-Min:** sketches for counting distinct items and frequent items in a few kilobytes (session 3, not used).
