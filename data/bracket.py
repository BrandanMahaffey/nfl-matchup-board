"""Current regular-season playoff seeding from ESPN standings."""
from __future__ import annotations

from typing import Any

from data.io import DataLoadError, load_json
from data.teamref import canonical, division

_URL = "https://site.api.espn.com/apis/v2/sports/football/nfl/standings?season={}&type=0&level=3"
_CONFERENCES = {"AFC", "NFC"}
_DIVISIONS = {"AFC East", "AFC North", "AFC South", "AFC West", "NFC East", "NFC North", "NFC South", "NFC West"}


def _fail(message: str) -> DataLoadError:
    return DataLoadError(f"Invalid ESPN bracket standings: {message}")


def _integer(value: Any, label: str) -> int:
    if isinstance(value, bool):
        raise _fail(f"{label} is not an integer")
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise _fail(f"{label} is not an integer") from exc
    if isinstance(value, float) and value != parsed:
        raise _fail(f"{label} is not an integer")
    if isinstance(value, str) and str(parsed) != value.strip():
        raise _fail(f"{label} is not an integer")
    return parsed


def _value(stats: list[Any], name: str, label: str) -> int:
    for stat in stats:
        if isinstance(stat, dict) and stat.get("name") == name:
            return _integer(stat.get("value"), label)
    raise _fail(f"missing {name} for {label}")


def _season(value: Any) -> int | None:
    if isinstance(value, dict):
        value = value.get("year", value.get("value"))
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _walk(node: dict[str, Any], season: int, conference: str | None, rows: list[dict[str, Any]]) -> None:
    current_conf = conference
    marker = node.get("abbreviation")
    name = node.get("name")
    if (isinstance(marker, str) and marker.strip().upper() in _CONFERENCES) or (
        isinstance(name, str) and name.strip().upper() in _CONFERENCES
    ):
        current_conf = marker.strip().upper() if isinstance(marker, str) and marker.strip().upper() in _CONFERENCES else name.strip().upper()
    standings = node.get("standings")
    if standings is not None:
        if not isinstance(standings, dict):
            raise _fail("standings is malformed")
        if _season(standings.get("season")) != season:
            raise _fail("standings season does not match requested season")
        season_type = standings.get("seasonType")
        type_id = season_type.get("id") if isinstance(season_type, dict) else season_type
        if str(type_id) != "2":
            raise _fail("standings are not regular season")
        entries = standings.get("entries")
        if not isinstance(entries, list):
            raise _fail("standings entries are missing")
        if current_conf not in _CONFERENCES:
            raise _fail("standings conference is unknown")
        division_name = name if isinstance(name, str) and name in _DIVISIONS else None
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("team"), dict):
                raise _fail("team entry is malformed")
            raw_team = entry["team"].get("abbreviation")
            if not isinstance(raw_team, str):
                raise _fail("team abbreviation is malformed")
            team = canonical(raw_team)
            team_division = division(team)
            if not team or team_division not in _DIVISIONS or not team_division.startswith(current_conf + " "):
                raise _fail(f"unknown team {team!r}")
            if division_name is not None and team_division != division_name:
                raise _fail(f"team {team} is in the wrong division")
            stats = entry.get("stats")
            if not isinstance(stats, list):
                raise _fail(f"stats missing for {team}")
            seed = _value(stats, "playoffSeed", team)
            wins = _value(stats, "wins", team)
            losses = _value(stats, "losses", team)
            ties = _value(stats, "ties", team)
            if seed < 1 or wins < 0 or losses < 0 or ties < 0:
                raise _fail(f"negative or invalid record for {team}")
            rows.append({"conference": current_conf, "seed": seed, "team": team,
                         "wins": wins, "losses": losses, "ties": ties})
    children = node.get("children", [])
    if children is not None:
        if not isinstance(children, list):
            raise _fail("children is malformed")
        for child in children:
            if not isinstance(child, dict):
                raise _fail("child is malformed")
            _walk(child, season, current_conf, rows)


def load_bracket(season: int) -> dict[str, Any]:
    """Return ESPN's published top-seven regular-season seeds for each conference."""
    requested = _integer(season, "requested season")
    payload = load_json(_URL.format(requested))
    if not isinstance(payload, dict):
        raise _fail("root payload is malformed")
    rows: list[dict[str, Any]] = []
    _walk(payload, requested, None, rows)
    if len(rows) != 32:
        raise _fail(f"expected 32 teams, got {len(rows)}")
    teams = [row["team"] for row in rows]
    if len(set(teams)) != 32:
        raise _fail("duplicate teams")
    result: dict[str, list[dict[str, Any]]] = {"AFC": [], "NFC": []}
    for conf in result:
        conf_rows = [row for row in rows if row["conference"] == conf]
        seeds = [row["seed"] for row in conf_rows]
        if sorted(seeds) != list(range(1, 17)):
            raise _fail(f"{conf} seeds are missing or duplicated")
        conf_divisions = [division(row["team"]) for row in conf_rows]
        if any(conf_divisions.count(f"{conf} {d}") != 4 for d in ("East", "North", "South", "West")):
            raise _fail(f"{conf} divisions do not contain four teams")
        leaders = [row for row in conf_rows if row["seed"] <= 4]
        if {division(row["team"]) for row in leaders} != {f"{conf} {d}" for d in ("East", "North", "South", "West")}:
            raise _fail(f"{conf} top four are not division leaders")
        for row in sorted(conf_rows, key=lambda item: item["seed"])[:7]:
            result[conf].append({key: row[key] for key in ("seed", "team", "wins", "losses", "ties")})
    return {"season": requested, "conferences": result}
