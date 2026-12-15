# Parallel work, Tue 15 – Thu 17 Dec

> **Superseded on Tue 15 Dec, night.** We stopped splitting the work: one of us finishes everything, and the owners and gates below no longer apply. The rules on data, privacy and targets still hold. What is left: `docs/status.md`.

Written on Mon 14 Dec, evening. Delivery is on **Thu 17 Dec**. This file splits what is left so the three of us (and our agents) can work at the same time. `docs/status.md` stays the record of what is done; tick it there.

## The gates (everything else runs around them)

| Gate | Who | When | Unblocks |
|---|---|---|---|
| **G0** `BigData` on Drive set to **Restricted**, the three of us added by email, a **new** salt in `BigData/salt.txt`. Each of us adds a My Drive shortcut to `BigData` | Drive owner; then each of us | **Done Mon 14 Dec, 20:33 (new salt in `BigData/salt.txt`)** | everything on Drive |
| **G1** Incident freeze: decide the `topic_type` of `hd2_anticheat_2026` and `ow2_launch_2023`, check `hd2_roadmap_2026` by hand, commit with `INCIDENTS_FROZEN = True` | Matias (B) | **Done** Mon 14 Dec, evening | `04_detector`, the 300 sample of `05_labels`, the detector cell of `08_privacy` |
| **G2** Official `02_clean` in Colab with the team salt; the three of us compare the printed salt fingerprint | Drive owner | **Done Mon 14 Dec, 20:58, on Matias's machine; fingerprint `8577bf5b`, compare it in Colab** | `03`, `05`, `06`, `07`, `08` on real silver |
| **G3** Official `04_detector`, then the phase-2 deep crawl on Carles's laptop (alert days + HD2 2025-05-27), uploaded as round 3, then `02_clean` again | Carles (A) | 04 Tue afternoon; crawl Tue night; round 3 Wed morning | on/off-topic of bursts (`05`), DP topic counts (`08`) |

Round 1's `weekly_valve/` is on Drive since Mon 14 Dec, 19:36 (`data/raw/weekly_valve/`, 6 files), so G2 builds `silver/valve_weekly.parquet` too.

## Who does what

