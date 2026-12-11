"""HTTP loading utilities for nflverse CSVs and parquet."""

from __future__ import annotations

import io
import json
import time
from threading import Lock
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx
import polars as pl
import streamlit as st


class DataLoadError(RuntimeError):
    """A public data source could not be fetched."""


@dataclass
class SourceSnapshotStatus:
    """Mutable metadata collected while loading one source snapshot."""

    oldest_at: float
    warnings: list[str] = field(default_factory=list)
    _loads: dict[tuple[str, str], tuple[bool, object]] = field(default_factory=dict, repr=False)


_ACTIVE_SNAPSHOT: ContextVar[SourceSnapshotStatus | None] = ContextVar(
    "active_source_snapshot", default=None
)
_SNAPSHOT_STATUS_LOCK = Lock()


@contextmanager
def source_snapshot():
    """Collect source freshness and failures for one uncached loading pass."""
    status = SourceSnapshotStatus(oldest_at=time.time())
    token = _ACTIVE_SNAPSHOT.set(status)
    try:
        yield status
    finally:
        _ACTIVE_SNAPSHOT.reset(token)


def _record_source_request(timestamp: float | None = None) -> None:
    """Record the time immediately before a real source request, if active."""
    status = _ACTIVE_SNAPSHOT.get()
    if status is not None:
        request_at = time.time() if timestamp is None else timestamp
        with _SNAPSHOT_STATUS_LOCK:
            status.oldest_at = min(status.oldest_at, request_at)




def _record_source_warning(message: str) -> None:
    """Store a source warning without touching Streamlit worker state."""
    status = _ACTIVE_SNAPSHOT.get()
    if status is not None:
        with _SNAPSHOT_STATUS_LOCK:
            status.warnings.append(message)
    else:
        st.warning(message)


def _source(url: str) -> str:
    parsed = urlsplit(url)
    return f"{parsed.netloc}{parsed.path}" or parsed.netloc or "public data source"


def _fetch(url: str) -> bytes:
    _record_source_request()
    try:
        response = httpx.get(url, follow_redirects=True, timeout=90.0)
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        response = exc.response
        _record_source_warning(
            f"Unable to load public source {_source(url)} "
            f"(HTTP status {response.status_code})."
        )
        raise DataLoadError(
            f"Failed to load public source {_source(url)}: HTTP {response.status_code}"
        ) from exc
    except httpx.RequestError as exc:
        _record_source_warning(
            f"Unable to load public source {_source(url)} "
            f"(request error: {type(exc).__name__})."
        )
        raise DataLoadError(
            f"Failed to load public source {_source(url)}: {type(exc).__name__}"
        ) from exc
    return response.content


def _load_json(url: str):
    try:
        return json.loads(_fetch(url))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        _record_source_warning(f"Unable to load public source {_source(url)} (invalid JSON data).")
        raise DataLoadError(
            f"Failed to load public source {_source(url)}: invalid JSON data"
        ) from exc


@st.cache_data(ttl=3600, max_entries=32, show_spinner=False)
def _cached_load_json(url: str):
    return _load_json(url)


def load_json(url: str):
    """Load JSON through the shared source snapshot and Streamlit caches."""
    status = _ACTIVE_SNAPSHOT.get()
    if status is None:
        return _cached_load_json(url)
    key = ("json", url)
    cached = status._loads.get(key)
    if cached is not None:
        ok, value = cached
        if ok:
            return value
        raise value  # type: ignore[misc]
    try:
        value = _load_json(url)
    except DataLoadError as exc:
        status._loads[key] = (False, exc)
        raise
    status._loads[key] = (True, value)
    return value


load_json.clear = _cached_load_json.clear


def _load_csv(url: str) -> pl.DataFrame:
    try:
        return pl.read_csv(io.BytesIO(_fetch(url)), try_parse_dates=True)
    except pl.exceptions.PolarsError as exc:
        _record_source_warning(f"Unable to load public source {_source(url)} (invalid CSV data).")
        raise DataLoadError(
            f"Failed to load public source {_source(url)}: invalid CSV data"
        ) from exc


@st.cache_data(ttl=3600, max_entries=32, show_spinner=False)
def _cached_load_csv(url: str) -> pl.DataFrame:
    return _load_csv(url)


def load_csv(url: str) -> pl.DataFrame:
    """Load a CSV (plain or gzip) from ``url`` into a Polars DataFrame."""
    status = _ACTIVE_SNAPSHOT.get()
    if status is None:
        return _cached_load_csv(url)
    key = ("csv", url)
    cached = status._loads.get(key)
    if cached is not None:
        ok, value = cached
        if ok:
            return value  # type: ignore[return-value]
        raise value  # type: ignore[misc]
    try:
        value = _load_csv(url)
    except DataLoadError as exc:
        status._loads[key] = (False, exc)
        raise
    status._loads[key] = (True, value)
    return value


load_csv.clear = _cached_load_csv.clear


def _load_parquet(url: str) -> pl.DataFrame:
    try:
        return pl.read_parquet(io.BytesIO(_fetch(url)))
    except pl.exceptions.PolarsError as exc:
        _record_source_warning(
            f"Unable to load public source {_source(url)} (invalid Parquet data)."
        )
        raise DataLoadError(
            f"Failed to load public source {_source(url)}: invalid Parquet data"
        ) from exc


@st.cache_data(ttl=3600, max_entries=16, show_spinner=False)
def _cached_load_parquet(url: str) -> pl.DataFrame:
    return _load_parquet(url)


def load_parquet(url: str) -> pl.DataFrame:
    """Load a parquet file from ``url`` into a Polars DataFrame."""
    status = _ACTIVE_SNAPSHOT.get()
    if status is None:
        return _cached_load_parquet(url)
    key = ("parquet", url)
    cached = status._loads.get(key)
    if cached is not None:
        ok, value = cached
        if ok:
            return value  # type: ignore[return-value]
        raise value  # type: ignore[misc]
    try:
        value = _load_parquet(url)
    except DataLoadError as exc:
        status._loads[key] = (False, exc)
        raise
    status._loads[key] = (True, value)
    return value


load_parquet.clear = _cached_load_parquet.clear
