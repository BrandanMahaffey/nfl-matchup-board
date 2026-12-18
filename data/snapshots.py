"""Small JSON snapshots; provider work never runs in the Streamlit request thread."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
import json
import logging
import math
import os
from pathlib import Path
import tempfile
import threading
import time
from typing import Callable, Any
import weakref

from data.io import source_snapshot

MAX_AGE = 3600
REFRESH_AGE = 2700
RETRY_DELAY = 60
SCHEMA = 1
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Snapshot:
    payload: Any
    oldest_at: float
    warnings: tuple[str, ...] = ()

    def fresh(self, now: float) -> bool:
        age = now - self.oldest_at
        return math.isfinite(age) and 0 <= age < MAX_AGE



@dataclass
class _Entry:
    loader: Callable
    snapshot: Snapshot | None
    last_used: float
    next_try: float = 0
    refreshing: bool = False
    error: str | None = None


class SnapshotCache:
    """One coordinator per process, three workers, one in-flight refresh per key.

    Recently requested views and views selected by maintenance are refreshed.
    Persisted snapshots survive local restarts; expired data is never returned,
    even during a provider outage.
    """

    def __init__(self, directory: Path, *, clock=time.time, start_worker=True,
                 maintain: Callable[[SnapshotCache], None] | None = None):
        self.directory = Path(directory)
        self.clock = clock
        self._maintain = maintain
        self._next_maintenance = 0
        self._entries: dict[str, _Entry] = {}
        self._condition = threading.Condition()
        self._closed = False
        self._pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="nfl-refresh")
        self._thread = None
        if start_worker:
            self._thread = threading.Thread(
                target=SnapshotCache._run,
                args=(weakref.ref(self),),
                name="nfl-snapshots",
                daemon=True,
            )
            self._thread.start()

    def __del__(self):
        try:
            self._close(wait=False)
        except Exception:
            pass

    def _path(self, key: str) -> Path:
        return self.directory / f"{sha256(key.encode()).hexdigest()}.json"

    def _read(self, key: str) -> Snapshot | None:
        try:
            raw = json.loads(self._path(key).read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw["schema"] != SCHEMA or raw["key"] != key:
                return None
            warnings = raw["warnings"]
            if not isinstance(warnings, (list, tuple)) or not all(
                isinstance(warning, str) for warning in warnings
            ):
                return None
            oldest_at = float(raw["oldest_at"])
            if not math.isfinite(oldest_at):
                return None
            return Snapshot(raw["payload"], oldest_at, tuple(warnings))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            _LOG.warning("Ignoring unreadable snapshot for %s", key, exc_info=True)
            return None

    def _write(self, key: str, snapshot: Snapshot) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        def encode(value):
            if isinstance(value, (date, datetime)):
                return value.isoformat()
            raise TypeError(f"Cannot snapshot {type(value).__name__}")
        raw = json.dumps({"schema": SCHEMA, "key": key, "payload": snapshot.payload,
                          "oldest_at": snapshot.oldest_at, "warnings": snapshot.warnings}, default=encode)
        name = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory,
                                             suffix=".tmp", delete=False) as handle:
                name = handle.name
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, self._path(key))
        finally:
            if name and os.path.exists(name):
                os.unlink(name)

    def request(self, key: str, loader: Callable) -> tuple[Snapshot | None, str | None]:
        """Return immediately with a fresh snapshot or a pending/error state."""
        now = self.clock()
        with self._condition:
            entry = self._entries.get(key)
            if entry is None:
                snapshot = self._read(key)
                next_try = (
                    snapshot.oldest_at + REFRESH_AGE
                    if snapshot and snapshot.oldest_at <= now
                    else 0
                )
                entry = _Entry(loader, snapshot, now, next_try)
                self._entries[key] = entry
            else:
                entry.loader = loader
            entry.last_used = now
            self._condition.notify_all()
            snapshot = entry.snapshot
            return (snapshot if snapshot and snapshot.fresh(now) else None), entry.error

    def refresh(self, key: str, loader: Callable) -> Snapshot:
        """Synchronous prewarming entry point for an external scheduled job."""
        with source_snapshot() as status:
            payload = loader()
        snapshot = Snapshot(payload, status.oldest_at, tuple(dict.fromkeys(status.warnings)))
        if not snapshot.fresh(self.clock()):
            raise RuntimeError("Refresh exceeded the one-hour freshness limit")
        try:
            self._write(key, snapshot)
        except OSError as exc:
            _LOG.warning("Snapshot persistence failed for %s", key, exc_info=True)
            snapshot = Snapshot(payload, status.oldest_at,
                                (*snapshot.warnings, f"Disk snapshot unavailable: {type(exc).__name__}"))
        with self._condition:
            entry = self._entries.setdefault(key, _Entry(loader, None, self.clock()))
            entry.snapshot = snapshot
            entry.error = None
            entry.next_try = min(snapshot.oldest_at + REFRESH_AGE,
                                 self.clock() + RETRY_DELAY if snapshot.warnings else float("inf"))
            self._condition.notify_all()
        return snapshot

    def _refresh_job(self, key: str, loader: Callable) -> None:
        try:
            self.refresh(key, loader)
        except Exception as exc:
            # A failed background task must not kill the coordinator. Surface it
            # to the UI; do not relabel the previous payload with a new timestamp.
            _LOG.exception("Snapshot refresh failed for %s", key)
            with self._condition:
                entry = self._entries.get(key)
                if entry is not None:
                    entry.error = f"{type(exc).__name__}: {exc}"
                    entry.next_try = self.clock() + RETRY_DELAY
        finally:
            with self._condition:
                entry = self._entries.get(key)
                if entry is not None:
                    entry.refreshing = False
                self._condition.notify_all()

    @staticmethod
    def _run_once(reference) -> bool:
        cache = reference()
        if cache is None:
            return False
        with cache._condition:
            if cache._closed:
                return False
        now = cache.clock()
        if cache._maintain is not None and cache._next_maintenance <= now:
            cache._next_maintenance = now + RETRY_DELAY
            try:
                cache._maintain(cache)
            except Exception:
                # Schedule/schema failures must not stop existing feed refreshes.
                _LOG.exception("Background view selection failed")
        with cache._condition:
            if cache._closed:
                return False
            now = cache.clock()
            slots = 3 - sum(entry.refreshing for entry in cache._entries.values())
            due = sorted(
                (
                    (key, entry)
                    for key, entry in cache._entries.items()
                    if not entry.refreshing
                    and entry.next_try <= now
                    and now - entry.last_used < MAX_AGE
                ),
                key=lambda item: item[1].next_try,
            )
            for key, entry in due[:max(0, slots)]:
                entry.refreshing = True
                try:
                    cache._pool.submit(cache._refresh_job, key, entry.loader)
                except RuntimeError:
                    entry.refreshing = False
                    if cache._closed:
                        return False
                    raise
            cache._condition.wait(timeout=1)
            return not cache._closed

    @staticmethod
    def _run(reference) -> None:
        while SnapshotCache._run_once(reference):
            pass

    def _close(self, *, wait: bool) -> None:
        with self._condition:
            if self._closed:
                thread = self._thread
                pool = self._pool
            else:
                self._closed = True
                self._condition.notify_all()
                thread = self._thread
                pool = self._pool
        if wait and thread and thread is not threading.current_thread():
            thread.join()
        pool.shutdown(wait=wait, cancel_futures=not wait)

    def close(self) -> None:
        self._close(wait=True)
