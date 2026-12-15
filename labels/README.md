# Labels

Files here hold identifiers and labels only: never review text, never author fields.

## `incidents.csv` (track B, frozen when the Valve rows are in, planned for Sun 13 Dec 2026 20:00, see `docs/plan.md` D12)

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

**Freezing** = one commit that adds the last rows and sets `INCIDENTS_FROZEN = True` in `src/radar/config.py`. Until then `04_detector`, the detector cell of `08_privacy` and the label sample of `05_labels` refuse to run; the test suite fails if the flag is set on an empty list. If the Valve screen is late, see the proposal of 13 Dec in `docs/issues.md`.

Checked by `detect.check_incidents` (the test suite fails on a malformed row; `04_detector` also checks `launch` against the first review day). Draft the Valve rows with `detect.valve_incident_rows(pd.read_csv('labels/valve_periods.csv'), detect.load_incidents('labels/incidents.csv'))`: a period that overlaps a news incident is named in `notes`; merging it (`source_type = both`, which dates to keep) is decided by hand. Plan D15: it leaves out the store-wide periods (`detect.valve_marked(pd.read_csv('labels/valve_periods.csv'))` lists them, with `cluster_games` and `store_event`) and cuts periods longer than 30 days to their first 30 days.

Candidates, with their sources and the inclusion rule: `incident_candidates.md` (news incidents of the six games, off-topic bombs of the extra games, on-topic collapses of other games) and `valve_periods.csv` (Valve-flagged periods found by the screen, plan D13).

## `valve_periods.csv` (plan D13)

Written by `python -m radar.crawl valve-screen` (in the data folder; copy it here): `appid, game, start_day, end_day, days, windows_flagged, removed, removed_all_time`. ≤ 7-day windows with ≥ 10 reviews removed by Valve's filter, grouped when less than a week apart; periods with ≥ 100 removed reviews; start and end = first and last day with ≥ 10 removed (plan D13). The screen of 13 Dec 2026: 49 periods in 17 games (109 games screened, 12,204 calls).

## `steam_events.csv` (plan D15)

Steam's store-wide events (seasonal sales, Steam Awards nominations): `event, start_day, end_day, source_url, note`, one source per row, all Valve's own posts (SteamDB refuses automated access; the press pages did not load). A start day is the date of Valve's "the sale is on" post when no start is stated (posted at launch, 10am Pacific: the same UTC day); three end days come from relative wording (`note`). 48 events, 2016–2025; not found on Valve's pages: Lunar New Year 2017, 2019 and 2023–2025, Spring Sales before 2023, Halloween 2018, the ends of Summer 2020 and the start of Summer 2022. A Valve period that starts inside one of them (±1 day) and is shared, ±3 days, by periods of at least 3 games is store-wide, not an incident.

## `topics_hand.csv` (track B, plan section 5)

`review_id, appid, labeler, about_game, topic, translated`, exported by `05_labels` from the filled sheets (the sheets have text and stay in Drive). To fill a sheet quickly: `python -m radar.label_ui sheet_matias.csv` opens it in the browser, keyboard only (`y`/`n`, `1`–`8`, `t`), saving into the same CSV; each sheet gets its own secret link, and it must stay on your machine or the home network, never the internet.

## `rag_questions.csv` (track B, plan section 6)

`qid, question, source_review_id, answerable`: 30 answerable questions, each drafted by a local model from one review (its `review_id`) and chosen or reworded by one of us, and 10 the corpus cannot answer (`source_review_id` empty, `answerable` false). Written before the index is queried.

## `precision_check.csv` (track A, plan D6)

Written by `04_detector` (one row per alert episode, which ones to check); filled by hand: `verdict` (explained / unexplained), `cause`, `topic_type` (on_topic / off_topic). Episode ids and labels only.

## `deep_days_candidates.csv`, `incident_candidates.md`

The days crawled for the deep samples of the dated candidates, and the candidates with their sources (input for `incidents.csv`).
