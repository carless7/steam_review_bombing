"""Which Valve-flagged periods are incidents (plan D13, D15). No third-party dependencies: the crawler and
the detector both use it."""
from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

from radar.config import VALVE_CLUSTER_DAYS, VALVE_CLUSTER_GAMES, VALVE_LONG_DAYS

# Steam's store-wide events (sales, Steam Awards nominations), one source URL per row; kept in the repo.
EVENTS = Path(__file__).resolve().parents[2] / "labels" / "steam_events.csv"


def _day(x) -> date:
    return x if isinstance(x, date) else date.fromisoformat(str(x)[:10])


def load_events(path: Path = EVENTS) -> list[dict]:
    """Rows of labels/steam_events.csv (event, start_day, end_day, source_url); [] if the file is missing."""
    path = Path(path)
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [{"event": r["event"], "start": _day(r["start_day"]), "end": _day(r["end_day"]),
                 "source_url": r["source_url"]} for r in csv.DictReader(f)]


def mark_periods(periods: list[dict], events: list[dict]) -> list[dict]:
    """Every period (a dict with appid, start_day, end_day) with four more keys (plan D15):

    cluster_games: games with a period starting within +-VALVE_CLUSTER_DAYS days of its start, itself included;
    store_event: the store-wide event whose days, +-1 for time zones, contain its start, or "";
    store_wide: cluster_games >= VALVE_CLUSTER_GAMES and a store event: Valve acted on the whole store, so
        it is not an incident of this game (reported apart);
    incident_end_day: its end, or its first VALVE_LONG_DAYS days for a longer period (it counts by its start).
    The periods must be those of the whole screen, so the clusters see every game."""
    starts = [(int(p["appid"]), _day(p["start_day"])) for p in periods]
    one = timedelta(1)
    out = []
    for p in periods:
        s, e = _day(p["start_day"]), _day(p["end_day"])
        games = {a for a, t in starts if abs((t - s).days) <= VALVE_CLUSTER_DAYS}
        event = next((x["event"] for x in events if x["start"] - one <= s <= x["end"] + one), "")
        out.append({**p, "cluster_games": len(games), "store_event": event,
                    "store_wide": len(games) >= VALVE_CLUSTER_GAMES and bool(event),
                    "incident_end_day": min(e, s + timedelta(VALVE_LONG_DAYS - 1)).isoformat()})
    return out
