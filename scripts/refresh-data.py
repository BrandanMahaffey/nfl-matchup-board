"""Prewarm snapshots without starting Streamlit; suitable for Task Scheduler/cron."""

from argparse import ArgumentParser
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import polars as pl

from data.board_cache import snapshot_directory, view_loader
from data.schedules import current_week
from data.snapshots import SnapshotCache


def main():
    parser = ArgumentParser(description=__doc__)
    supported_seasons = (2024, 2025, 2026)
    parser.add_argument(
        "--season",
        type=int,
        choices=supported_seasons,
        default=None,
        metavar="YEAR",
        help="Season to prewarm (defaults to the current supported year).",
    )
    parser.add_argument("--week", type=int, choices=range(1, 19))
    parser.add_argument("--all-views", action="store_true", help="Also prewarm reference tabs")
    args = parser.parse_args()
    season = args.season if args.season is not None else datetime.now().year
    if season not in supported_seasons:
        parser.error(
            f"current year {season} is not supported; choose one of "
            f"{', '.join(map(str, supported_seasons))} with --season"
        )
    cache = SnapshotCache(snapshot_directory(), start_worker=False)
    failed = False
    try:
        try:
            schedule = cache.refresh(*view_loader("schedule", season))
            print(f"schedule: season {season}, oldest source {schedule.oldest_at:.0f}")
            for warning in schedule.warnings:
                print(f"Warning: {warning}", file=sys.stderr)
            failed |= bool(schedule.warnings)
        except Exception as exc:
            print(f"schedule: ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
            failed = True
            schedule = None

        week = args.week
        if week is None and schedule is not None:
            try:
                week = current_week(pl.DataFrame(schedule.payload))
            except Exception as exc:
                print(f"schedule: ERROR selecting current week: {exc}", file=sys.stderr)
                return 1
        if week is None:
            return 1

        kinds = ["board", "teams", "special", "nflverse", "ngs", "bracket"] if args.all_views else ["board"]
        for kind in kinds:
            try:
                snapshot = cache.refresh(*view_loader(kind, season, week))
            except Exception as exc:
                print(f"{kind}: ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
                failed = True
                continue
            week_label = "" if kind == "bracket" else f", week {week}"
            print(f"{kind}: season {season}{week_label}, oldest source {snapshot.oldest_at:.0f}")
            for warning in snapshot.warnings:
                print(f"Warning: {warning}", file=sys.stderr)
            failed |= bool(snapshot.warnings)
        return int(failed)
    finally:
        cache.close()


if __name__ == "__main__":
    raise SystemExit(main())
