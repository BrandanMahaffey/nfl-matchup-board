"""Shared snapshot loaders and background warming for the UI and scheduled job."""

from __future__ import annotations

import atexit
from functools import partial
import os
from pathlib import Path
import weakref
from typing import NamedTuple

import polars as pl
import streamlit as st

from data.bracket import load_bracket
from data.matchups import build_week_board, league_adj_epa_rows, league_st_rows, league_team_rows
from data.nfelo import elo_snapshot_coverage
from data.schedules import current_week, load_schedules
from data.snapshots import SnapshotCache
from data.wide_stats import league_nflverse_rows, league_ngs_rows

DEFAULT_SEASON = 2026
WARM_VIEWS = ("board", "teams", "ngs", "nflverse", "special", "bracket")


class WarmState(NamedTuple):
    status: str
    failed: tuple[str, ...]



def snapshot_directory() -> Path:
    default = Path(__file__).resolve().parents[1] / ".cache" / "snapshots"
    return Path(os.environ.get("NFL_BOARD_SNAPSHOT_DIR", default))


def _close_snapshot_cache(reference) -> None:
    cache = reference()
    if cache is not None:
        cache.close()


@st.cache_resource(show_spinner=False)
def snapshot_cache() -> SnapshotCache:
    cache = SnapshotCache(snapshot_directory(), maintain=_warm_current_views)
    atexit.register(_close_snapshot_cache, weakref.ref(cache))
    return cache


def _schedule(season: int):
    return load_schedules(season).to_dicts()


def _board(season: int, week: int):
    return {"cards": build_week_board(season, week), "adj_epa": league_adj_epa_rows(season, week)}


def _teams(season: int, week: int):
    return {"rows": league_team_rows(season, week), "coverage": elo_snapshot_coverage(season)}


def view_loader(kind: str, season: int, week: int = 0):
    loaders = {"schedule": _schedule, "board": _board, "teams": _teams,
               "bracket": load_bracket, "special": league_st_rows, "nflverse": league_nflverse_rows, "ngs": league_ngs_rows}
    if kind in {"schedule", "bracket"}:
        loader = partial(loaders[kind], season)
        key_week = 0 if kind == "bracket" else week
    else:
        loader = partial(loaders[kind], season, week)
        key_week = week
    return f"v1/{kind}/{season}/{key_week}", loader


def _warm_current_views(cache: SnapshotCache) -> None:
    """Keep the landing week's views active even after every browser disconnects."""
    schedule, _ = cache.request(*view_loader("schedule", DEFAULT_SEASON))
    if schedule is not None:
        week = current_week(pl.DataFrame(schedule.payload))
        warm_views(cache, DEFAULT_SEASON, week)


def warm_views(cache: SnapshotCache, season: int, week: int) -> WarmState:
    """Queue every tab without doing provider work on the UI thread."""
    pending = False
    failed = []
    for kind in WARM_VIEWS:
        snapshot, error = cache.request(*view_loader(kind, season, week))
        if snapshot is None:
            pending = True
            if error:
                failed.append(kind)
    status = "error" if failed else "warming" if pending else "ready"
    return WarmState(status, tuple(failed))
