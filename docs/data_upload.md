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

## Round 2: ready (Mon 14 Dec, 01:00 local)

The crawl chain ended on Sun 13 Dec at 23:44 UTC. Every step exited with code 0, and every raw file parses. `round2_raw.zip` (355 MB; 1.70 GB unzipped; 179 files and the manifest) holds:

| Folder | Files | Content |
|---|---|---|
| `raw/daily/` | 31 | Every daily series, **replacing round 1**: the six core games (unchanged), the 12 extra games with the days added around the Valve periods, 11 games of the Valve screen in their windows (D13, D15), and the two store-wide controls (Terraria, Stardew Valley, 1 Jul 2016 – 11 Dec 2026) |
| `raw/daily_valve/` | 6 | Valve's off-topic filter day by day, inside every week where Valve removed reviews: Cities: Skylines II (107 weeks) and Cyberpunk 2077 (65 weeks). The other four files are empty: those games have no week with removed reviews |
| `raw/deep/` | 29 | Negatives of every candidate day (`labels/deep_days_candidates.csv`) and every Valve-period day (`work/deep_days_valve.csv`, 259 days): up to 5 pages of 100 from each of 4 six-hour windows |
| `raw/valve_screen/` | 110 | The Valve screen: one cache file per screened game (109) and the list of screened games (`universe.json`) |
| `raw/first_day.json` | 1 | First review day of each game |
| `labels/valve_periods.csv`, `work/deep_days_valve.csv` | 2 | The 49 Valve periods (also in git) and the deep days of the Valve periods |
| `raw/MANIFEST_round2.csv` | 1 | Name, size, line count and sha256 of every file |

The zip was checked before upload. Round 1 and then round 2 were unzipped into one folder, as on Drive, and the sha256 checks passed. `python -m radar.clean` then ran on it with a dummy salt and reported 0 problems. The output was 24,931 game-days in 31 games and 8,196,226 reviews counted:

| Role | Games | Days | Reviews counted |
|---|---|---|---|
| core | 6 | 11,628 | 4,067,911 (the same as round 1) |
| extra | 12 | 3,347 | 730,067 |
| valve | 11 | 2,324 | 901,061 |
| control | 2 | 7,632 | 2,497,187 |

It also gave 1,204 Valve days (2 games), 185,187 deep reviews (29 games) and 1,985,654 sampled reviews in `silver/reviews`. The dummy-salt output was deleted. These counts do not depend on the salt, so `02_clean` with the team salt should print the same.

### How to upload it

1. If round 1 is not on Drive yet, upload and check it first (above). Round 2 does not repeat `raw/weekly_valve/`.
2. Upload `round2_raw.zip` to `MyDrive/BigData/`. Then run the round 1 cell with the round 2 names:

```python
from google.colab import drive; drive.mount("/content/drive")
!unzip -o -q "/content/drive/MyDrive/BigData/round2_raw.zip" -d "/content/drive/MyDrive/BigData/data"
import csv; from pathlib import Path
DATA = Path("/content/drive/MyDrive/BigData/data")
rows = list(csv.DictReader(open(DATA / "raw/MANIFEST_round2.csv")))
bad = [r["file"] for r in rows if not (DATA / r["file"]).exists() or (DATA / r["file"]).stat().st_size != int(r["bytes"])]
print(f"{len(rows)} files, problems: {bad or 'none'}")
```

3. Expected output: `179 files, problems: none`. Then delete `round2_raw.zip` from Drive.
4. Run `02_clean` again, with the team salt. It rebuilds bronze and silver from raw, so the round-1 tables are replaced. It should end with `0 problems` and the counts above.

### If a round is uploaded as an extracted folder

On Mon 14 Dec round 2 went up already extracted, as `BigData/round2_raw/` (`raw/`, `labels/`, `work/`). Then:

1. **Sharing:** `BigData` holds SteamIDs and the salt. Its general access must be **Restricted**, with the three of us added by email; never "Anyone with the link". Check it in Drive (Share → General access).
2. **Each of us, once:** if `BigData` is in "Shared with me" rather than in your own My Drive, right-click it → Organise → Add shortcut → My Drive. The notebooks look for `/content/drive/MyDrive/BigData/data` and stop with this hint if it is missing.
3. **Run `02_clean`.** Its cell "Merge the uploaded rounds" (`clean.merge_rounds`) copies the round folder into `data/`, checks every file against the manifests and must print 0 problems. Then delete the `round*_raw` folders in Drive, and the rest of the notebook builds bronze and silver as above.

## Round 3: done (Tue 15 Dec)

**Done.** The official `04_detector` ran on Matias's machine and the cell below printed 215 episodes and 1,078 deep days, 0 missing and 0 extra, so it unpacked the zip; `02_clean` then gave 0 problems and 326,345 deep reviews in 31 games (`docs/status.md`). The zip is deleted from Drive, and the laptop copies of `data/raw/` and `data/upload/` were deleted on Tue 15 Dec (they held SteamIDs); only the three manifests are kept, in `data/work/manifests/` (no SteamIDs). The steps as they were run:

The phase-2 deep crawl ran on Mon 14 Dec night, before the official `04_detector`, from a local replay of the primary detector (issues log, 15 Dec). The primary rule reads only `silver/daily_series.parquet`, which has no salted column, so the official run must give the same episodes. Round 3 is unpacked only after that check, which a cell does by itself.

