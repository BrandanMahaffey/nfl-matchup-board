"""Local opponent media selection for the San Francisco 49ers.

The module deliberately does not download or synthesize artwork.  A small TOML
manifest points at files that a user has placed in ``assets/opponents``.  The
public renderer is safe to call on an empty manifest, a bye week, or a stale
schedule row.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Any, Iterable, Mapping
import tomllib

from data.teamref import canonical, team_name

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = REPO_ROOT / "assets" / "opponent-media.toml"
MEDIA_ROOT = REPO_ROOT / "assets" / "opponents"
MEDIA_MIME_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".mp4": "video/mp4", ".webm": "video/webm",
}
ALLOWED_EXTENSIONS = frozenset(MEDIA_MIME_TYPES)
# A short, silent loop should stay cheap to serve on a phone connection.
MAX_MEDIA_BYTES = 8 * 1024 * 1024

try:  # Streamlit is optional for resolver-only callers and unit tests.
    import streamlit as st
except ImportError:  # pragma: no cover - exercised only outside the app env
    st = None  # type: ignore[assignment]


@dataclass(frozen=True)
class OpponentMedia:
    """Resolved 49ers opponent and the local media status for that opponent."""

    opponent: str | None
    game: Mapping[str, Any] | None
    path: Path | None
    status: str


def _rows(games: Any) -> list[Mapping[str, Any]]:
    """Convert common dataframe/iterable schedule inputs to row mappings."""
    if games is None:
        return []
    if hasattr(games, "to_dicts"):
        return [row for row in games.to_dicts() if isinstance(row, Mapping)]
    if hasattr(games, "to_dict"):
        try:
            records = games.to_dict("records")
        except TypeError:
            records = None
        if records is not None:
            return [row for row in records if isinstance(row, Mapping)]
    if isinstance(games, Mapping):
        return [games]
    result: list[Mapping[str, Any]] = []
    try:
        iterator: Iterable[Any] = iter(games)
    except TypeError:
        return result
    for row in iterator:
        if isinstance(row, Mapping):
            result.append(row)
        elif hasattr(row, "_asdict"):
            value = row._asdict()
            if isinstance(value, Mapping):
                result.append(value)
    return result


def _value(row: Mapping[str, Any], key: str) -> Any:
    value = row.get(key)
    if value is not None:
        return value
    # A few schedule exports use upper-case field names.
    return row.get(key.upper())


def _same_season(value: Any, expected: int | str | None) -> bool:
    if expected is None or value is None:
        return True
    try:
        return int(value) == int(expected)
    except (TypeError, ValueError):
        return str(value).strip() == str(expected).strip()


def _same_week(value: Any, expected: int | str | None) -> bool:
    if expected is None or value is None:
        return True
    try:
        return int(value) == int(expected)
    except (TypeError, ValueError):
        return str(value).strip() == str(expected).strip()


def _canonical_team(value: Any) -> str:
    return canonical(str(value)) if value is not None else ""


def find_49ers_game(
    games: Any, season: int | str | None = None, week: int | str | None = None
) -> Mapping[str, Any] | None:
    """Return the first matching SF game, or ``None`` for a bye/no mapping.

    ``games`` may be a Polars dataframe, a pandas dataframe, one row mapping, or
    an iterable of schedule row mappings.  Missing season/week columns are
    accepted because callers often already pass a filtered week's rows.
    """
    for row in _rows(games):
        if not _same_season(_value(row, "season"), season):
            continue
        if not _same_week(_value(row, "week"), week):
            continue
        home = _canonical_team(_value(row, "home_team"))
        away = _canonical_team(_value(row, "away_team"))
        if (home == "SF") == (away == "SF"):
            continue
        return row
    return None


def resolve_opponent(
    games: Any, season: int | str | None = None, week: int | str | None = None
) -> str | None:
    """Resolve the canonical opponent abbreviation for the 49ers' game."""
    game = find_49ers_game(games, season, week)
    if game is None:
        return None
    home = _canonical_team(_value(game, "home_team"))
    away = _canonical_team(_value(game, "away_team"))
    opponent = away if home == "SF" else home
    # Unknown team strings are not silently turned into manifest paths.
    return opponent if opponent and team_name(opponent) != opponent else None


