"""Games and paths shared by every stage (docs/plan.md, sections 2 and 3)."""
from __future__ import annotations

import os
from pathlib import Path

# The six case-study games of the proposal (section 5.1), in crawl order.
CORE_GAMES = {
    553850: "Helldivers 2",
    2357570: "Overwatch 2",
    949230: "Cities: Skylines II",
    1091500: "Cyberpunk 2077",
    1086940: "Baldur's Gate 3",
    275850: "No Man's Sky",
}

# Candidate extra games (plan D3): only one window around a documented post-launch bomb is crawled.
# (name, first day, last day), UTC, both included. The windows are generous so that the 28-day
# baseline before the incident and the weeks after it fit; the exact incident dates come from
# labels/incidents.csv, with a source, not from here.
EXTRA_GAMES = {
    49520: ("Borderlands 2", "2018-11-01", "2019-07-31"),
    383870: ("Firewatch", "2017-04-01", "2017-12-31"),
    214950: ("Total War: ROME II", "2018-04-01", "2018-12-31"),
    271590: ("Grand Theft Auto V Legacy", "2017-01-01", "2017-09-30"),   # store name since 2025
    286690: ("Metro 2033 Redux", "2018-08-01", "2019-04-30"),
    287390: ("Metro: Last Light Redux", "2018-08-01", "2019-04-30"),   # bombed with Metro 2033 Redux (Kotaku)
    # on-topic collapses after launch (plan D13): 150 days before to 60 days after the sourced start day
    440: ("Team Fortress 2", "2024-01-05", "2024-08-02"),
    1172470: ("Apex Legends", "2024-02-09", "2024-09-06"),
    236390: ("War Thunder", "2022-12-18", "2023-07-16"),
    1778820: ("TEKKEN 8", "2024-11-02", "2025-05-31"),
    218620: ("PAYDAY 2", "2015-05-18", "2015-12-14"),
    377160: ("Fallout 4", "2025-06-13", "2026-01-09"),
}

# Store-wide controls (plan D13): big, stable games crawled over the whole period of our data, so the
# store-wide discount of the detector has the same reference every day (sales, Steam Awards).
CONTROL_GAMES = {
    105600: ("Terraria", "2016-07-01", "2026-12-11"),
    413150: ("Stardew Valley", "2016-07-01", "2026-12-11"),
}

# Valve-flagged incidents (plan D13): games are screened from SteamSpy's public top-100 lists; their
# flagged periods are found by the crawler (labels/valve_periods.csv), not chosen by us.
STEAMSPY_LISTS = ("top100forever", "top100owned", "top100in2weeks")
VALVE_MIN_DAY = 10          # a flagged window (<= 7 days) and the start/end day have >= 10 reviews removed
VALVE_LEAF_DAYS = 7         # windows are halved down to <= 7 days; flagged windows less than a week apart form one period
VALVE_SPLIT_MIN = 50        # a window longer than 7 days is only split if it holds >= 50 removed reviews
VALVE_MIN_PERIOD = 100      # a period counts as an incident with at least 100 reviews removed
VALVE_WINDOW = (60, 14)     # daily series crawled from 60 days before to 14 days after a period
# Plan D15 (13 Dec, before the freeze): a period whose start is shared (+-3 days) by periods of at least 3 games
# and falls in a Steam store-wide event (labels/steam_events.csv) is a store action, not an incident; a period
# longer than 30 days counts by its start, and only its first 30 days are used.
VALVE_CLUSTER_DAYS = 3
VALVE_CLUSTER_GAMES = 3
VALVE_LONG_DAYS = 30
# True only in the commit that freezes labels/incidents.csv (plan D12). Until then no notebook runs the
# detector on the real series or draws the label sample from the list (plan section 4).
INCIDENTS_FROZEN = False
LAST_DAY = "2026-12-11"     # last complete UTC day of our data

ALL_GAMES = {**CORE_GAMES,
             **{appid: name for appid, (name, _, _) in EXTRA_GAMES.items()},
             **{appid: name for appid, (name, _, _) in CONTROL_GAMES.items()}}

COLAB_DATA = Path("/content/drive/MyDrive/BigData/data")


def role(appid: int) -> str:
    """core (the six case studies), extra (window around a news incident), control, valve (screened)."""
    if appid in CORE_GAMES:
        return "core"
    if appid in EXTRA_GAMES:
        return "extra"
    if appid in CONTROL_GAMES:
        return "control"
    return "valve"


def game_names(data: Path | None = None) -> dict[int, str]:
    """Names of every game we have: the configured ones plus the screened ones (raw/valve_screen)."""
    import json
    names = dict(ALL_GAMES)
    path = (data or data_dir()) / "raw" / "valve_screen" / "universe.json"
    if path.exists():
        for appid, name in json.loads(path.read_text(encoding="utf-8"))["games"].items():
            names.setdefault(int(appid), name)
    return names


def data_dir() -> Path:
    """Where data lives: $RADAR_DATA if set, the shared Drive folder in Colab, else ./data (gitignored)."""
    if os.environ.get("RADAR_DATA"):
        return Path(os.environ["RADAR_DATA"])
    if COLAB_DATA.exists():
        return COLAB_DATA
    if Path("/content/drive").exists():   # Colab with Drive mounted, but no BigData folder in My Drive
        raise FileNotFoundError(f"{COLAB_DATA} not found. If BigData was shared with you, open it in Drive "
                                "('Shared with me') and use Organise > Add shortcut > My Drive, then run again.")
    return Path(__file__).resolve().parents[2] / "data"
