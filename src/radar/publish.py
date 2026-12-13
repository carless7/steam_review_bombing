"""Copy the outputs that are safe to publish from the data folder into the repository, so a clone has
every result without the data or a rerun (README section 6).

    <data>/results/*                  -> results/   metric tables of every stage notebook (+ _log.csv)
    <data>/release/*                  -> release/   the privacy release: DP counts, k-anonymous table
    <data>/labels/valve_periods.csv   -> labels/    plan D13
    <data>/labels/precision_check.csv -> labels/    plan D6 (episode ids and labels)
    <data>/labels_work/topics_hand.csv-> labels/    plan section 5 (review ids and labels, no text)

Nothing else: raw, bronze and silver hold SteamIDs, review text or author hashes and stay in the
private Drive folder (README section 4). Every file is checked before it is written; `check_tree`
is also run by the test suite on what is committed.

Run from the repository root:  python -m radar.publish [--data <folder>]
"""
from __future__ import annotations

import argparse
import gzip
import re
import shutil
from pathlib import Path

from radar.config import data_dir

REPO = Path(__file__).resolve().parents[2]
STEAMID = re.compile(rb"7656119\d{10}")
TEXT_OR_AUTHOR = {"steamid", "author_pid", "review", "review_clean", "text", "hardware"}
EXACT_COUNTS = {"n", "negative", "positive", "count"}       # the release has only the DP columns
MAX_BYTES = 50 * 1024 * 1024                                # GitHub warns above 50 MB
GZIP_ABOVE = 20 * 1024 * 1024

LABEL_FILES = {"labels/valve_periods.csv": "valve_periods.csv", "labels/precision_check.csv": "precision_check.csv",
               "labels_work/topics_hand.csv": "topics_hand.csv"}


def _read(path: Path) -> bytes:
    return gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()


def check_file(path: Path, area: str) -> list[str]:
    """Problems of one file to publish. area: results, release or labels."""
    problems = []
    if path.stat().st_size > MAX_BYTES:
        problems.append(f"{path.name}: larger than 50 MB")
    data = _read(path)
    if STEAMID.search(data):
        problems.append(f"{path.name}: contains a SteamID")
    if path.name.endswith((".csv", ".csv.gz")):
        header = {c.strip().strip('"').lower() for c in data.split(b"\n", 1)[0].decode("utf-8", "replace").split(",")}
        if header & TEXT_OR_AUTHOR:
            problems.append(f"{path.name}: text or author column {sorted(header & TEXT_OR_AUTHOR)}")
        if area != "labels" and "review_id" in header:
            problems.append(f"{path.name}: review_id outside labels/ (D10)")
        if area == "release" and header & EXACT_COUNTS:
            problems.append(f"{path.name}: exact counts {sorted(header & EXACT_COUNTS)} in the release")
    elif path.suffix not in (".json",):
        problems.append(f"{path.name}: only CSV and JSON are published")
    return problems


def check_tree(repo: Path = REPO) -> list[str]:
    """Problems of everything published in the repository (results/, release/, labels/*.csv)."""
    problems = []
    for area, pattern in (("results", "*"), ("release", "*"), ("labels", "*.csv")):
        for p in sorted((repo / area).glob(pattern)) if (repo / area).exists() else []:
            if p.is_file() and p.name != ".gitkeep":
                problems += [f"{area}/{x}" for x in check_file(p, area)]
    return problems


def publish(data: Path, repo: Path = REPO, log=print) -> list[str]:
    """Copy the safe outputs into the repository. Nothing is written if any file fails the check."""
    plan = [(p, repo / area / p.name, area) for area in ("results", "release")
            for p in sorted((data / area).glob("*")) if p.is_file()]
    plan += [(data / src, repo / "labels" / name, "labels") for src, name in LABEL_FILES.items() if (data / src).exists()]
    problems = [f"{src}: {x}" for src, _, area in plan for x in check_file(src, area)
                if not x.endswith("larger than 50 MB")]
    if problems:
        return problems
    for src, dest, _ in plan:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.stat().st_size > GZIP_ABOVE and src.suffix == ".csv":     # pandas reads .csv.gz directly
            dest = dest.with_name(dest.name + ".gz")
            dest.write_bytes(gzip.compress(src.read_bytes(), mtime=0))
        else:
            shutil.copyfile(src, dest)
        log(f"{src} -> {dest.relative_to(repo)}")
    return check_tree(repo)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Copy the publishable outputs into the repository.")
    ap.add_argument("--data", type=Path, help="data folder (default: radar.config.data_dir())")
    args = ap.parse_args(argv)
    problems = publish(args.data or data_dir())
    for p in problems:
        print("PROBLEM", p)
    if problems:
        raise SystemExit(1)
    print("done: review `git status`, then commit results/, release/ and labels/")


if __name__ == "__main__":
    main()
