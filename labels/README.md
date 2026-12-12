# Labels

Files here hold identifiers and labels only: never review text, never author fields.

## `incidents.csv` (track B, frozen on Sun 13 Dec 2026 20:00, see `docs/plan.md` D12)

| Column | Meaning |
|---|---|
| `incident_id` | Short id, e.g. `hd2_psn_2024` |
| `appid`, `game` | Steam appid and name |
| `start_day` | First day of the wave, `YYYY-MM-DD`, UTC |
| `end_day` | Last day, `YYYY-MM-DD`; empty means `start_day + 2` |
| `topic_type` | `off_topic` (about something outside the game) or `on_topic` (about the game) |
| `cause` | A few words: `PSN account requirement`, `performance at launch`... |
| `launch` | `true` if it starts within 28 days of the game's first review (evaluated apart, D4) |
| `source_url` | Required: news article or Valve notice that dates the incident |
| `notes` | Optional |

Candidates to check (plan D3, section 4): Helldivers 2 PSN (May 2024), Overwatch 2 Steam launch (Aug 2023), Cities: Skylines II launch (Oct 2023), Cyberpunk 2077 launch (Dec 2020), No Man's Sky launch (Aug 2016), the Cities: Skylines II bursts of Sep and Nov 2026, the days Valve removed for Cyberpunk 2077 and Cities: Skylines II (from the `weekly_valve` crawl), Borderlands 2 (Apr 2019, Borderlands 3 Epic exclusivity), Firewatch (Sep 2017, DMCA against PewDiePie), Total War: Rome II (Sep 2018), GTA V (Jun 2017, OpenIV), Metro 2033 Redux (Jan 2019, Metro Exodus Epic exclusivity). A candidate enters the list only with a source.

## `topics_hand.csv` (track B, plan section 5)

`review_id, appid, labeler, about_game, topic, translated`, exported by `05_labels` from the filled sheets (the sheets have text and stay in Drive).

## `rag_questions.csv` (track B, plan section 6)

`qid, question, source_review_id, answerable`: 30 answerable questions, each written from one review (its `review_id`), and 10 the corpus cannot answer (`source_review_id` empty, `answerable` false). Written before the index is queried.

## `precision_check.csv` (track A, plan D6)

Written by `04_detector` (one row per alert episode, which ones to check); filled by hand: `verdict` (explained / unexplained), `cause`, `topic_type` (on_topic / off_topic). Episode ids and labels only.

## `deep_days_candidates.csv`, `incident_candidates.md`

The days crawled for the deep samples of the dated candidates, and the candidates with their sources (input for `incidents.csv`).
