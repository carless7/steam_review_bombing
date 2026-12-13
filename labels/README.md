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
| `source_type` | `news` (dated by a news source), `valve` (a Valve-flagged period from `valve_periods.csv`) or `both` |
| `source_url` | Required: news article that dates the incident; for `valve`, "valve-flag" (our filter comparison, `valve_periods.csv`) |
| `notes` | Optional |

**Freezing** = one commit that adds the last rows and sets `INCIDENTS_FROZEN = True` in `src/radar/config.py`. Until then `04_detector`, the detector cell of `08_privacy` and the label sample of `05_labels` refuse to run; the test suite fails if the flag is set on an empty list. If `valve_periods.csv` is not in git at 20:00, the news rows are committed at 20:00 and the Valve rows are added mechanically (`detect.valve_incident_rows`) when it arrives, then the flag is set; no detector output exists in between, so the list is still chosen blind (plan D12).

Checked by `detect.check_incidents` (the test suite fails on a malformed row; `04_detector` also checks `launch` against the first review day). Draft the Valve rows with `detect.valve_incident_rows(pd.read_csv('labels/valve_periods.csv'), detect.load_incidents('labels/incidents.csv'))`: a period that overlaps a news incident is named in `notes`; merging it (`source_type = both`, which dates to keep) is decided by hand.

Candidates, with their sources and the inclusion rule: `incident_candidates.md` (news incidents of the six games, off-topic bombs of the extra games, on-topic collapses of other games) and `valve_periods.csv` (Valve-flagged periods found by the screen, plan D13).

## `valve_periods.csv` (plan D13)

Written by `python -m radar.crawl valve-screen` (in the data folder; copy it here): `appid, game, start_day, end_day, days, windows_flagged, removed, removed_all_time`. ≤ 7-day windows with ≥ 10 reviews removed by Valve's filter, grouped when less than a week apart; periods with ≥ 100 removed reviews; start and end = first and last day with ≥ 10 removed (plan D13).

## `topics_hand.csv` (track B, plan section 5)

`review_id, appid, labeler, about_game, topic, translated`, exported by `05_labels` from the filled sheets (the sheets have text and stay in Drive).

## `rag_questions.csv` (track B, plan section 6)

`qid, question, source_review_id, answerable`: 30 answerable questions, each written from one review (its `review_id`), and 10 the corpus cannot answer (`source_review_id` empty, `answerable` false). Written before the index is queried.

## `precision_check.csv` (track A, plan D6)

Written by `04_detector` (one row per alert episode, which ones to check); filled by hand: `verdict` (explained / unexplained), `cause`, `topic_type` (on_topic / off_topic). Episode ids and labels only.

## `deep_days_candidates.csv`, `incident_candidates.md`

The days crawled for the deep samples of the dated candidates, and the candidates with their sources (input for `incidents.csv`).
