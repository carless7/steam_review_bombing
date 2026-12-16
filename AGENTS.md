# Instructions for agents

Steam Review Radar: a university Big Data project, three people, delivery on Thu 17 Dec 2026.

## Start here

1. `git pull`, then read the goals and the to-do list: issue #44 (`gh issue view 44`).
2. `PYTHONPATH=src python -m radar.goals` shows where each goal stands, from `results/`.
3. Pick work: `gh issue list --milestone "Deliverable 2" --label P0`, then P1, then P2. Take the first one that is not `blocked`. The split by tracks ended on 15 Dec: ignore the `track-*` labels. Never do a `person-only` issue.
4. Comment on the issue that you start. Put `Closes #n` in the pull request. If you stop halfway, comment what is left.
5. Work that has no issue gets one first, with a priority. When an issue closes, tick it in #44 and remove `blocked` from the issues that waited for it.

Issues say what is left. `docs/status.md` records what was done, and `docs/issues.md` the problems that go into section 8.3.

## Where to look

| File | What |
|---|---|
| `README.md` | Goals, data access, privacy rules, run order |
| `docs/plan.md` | Pre-registered methods and decisions D1-D15 |
| `docs/parallel.md` | The old split by tracks (superseded) |
| `slides/` | The talk: 13 slides and 8 backup, no speaker notes |
| `src/radar/` | The code; notebooks only call it |
| `results/`, `release/`, `labels/` | The only outputs in git, written by `python -m radar.publish` |

## Rules that always hold

- **Targets, the incident list, the hand labels and the test questions never change after seeing results.** A new method is exploratory: write it in `docs/plan.md` before running it and report it next to the official result.
- **The privacy noise is drawn once.** Never run `08_privacy` without the existing `release/` files in the data folder.
- **The repository is public.** No review text, SteamIDs, author hashes or salt in git, issues or pull requests. Do not read review text with a cloud model, and never print the salt.
- **Do not fill in `precision_check.csv`,** and do not show `results/onoff_bursts*.csv` to the person who is filling it in.
- Every number in the text comes from a file in `results/`.
- Code changes come with a test: `PYTHONPATH=src python -m unittest discover -s tests`.
