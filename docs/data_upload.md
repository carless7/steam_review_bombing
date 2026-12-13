# Data upload to Drive, and what each notebook waits for

The crawl runs on Carles's laptop (`data/` there), not on Colab: Colab disconnects, and the crawler is resumable but slow (about 1 call per second). The team works from `MyDrive/BigData/data/` on Drive. The data goes up in two rounds.

Raw files hold SteamIDs. They live only in the private `MyDrive/BigData/` folder, shared with the three of us. Never put them in git, in a shared link or in "anyone with the link" mode.

## Round 1: available now (Sun 13 Dec, morning)

`round1_raw.zip` (197 MB; 880 MB unzipped) holds:

| Folder | Files | Content | Final? |
|---|---|---|---|
| `raw/daily/` | 18 | One record per game and UTC day: exact totals and negatives, plus up to 100 reviews. Six core games over their full history; 12 extra games in their windows | Core games: yes. Extra games: Valve windows may add days to some of them in round 2 |
| `raw/weekly_valve/` | 6 | Six core games, every week, Valve's off-topic filter off and on | Yes |
| `raw/MANIFEST_round1.csv` | 1 | Name, size, line count and sha256 of every file | |

The zip was checked before upload. It was unzipped, the sha256 checks passed, and `python -m radar.clean` ran on it with a dummy salt and reported 0 problems. The output was 14,536 game-days: 4,067,911 reviews over 11,628 days for the six core games, plus 2,908 days for the 12 extras. The dummy-salt output was deleted.

### How to upload it

1. Upload `round1_raw.zip` to `MyDrive/BigData/` at drive.google.com (New → File upload). Uploading the zip is about 4–5 times faster than uploading the folders.
2. Open any notebook in Colab, mount Drive, unzip into the data folder and check the sizes. Run this cell:

```python
from google.colab import drive; drive.mount("/content/drive")
!unzip -o -q "/content/drive/MyDrive/BigData/round1_raw.zip" -d "/content/drive/MyDrive/BigData/data"
import csv; from pathlib import Path
DATA = Path("/content/drive/MyDrive/BigData/data")
rows = list(csv.DictReader(open(DATA / "raw/MANIFEST_round1.csv")))
bad = [r["file"] for r in rows if not (DATA / r["file"]).exists() or (DATA / r["file"]).stat().st_size != int(r["bytes"])]
print(f"{len(rows)} files, problems: {bad or 'none'}")
```

3. Expected output: `24 files, problems: none`. Then delete `round1_raw.zip` from Drive, so one copy of the raw data is left.
4. Run `notebooks/02_clean.ipynb` with the team salt (the Colab secret `STEAM_SALT`, or `MyDrive/BigData/salt.txt`). Each of us checks that the printed salt fingerprint is the same. It writes `bronze/` and `silver/` on Drive in a few minutes. It should end with `0 problems`.

### What can start after round 1

| Notebook / task | Can start? | Note |
|---|---|---|
| `02_clean` | Yes | Run it once, as above |
| `03_explore` | Yes | Core games are final |
| `07_vote` (vote model, leakage experiment) | Yes | Final numbers: run it again after round 2 |
| `08_privacy` (DP counts, k-anonymity, uniqueness) | Yes | Final release: run it again after round 2. The DP counts are drawn once (core games are final, so the round-1 draw stays). The "detector on DP counts" cell is skipped until the freeze |
| `labels/incidents.csv`, the news rows | Yes | Needs only `labels/incident_candidates.md` and the sources. Do **not** look at detector output before the freeze |
| `05_labels`, `06_rag` setup (T4, Ollama, decision model, embedding model) | Yes | Only the setup cells and the smoke-test cell of each (made-up reviews, no data). The sample of 300 and the RAG corpus are drawn once and cached on Drive, so their cells refuse to run before the freeze and round 2 |

## What is still missing

The crawl continues on the laptop. These times are estimates in UTC (local time is UTC+1). The Valve screen is slower on games with many waves of removed reviews. For example, PUBG alone needs several hundred calls. The times below may therefore move by hours.

| Missing data | Crawl step | Expected | Blocks |
|---|---|---|---|
| `labels/valve_periods.csv` (Valve-flagged periods of 109 games) | `valve-screen` | done, Sun 13 17:00 local (49 periods in 17 games) | The Valve rows of `labels/incidents.csv`, and so the **freeze**. It reaches everyone through **git**, as `labels/valve_periods.csv`, not Drive |
| `raw/daily/` days around every Valve period (extra and Valve games) | `valve-windows` | after the sale calendar of D15, about 3,100 days (1.5 h) | Detector evaluation on the Valve incidents |
| `raw/deep/` (negatives of every incident day: up to 5 pages of 100 from each of 4 six-hour windows) | `deep` (candidates, then Valve periods) | after the windows, about 2–3 h | `05_labels` (the 150 incident reviews of the 300 hand labels), on/off-topic of bursts, `06_rag` corpus (deep samples + 50,000 daily reviews) and its 30 + 10 test questions |
| `raw/daily_valve/` (Cities: Skylines II, Cyberpunk 2077, day by day) | `valve-days` | about 40 min | Valve ground truth by day for the core games (on/off-topic goal) |
| `raw/daily/105600.jsonl`, `413150.jsonl` (Terraria, Stardew Valley, Jul 2016 – Dec 2026) | `controls` | the last step, about 3 h | The store-wide discount of the detector before 2020, when only No Man's Sky among the core games has data (the extra games' windows fall there), so the **official `04_detector` run** |
| `labels/incidents.csv`, frozen | human | when the Valve rows are in (Sun 13 night or Mon 14 morning) | `04_detector` (evaluation) and the sample of the 300 hand labels |

## Round 2: after the chain ends (expected Sun 13 late evening or Mon 14 morning)

Carles makes `round2_raw.zip` with `raw/daily/` (all files, replacing round 1), `raw/daily_valve/`, `raw/deep/`, `raw/valve_screen/`, `raw/first_day.json`, `labels/valve_periods.csv` and `work/deep_days_valve.csv`, with a new manifest. It is uploaded and checked the same way, using `MANIFEST_round2.csv`. Then:

1. `02_clean` again. It rebuilds bronze and silver from raw, so the round-1 tables are replaced.
2. `04_detector`: the official run on the frozen incident list. It writes the alert days.
3. Deep samples phase 2, for the alert days that are not incident days: Carles crawls them (cells "deep samples" of `01_ingest`), round 3 uploads them (small), then `02_clean` once more.
4. `05_labels` (the 300 sample, 50 labelled twice), `06_rag`, and `07_vote` and `08_privacy` again on the final silver.

After round 2 has been checked on Drive, the laptop copy of `data/raw/` is deleted.
