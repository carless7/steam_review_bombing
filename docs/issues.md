# Issues log

One line per problem, the day it happens. This becomes section 8.3 of `deliverable2.ipynb`. Numbers marked *(probe)* come from a one-off API check and must be reproduced in a notebook output before they are quoted.

| Date | Area | What happened | What we changed | Ref. |
|---|---|---|---|---|
| 2026-12-12 | Plan | Implementation starts on 12 Dec instead of 3 Dec: five days left instead of two weeks | Priorities and cut order in `docs/plan.md` | plan §9–10 |
| 2026-12-12 | Ingest | The Steamworks page of `GetAppReviews` documents `date_range_start` / `date_range_end` (creation time, Unix seconds) but not whether they combine with the cursor. A probe showed they do: pages stay inside the window, sorted, no overlaps | No full-history crawl: one call per game and UTC day | D1 |
| 2026-12-12 | Ingest | `query_summary` returns the totals of the date window (HD2, 4 May 2024: 88,584 reviews, 38,174 negative *(probe)*), so daily counts are exact without downloading every review | Daily series from `query_summary`; reviews kept as a sample of up to 100 per day | D1 |
| 2026-12-12 | Ingest | `num_per_page=0` returns the default 20 reviews, not 0 | Count-only calls use `num_per_page=1` | plan §3 |
| 2026-12-12 | Data quality | HD2 reviews created on 4 May 2024 are 57 % positive today *(probe)*. The API gives the current vote, so votes changed after Sony's reversal may hide part of the bomb | To measure with `timestamp_updated` in the samples; declared as a limitation | plan §3 |
| 2026-12-12 | Ground truth | Valve's filter gives the same count for HD2 on 3–6 May 2024 with and without it (347,209 *(probe)*): the PSN bomb was not flagged | Confirms Valve's labels are weak ground truth; own incident list | D2 |
| 2026-12-12 | Detector | Four incidents of the six games start at launch (OW2, CS2, CP77, NMS): a causal detector has no 28 past days there, and the six games may not reach 10 post-launch incidents | Launch incidents evaluated apart with a cold-start rule; up to 5 extra games with post-launch bombs | D3, D4 |
| 2026-12-12 | Vote model | `num_reviews` and the community signals (`votes_up`, `weighted_vote_score`, `comment_count`...) are measured at crawl time, like `playtime_forever`; the proposal listed "number of games reviewed" as a feature | Moved to the leaky set; reported in both sets | D8 |
| 2026-12-12 | Text | The embedding model used in class (`all-MiniLM-L6-v2`) is English-only; reviews come in 26–29 languages per game | `paraphrase-multilingual-MiniLM-L12-v2` | D9 |
| 2026-12-12 | Scope | The players-online collector was planned from day 1; started now, it would cover 5 days and no incident | Cut; research question 4 left as future work | D11 |
| 2026-12-12 | Infra | The laptop that runs the overnight crawl has no Google Drive client | Raw pages written to `data/raw/` (gitignored), uploaded to the private Drive folder on 13 Dec, then deleted locally | D12 |
| 2026-12-12 | Privacy | The new API returns `hardware` (OS, CPU, GPU, RAM) on some reviews (57 of the first 10,000 of HD2 *(probe)*): a quasi-identifier the proposal did not list | Dropped at bronze with Steam Deck playtime and developer replies (data minimisation); a test scans every bronze/silver file for SteamIDs and hardware strings | `radar/clean.py` |
| 2026-12-12 | Privacy | The proposal's code created a new random salt when none was found: with three people this silently gives hashes that do not match | `load_salt` never creates one and stops; `salt_fingerprint` prints a one-way tag the three of us compare | `02_clean` |
| 2026-12-12 | Clean | Reading a raw file twice while the crawler appended to it gave counts and reviews from different moments (27,100 vs 27,200 sample reviews) | Each raw file is read once; silver checks the sample size against the daily pages | `radar/clean.py` |
| 2026-12-12 | Data quality | 24–26 % of the HD2 sample reviews were edited after they were written *(smoke test on the first ~300 days)* | `edited` column in silver; supports the "current vote" limitation | plan §3 |
| 2026-12-12 | Sampling | The daily sample has up to 100 reviews per day whatever the day's size, so big days are under-represented: HD2 sample 16.6 % negative vs 25.7 % in the exact series *(smoke test)* | Exact shares come from the daily series; shares estimated from the sample are weighted by `day_total / sample_n` | plan §3 |
| 2026-12-12 | Text | Review text contains Steam BBCode (`[b]`, `[url=…]`, `[spoiler]`) besides URLs | Removed in `review_clean`; silver keeps only the cleaned text | `radar/clean.py` |