| | A · Carles (data, detector) | B · Matias (text, LLMs) | C · Oriol (models, privacy) |
|---|---|---|---|
| **Now, no gate** | Draft the 8.2.1 text frame (round 1's weekly Valve files are already on Drive) | **G1.** Then `05_labels` and `06_rag` setup + smoke cells on a T4. Write the 10 unanswerable RAG questions | Slide skeleton (one slide per goal, 10–15 min). "Use of generative AI" note in `deliverable2.ipynb` |
| **After G1 + G2** | `04_detector` (official); fill the precision sheet with C (`labels/precision_check.csv`); start the phase-2 deep crawl | Draw the 300 sample (`05_labels`), hand-label it; write the 30 answerable RAG questions from silver reviews **before** the index is queried; decision model on the 300 | `03_explore`, `07_vote`, `08_privacy` (official); the 50 double labels of the 300; help A with the precision sheet |
| **Wed 16** | Round 3 upload, `02_clean` again; 8.2.1 text | `05` on/off-topic of bursts (after round 3); 8.2.2 text. Done early (15 Dec): `06_rag`, 8.2.3 and 8.2.4 text | `08` DP topic counts (after `05`); 8.2.5–8.2.6 text; 8.4 conclusions; slides from the saved results |
| **Thu 17** | All: every number in text and slides checked against `results/`; rehearsal; delivery | | |

After each official run: `python -m radar.publish`, then commit the `results/` files your notebooks wrote (README §6).

### Round 3 (Carles)

The phase-2 crawl appends to the files of `raw/deep/` on the laptop. Upload the changed `raw/deep/*.jsonl` plus a `raw/MANIFEST_round3.csv` (`file,bytes,lines,sha256`, like round 2's) as `BigData/round3_raw/`. `02_clean`'s merge cell copies them over and checks the sizes against the newest manifest.

## Rules for every agent (and person)

- `git pull` first; read `docs/status.md`, this file and `docs/plan.md`. Work on a branch, `gh pr create --fill`, `gh pr merge --merge --delete-branch`, then `git pull`. Small PRs, merged quickly.
- **Own only your files.** Stage notebooks have one owner (`04` A; `05`, `06` B; `03`, `07`, `08` C; `01`, `02` A). In `deliverable2.ipynb` edit only your own cells (8.2.1 A; 8.2.2–8.2.4 B; 8.2.5–8.2.6, 8.4 and the AI note C), pull right before editing and open the PR right after. Notebooks are committed without outputs.
- Raw data, bronze, silver and review text never go into git, a chat with a cloud model, or a shared link. Never read or print the salt. `labels/` files hold ids and labels only.
- **Nobody looks at detector output before G1.** Never change a target, a threshold or the incident list after seeing results; a goal not met is reported as it is (8.2) and explained (8.3).
- Every number in the text or the slides comes from a saved output in `results/`. Every problem goes to `docs/issues.md` the day it happens.
- Code changes in `src/radar/` come with a test; run `PYTHONPATH=src python -m unittest discover -s tests` before the PR.

## Prompts for our agents

Paste the one for your track into your coding agent, in a clone of `carless7/steam_review_bombing`.

**Carles (track A)**

```
You help Carles (track A: data and detector) on the Steam review-bombing project, UdL Big Data, deliverable 2, due Thu 17 Dec 2026. Repo: carless7/steam_review_bombing. Start with git pull and read docs/parallel.md (your plan and the rules), docs/status.md, docs/data_upload.md and docs/plan.md.
State on Mon 14 Dec, evening: the incident list is frozen (INCIDENTS_FROZEN = True in main, PR #11). Round 1's weekly Valve files are on Drive and checked (BigData/data/raw/weekly_valve/, 6 files, sizes and checksums match), so there is no weekly_valve.zip to upload. Never upload round 1's raw/daily/ (round 2 replaced it).
Your work, in order:
1. Once the official 02_clean has run with the team salt: guide me through 04_detector in Colab, then the precision sheet (labels/precision_check.csv, episode ids and labels only).
2. Phase-2 deep crawl on my laptop (01_ingest "deep samples" cells; also fetches HD2 2025-05-27), then build round 3 (changed raw/deep files + raw/MANIFEST_round3.csv with file,bytes,lines,sha256) and upload it as BigData/round3_raw/; then 02_clean again.
3. Write the 8.2.1 result text in deliverable2.ipynb from results/ only, and log every problem in docs/issues.md.
Rules: never put raw data, review text or the salt in git or in this chat; edit only track A's notebooks and cells; targets, thresholds and the incident list never change after seeing results; branch -> gh pr create --fill -> gh pr merge --merge --delete-branch; after each official run, python -m radar.publish and commit the results/ files; update docs/status.md when something is done.
```

**Matias (track B)**

```
You help Matias (track B: text and LLMs) on the Steam review-bombing project, UdL Big Data, deliverable 2, due Thu 17 Dec 2026. Repo: carless7/steam_review_bombing. Start with git pull and read docs/parallel.md (your plan and the rules), docs/status.md, labels/README.md and docs/plan.md sections 4–6.
Your work, in order:
1. Done Mon 14 Dec, evening: the incident list is frozen (INCIDENTS_FROZEN = True, PR #11). Never change labels/incidents.csv again.
2. 05_labels and 06_rag setup + smoke cells on a Colab T4. Write the 10 unanswerable questions of labels/rag_questions.csv.
3. After the official 02_clean: draw the 300 sample in 05_labels, help me hand-label it (Oriol labels 50 of them twice), export labels/topics_hand.csv (ids and labels only); write the 30 answerable RAG questions from silver reviews before the index is ever queried; run the decision model and the topic evaluation.
4. Wed, after round 3: on/off-topic of bursts in 05; 06_rag (if not done by Wed 14:00: hybrid -> dense only, then drop RAG and report it). Write 8.2.2–8.2.4 in deliverable2.ipynb from results/ only.
Rules: review text never goes into git, this chat or any cloud model (only local Ollama: inside Colab or on Matias's own GPU); never print the salt; edit only track B's notebooks and cells; targets never change after seeing results; branch -> gh pr create --fill -> gh pr merge --merge --delete-branch; log problems in docs/issues.md and tick docs/status.md.
```

**Oriol (track C)**

```
You help Oriol (track C: models and privacy) on the Steam review-bombing project, UdL Big Data, deliverable 2, due Thu 17 Dec 2026. Repo: carless7/steam_review_bombing. Start with git pull and read docs/parallel.md (your plan and the rules), docs/status.md and docs/plan.md sections 7–8.
State on Mon 14 Dec, evening: the incident list is frozen (INCIDENTS_FROZEN = True in main), so the detector cell of 08_privacy may run once the official 02_clean is done.
Your work, in order:
1. Now: a slide skeleton for a 10–15 min talk (one slide per goal of section 1.3, plus data, method, issues, conclusions), and the "Use of generative AI" note at the top of deliverable2.ipynb.
2. After the official 02_clean (the three of us compare the salt fingerprint): run 03_explore, 07_vote and 08_privacy in Colab. Then python -m radar.publish and commit the results/ and release/ files these notebooks wrote.
3. Label 50 of Matias's 300 reviews a second time (for Cohen's kappa); help Carles with the precision sheet of 04_detector.
4. Wed: 08's DP topic counts after 05_labels has run; write 8.2.5, 8.2.6 and 8.4 in deliverable2.ipynb from results/ only; fill the slides with saved results.
Rules: never put raw data, review text or the salt in git or this chat; the DP release is drawn once (never re-draw it); edit only track C's notebooks and cells; targets never change after seeing results; branch -> gh pr create --fill -> gh pr merge --merge --delete-branch; log problems in docs/issues.md and tick docs/status.md.
```
