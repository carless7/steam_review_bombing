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
}

ALL_GAMES = {**CORE_GAMES, **{appid: name for appid, (name, _, _) in EXTRA_GAMES.items()}}

COLAB_DATA = Path("/content/drive/MyDrive/BigData/data")


def data_dir() -> Path:
    """Where data lives: $RADAR_DATA if set, the shared Drive folder in Colab, else ./data (gitignored)."""
    if os.environ.get("RADAR_DATA"):
        return Path(os.environ["RADAR_DATA"])
    if COLAB_DATA.exists():
        return COLAB_DATA
    return Path(__file__).resolve().parents[2] / "data"
