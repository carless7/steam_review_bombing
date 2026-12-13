"""Saved results of the stage notebooks (README section 9: every number comes from a saved output).

Each stage notebook saves its metric tables with `save(name, obj)` to <data>/results/: tables as CSV,
dictionaries as JSON. `deliverable2.ipynb` reads them back with `load(name)`. Every save is also
appended to results/_log.csv with the time and the git commit of the code that produced it.
"""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from radar.config import data_dir


def results_dir(data: Path | None = None) -> Path:
    path = (data or data_dir()) / "results"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _commit() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=Path(__file__).parent,
                             capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def save(name: str, obj, data: Path | None = None) -> Path:
    """Save a DataFrame/Series (CSV) or a dict (JSON) as results/<name>, and log it."""
    folder = results_dir(data)
    if isinstance(obj, pd.Series):
        obj = obj.to_frame()
    if isinstance(obj, pd.DataFrame):
        path = folder / f"{name}.csv"
        keep_index = not isinstance(obj.index, pd.RangeIndex)
        obj.to_csv(path, index=keep_index)
    elif isinstance(obj, dict):
        path = folder / f"{name}.json"
        path.write_text(json.dumps(obj, indent=1, default=str, ensure_ascii=False), encoding="utf-8")
    else:
        raise TypeError(f"cannot save {type(obj).__name__}: use a DataFrame, a Series or a dict")
    log = folder / "_log.csv"
    entry = pd.DataFrame([{"name": name, "file": path.name,
                           "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           "commit": _commit()}])
    entry.to_csv(log, mode="a", header=not log.exists(), index=False)
    return path


REPO_RESULTS = Path(__file__).resolve().parents[2] / "results"   # copies committed by `python -m radar.publish`


def load(name: str, data: Path | None = None):
    """Load results/<name> saved by `save`: a DataFrame (CSV) or a dict (JSON). Looks in the data folder
    first, then in the repository's results/, so a plain clone reads the committed results."""
    for folder in ((data or data_dir()) / "results", REPO_RESULTS):
        if (folder / f"{name}.json").exists():
            return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
        for ext in (".csv", ".csv.gz"):
            if (folder / f"{name}{ext}").exists():
                return pd.read_csv(folder / f"{name}{ext}")
    raise FileNotFoundError(f"result {name!r} not in {(data or data_dir()) / 'results'} nor in {REPO_RESULTS}")


def index(data: Path | None = None) -> pd.DataFrame:
    """The last save of every result, with time and commit."""
    log = results_dir(data) / "_log.csv"
    if not log.exists():
        log = REPO_RESULTS / "_log.csv"                  # a plain clone: the committed results
    if not log.exists():
        return pd.DataFrame(columns=["name", "file", "saved_at", "commit"])
    return pd.read_csv(log).drop_duplicates("name", keep="last").set_index("name")