def load_manifest(path: Path = MANIFEST_PATH) -> dict[str, str]:
    """Load and normalize the editable opponent manifest."""
    with path.open("rb") as handle:
        raw = tomllib.load(handle)
    values = raw.get("opponents", raw.get("media", {}))
    if not isinstance(values, Mapping):
        return {}
    result: dict[str, str] = {}
    for key, value in values.items():
        if isinstance(value, str):
            result[canonical(str(key))] = value.strip()
    return result


def _safe_media_path(filename: str) -> Path | None:
    if not filename:
        return None
    candidate = (MEDIA_ROOT / filename).resolve()
    root = MEDIA_ROOT.resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    if candidate.suffix.lower() not in ALLOWED_EXTENSIONS:
        return None
    return candidate


def resolve_opponent_media(
    games: Any,
    season: int | str | None = None,
    week: int | str | None = None,
    *,
    manifest_path: Path = MANIFEST_PATH,
) -> OpponentMedia:
    """Resolve the game and validate its local manifest entry without rendering."""
    game = find_49ers_game(games, season, week)
    if game is None:
        return OpponentMedia(None, None, None, "49ers bye week — no opponent media")
    opponent = resolve_opponent([game])
    if opponent is None:
        return OpponentMedia(None, game, None, "Opponent is not mapped")
    try:
        manifest = load_manifest(manifest_path)
    except (OSError, tomllib.TOMLDecodeError):
        return OpponentMedia(opponent, game, None, "Media manifest unavailable")
    filename = manifest.get(opponent, "")
    if not filename:
        return OpponentMedia(opponent, game, None, "No media configured")
    path = _safe_media_path(filename)
    if path is None:
        return OpponentMedia(opponent, game, None, "Media path is invalid")
    if not path.is_file():
        return OpponentMedia(opponent, game, None, "Media file is missing")
    try:
        if path.stat().st_size > MAX_MEDIA_BYTES:
            return OpponentMedia(opponent, game, None, "Media file exceeds size limit")
    except OSError:
        return OpponentMedia(opponent, game, None, "Media file is unavailable")
    return OpponentMedia(opponent, game, path, "Media ready")


@lru_cache(maxsize=2)
def _media_markup(content: bytes, mime: str) -> str:
    """Cache the bounded media payload, not a fresh base64 copy every fragment run."""
    src = f"data:{escape(mime, quote=True)};base64,{base64.b64encode(content).decode('ascii')}"
    if mime.startswith("image/"):
        return f'<img src="{src}" alt="" aria-hidden="true">'
    return (
        f'<video src="{src}" autoplay muted loop playsinline '
        'disablepictureinpicture disableremoteplayback tabindex="-1" aria-hidden="true"></video>'
    )


def render_border_media(source: Path | bytes, mime: str) -> None:
    """Render decorative media without player controls, identically in preview and public views."""
    content = source.read_bytes() if isinstance(source, Path) else source
    with st.container(key="opponent_border", gap=None):
        st.html(_media_markup(content, mime))


def render_opponent_media(
    games: Any,
    season: int | str | None,
    week: int | str | None,
    *,
    manifest_path: Path = MANIFEST_PATH,
) -> OpponentMedia:
    """Render optional, silent decoration in the board's responsive side margin."""
    selection = resolve_opponent_media(games, season, week, manifest_path=manifest_path)
    if st is None or selection.path is None:
        return selection
    mime = MEDIA_MIME_TYPES[selection.path.suffix.lower()]
    render_border_media(selection.path, mime)
    return selection


__all__ = [
    "ALLOWED_EXTENSIONS",
    "MANIFEST_PATH",
    "MAX_MEDIA_BYTES",
    "MEDIA_ROOT",
    "MEDIA_MIME_TYPES",
    "OpponentMedia",
    "find_49ers_game",
    "load_manifest",
    "render_border_media",
    "render_opponent_media",
    "resolve_opponent",
    "resolve_opponent_media",
]