`round3_raw.zip` (66.1 MB; sha256 `0e71fe58…42d83`) unpacks to `round3_raw/`: the 30 files of `raw/deep/` that changed (whole files, 2 of them new: Terraria and Stardew Valley), `raw/MANIFEST_round3.csv` (`file,bytes,lines,sha256`) and `work/deep_days_phase2.csv` (the 1,078 game-days crawled: every incident day `[S − 1, E + 1]` and the first 7 days of each of the preview's 215 episodes, by the code of `01_ingest` cell 13). 283.4 MB unpacked. `radar.clean` on the data after phase 2, with a dummy salt: 0 problems, 326,345 deep reviews in 31 games (185,187 in 29 after round 2); the daily series, the Valve tables and the sampled reviews are unchanged, so `04_detector` (its Isolation Forest reads the daily samples, not the deep ones) does not need to run again.

1. Put `round3_raw.zip` in `MyDrive/BigData/`, as it is (not inside `data/`, not unpacked).
2. Run the official `04_detector`, then this cell at its end. It recomputes the deep days from the official episodes and unpacks the zip into `BigData/round3_raw/` only if they are exactly the crawled ones; otherwise it prints the missing and extra days and unpacks nothing (send them to Carles: the extra days are crawled on top, the `deep` job is resumable, and round 3 is rebuilt).

   ```python
   # Round 3 gate: paste at the end of 04_detector, after Run all (uses REPO, DATA, detect, pd, Path from its cells).
   # It unpacks BigData/round3_raw.zip only if the official episodes give exactly the deep days crawled on 14 Dec.
   import zipfile
   ZIP = DATA.parent / "round3_raw.zip"
   inc = detect.load_incidents(Path(REPO) / "labels" / "incidents.csv")
   ep = pd.read_parquet(DATA / "silver" / "episodes_primary.parquet")
   one = pd.Timedelta(days=1)
   days = [(r.appid, d) for r in inc.itertuples() for d in pd.date_range(r.start_day - one, r.end_day + one)]
   days += [(r.appid, d) for r in ep.itertuples() for d in pd.date_range(r.start, min(r.end, r.start + 6 * one))]
   official = {(int(a), d.strftime("%Y-%m-%d")) for a, d in days}
   with zipfile.ZipFile(ZIP) as z:
       crawled = pd.read_csv(z.open("round3_raw/work/deep_days_phase2.csv"), dtype={"day": str})
   crawled = {(int(a), d) for a, d in crawled.itertuples(index=False)}
   missing, extra = sorted(official - crawled), sorted(crawled - official)
   print(f"{len(ep)} episodes, {len(official)} deep days; crawled {len(crawled)}; missing {len(missing)}, extra {len(extra)}")
   if missing or extra:
       print("STOP, nothing unpacked. Send Carles these two lines:")
       print("missing", missing)
       print("extra", extra)
   else:
       with zipfile.ZipFile(ZIP) as z:
           z.extractall(DATA.parent)
       print(f"OK: unpacked into {DATA.parent / 'round3_raw'}. Now run 02_clean (merge: 0 problems; "
             "326,345 deep reviews), then delete BigData/round3_raw/ and BigData/round3_raw.zip")
   ```
3. Run `02_clean`. Its merge cell copies the 30 files over `data/raw/deep/` and checks them against `MANIFEST_round3.csv`: it must print 0 problems. The rest of `02_clean` should end with 0 problems and 326,345 deep reviews. Then delete `BigData/round3_raw/` and `BigData/round3_raw.zip`.
4. Delete the laptop copy of `data/raw/` and `data/upload/` (they hold SteamIDs).

Rehearsed on the laptop (Tue 15 Dec): rounds 1 and 2 unpacked into a scratch `BigData/data/` as on Drive, the zip next to it; the cell stopped with one preview episode removed and unpacked with all 215; `merge_rounds`: 187 files in the manifests, 0 problems; `radar.clean` with a dummy salt: 0 problems, 326,345 deep reviews in 31 games, 24,931 game-days and 8,196,226 reviews. The scratch copy was deleted.

## What is left after round 2

1. **Incident freeze** (human). The draft in `labels/incidents.csv` has 59 rows: 19 news, 35 Valve and 5 merged (`detect.valve_incident_rows` gave 40 Valve rows; 5 overlap a news row and are merged). Decide the open `topic_type`s (HD2 anti-cheat, OW2 launch) and check `hd2_roadmap_2026` by hand (notes in the file), then commit with `INCIDENTS_FROZEN = True`. It blocks `04_detector` and the 300 sample.
2. `04_detector`: the official run on the frozen list. It writes the alert days.
3. Deep samples phase 2, for the alert days that are not incident days: crawled on Mon 14 Dec night; round 3 above, then `02_clean` once more. **Done Tue 15 Dec.**
4. `05_labels` (the 300 sample, 50 labelled twice), `06_rag`, and `07_vote` and `08_privacy` again on the final silver.

The laptop copy of `data/raw/` stayed until round 3 had been checked on Drive (the phase-2 deep samples were appended to the round-2 files in `raw/deep/`). It was deleted on Tue 15 Dec, with `data/upload/`, because it held SteamIDs.
