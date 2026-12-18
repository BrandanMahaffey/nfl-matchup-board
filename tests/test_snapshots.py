from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from data.board_cache import DEFAULT_SEASON, WARM_VIEWS, _warm_current_views, view_loader, warm_views
from data.snapshots import MAX_AGE, REFRESH_AGE, Snapshot, SnapshotCache


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.now = [time.time()]
        self.cache = SnapshotCache(Path(self.directory.name), clock=lambda: self.now[0], start_worker=False)
        self.status = SimpleNamespace(oldest_at=self.now[0], warnings=[])
        self.context = patch("data.snapshots.source_snapshot")
        self.source = self.context.start()
        self.source.return_value.__enter__.return_value = self.status

    def tearDown(self):
        self.cache.close()
        self.context.stop()
        self.directory.cleanup()

    def test_restart_reads_fresh_snapshot_without_fetching(self):
        self.cache.refresh("board", lambda: {"games": ["SF at SEA"]})
        restarted = SnapshotCache(Path(self.directory.name), clock=lambda: self.now[0], start_worker=False)
        try:
            snapshot, error = restarted.request("board", lambda: self.fail("must not fetch in UI"))
            self.assertEqual(snapshot.payload, {"games": ["SF at SEA"]})
            self.assertIsNone(error)
        finally:
            restarted.close()

    def test_one_hour_boundary_and_future_timestamps_are_rejected(self):
        self.cache.refresh("board", lambda: [1])
        self.now[0] += MAX_AGE - 1
        self.assertEqual(self.cache.request("board", list)[0].payload, [1])
        self.now[0] += 1
        self.assertIsNone(self.cache.request("board", list)[0])
        self.assertFalse(Snapshot([], self.now[0] + 1).fresh(self.now[0]))

    def test_future_persisted_snapshot_is_pending_and_due_immediately(self):
        self.cache._path("board").parent.mkdir(parents=True, exist_ok=True)
        self.cache._path("board").write_text(json.dumps({
            "schema": 1,
            "key": "board",
            "payload": ["future"],
            "oldest_at": self.now[0] + 1,
            "warnings": [],
        }))
        self.assertEqual(self.cache.request("board", list), (None, None))
        self.assertEqual(self.cache._entries["board"].next_try, 0)

    def test_close_is_idempotent(self):
        self.cache.close()
        self.cache.close()

    def test_refresh_failure_does_not_extend_age_or_replace_last_good_file(self):
        first = self.cache.refresh("board", lambda: ["good"])
        original = self.cache._path("board").read_bytes()
        self.now[0] += REFRESH_AGE
        def unavailable():
            raise RuntimeError("provider unavailable")
        self.cache._refresh_job("board", unavailable)
        snapshot, error = self.cache.request("board", list)
        self.assertEqual(snapshot, first)
        self.assertIn("provider unavailable", error)
        self.assertEqual(self.cache._path("board").read_bytes(), original)
        self.now[0] = first.oldest_at + MAX_AGE
        self.assertIsNone(self.cache.request("board", list)[0])

    def test_source_age_and_optional_failures_survive_persistence(self):
        self.status.oldest_at -= 300
        self.status.warnings = ["Injuries unavailable", "Injuries unavailable"]
        snapshot = self.cache.refresh("board", lambda: {"injuries": []})
        self.assertEqual(snapshot.oldest_at, self.status.oldest_at)
        raw = json.loads(self.cache._path("board").read_text())
        self.assertEqual(raw["warnings"], ["Injuries unavailable"])
        self.now[0] = self.status.oldest_at + MAX_AGE
        self.assertIsNone(self.cache.request("board", list)[0])

    def test_corrupt_snapshot_is_pending_not_a_crash(self):
        self.cache._path("board").write_text("not json")
        self.assertEqual(self.cache.request("board", list), (None, None))

    def test_disk_failure_keeps_fresh_memory_and_reports_persistence_failure(self):
        with patch.object(self.cache, "_write", side_effect=PermissionError("readonly")):
            self.cache.refresh("board", lambda: ["fresh"])
        snapshot, _ = self.cache.request("board", list)
        self.assertEqual(snapshot.payload, ["fresh"])
        self.assertIn("Disk snapshot unavailable", snapshot.warnings[0])

    def test_background_refresh_is_single_flight_and_old_snapshot_does_not_block(self):
        self.cache.refresh("board", lambda: ["old"])
        self.now[0] += REFRESH_AGE
        started, release = threading.Event(), threading.Event()
        calls = []
        def slow_provider():
            calls.append(1)
            started.set()
            if not release.wait(3):
                raise RuntimeError("test did not release provider")
            return ["new"]
        worker = SnapshotCache(Path(self.directory.name), clock=lambda: self.now[0])
        try:
            self.assertEqual(worker.request("board", slow_provider)[0].payload, ["old"])
            self.assertTrue(started.wait(3))
            for _ in range(10):
                self.assertEqual(worker.request("board", slow_provider)[0].payload, ["old"])
            self.assertEqual(len(calls), 1)
            self.status.oldest_at = self.now[0]
            release.set()
            with worker._condition:
                self.assertTrue(worker._condition.wait_for(
                    lambda: worker._entries["board"].snapshot.payload == ["new"], timeout=3))
            self.assertEqual(worker.request("board", slow_provider)[0].payload, ["new"])
        finally:
            release.set()
            worker.close()

    def test_all_tab_data_warms_before_the_first_reference_visit(self):
        release = threading.Event()
        payloads = {kind: {"feed": kind, "teams": ["SF", "LA"]} for kind in WARM_VIEWS}

        def loader(kind, season, week):
            def load():
                if not release.wait(3):
                    raise RuntimeError("test did not release provider")
                return payloads[kind]
            return f"v1/{kind}/{season}/{week}", load

        worker = SnapshotCache(Path(self.directory.name), clock=lambda: self.now[0])
        try:
            with patch("data.board_cache.view_loader", side_effect=loader):
                self.assertEqual(warm_views(worker, 2026, 14).status, "warming")
                release.set()
                with worker._condition:
                    self.assertTrue(worker._condition.wait_for(
                        lambda: len(worker._entries) == len(payloads)
                        and all(entry.snapshot is not None for entry in worker._entries.values()),
                        timeout=3,
                    ))
                self.assertEqual(warm_views(worker, 2026, 14).status, "ready")
            restarted = SnapshotCache(Path(self.directory.name), clock=lambda: self.now[0], start_worker=False)
            try:
                ngs, error = restarted.request("v1/ngs/2026/14", lambda: self.fail("visitor must not fetch"))
                self.assertEqual(ngs.payload, {"feed": "ngs", "teams": ["SF", "LA"]})
                self.assertIsNone(error)
            finally:
                restarted.close()
        finally:
            release.set()
            worker.close()

    def test_warm_readiness_rejects_expired_views_and_recovers_after_failure(self):
        def loader(kind, season, week):
            return f"{kind}/{season}/{week}", lambda: {"feed": kind}

        with patch("data.board_cache.view_loader", side_effect=loader):
            for kind in WARM_VIEWS:
                self.cache.refresh(*loader(kind, 2026, 14))
            self.assertEqual(warm_views(self.cache, 2026, 14).status, "ready")
            self.now[0] += MAX_AGE
            self.status.oldest_at = self.now[0]
            for kind in WARM_VIEWS:
                if kind != "ngs":
                    self.cache.refresh(*loader(kind, 2026, 14))
            self.assertEqual(warm_views(self.cache, 2026, 14).status, "warming")

            def unavailable():
                raise RuntimeError("NGS provider unavailable")

            self.cache._refresh_job("ngs/2026/14", unavailable)
            state = warm_views(self.cache, 2026, 14)
            self.assertEqual(state.status, "error")
            self.assertEqual(state.failed, ("ngs",))
            self.assertIsNone(self.cache.request("ngs/2026/14", dict)[0])
            self.cache.refresh(*loader("ngs", 2026, 14))
            self.assertEqual(warm_views(self.cache, 2026, 14).status, "ready")



class UnattendedWarmTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.now = time.time()
        self.revision = 0
        self.fail_board = False
        today = date.today()
        self.schedule = [
            {"game_type": "REG", "week": 15, "gameday": today.isoformat(), "home_score": None},
            {"game_type": "REG", "week": 16, "gameday": (today + timedelta(days=7)).isoformat(), "home_score": None},
        ]
        self.status = SimpleNamespace(oldest_at=self.now, warnings=[])
        self.source = patch("data.snapshots.source_snapshot")
        self.source.start().return_value.__enter__.return_value = self.status
        self.addCleanup(self.source.stop)
        self.loaders = patch("data.board_cache.view_loader", side_effect=self.loader)
        self.loaders.start()
        self.addCleanup(self.loaders.stop)
        self.cache = SnapshotCache(
            Path(self.directory.name), clock=lambda: self.now, maintain=_warm_current_views
        )
        self.addCleanup(self.cache.close)
        self.wait_for(lambda: self.ready("schedule"))
        self.advance(60)
        self.wait_for(lambda: all(self.ready(kind, 15) for kind in WARM_VIEWS))

    def loader(self, kind, season, week=0):
        key, _ = view_loader(kind, season, week)

        def load():
            if kind == "schedule":
                return [dict(row) for row in self.schedule]
            if kind == "board" and self.fail_board:
                raise RuntimeError("board feed unavailable")
            return {"feed": kind, "week": week, "revision": self.revision}

        return key, load

    def ready(self, kind, week=0):
        key, _ = view_loader(kind, DEFAULT_SEASON, week)
        entry = self.cache._entries.get(key)
        return (
            entry is not None and entry.snapshot is not None
            and entry.snapshot.oldest_at == self.now and not entry.refreshing
        )

    def all_ready(self, week):
        return self.ready("schedule") and all(self.ready(kind, week) for kind in WARM_VIEWS)

    def wait_for(self, predicate):
        with self.cache._condition:
            self.assertTrue(self.cache._condition.wait_for(predicate, timeout=3))

    def advance(self, seconds):
        with self.cache._condition:
            self.now += seconds
            self.status.oldest_at = self.now
            self.revision += 1
            self.cache._condition.notify_all()

    def test_current_week_refreshes_for_hours_without_any_browser_requests(self):
        # Advance four refresh cycles without request() or warm_views() calls.
        for _ in range(4):
            self.advance(REFRESH_AGE)
            self.wait_for(lambda: self.all_ready(15))
        key, _ = view_loader("board", DEFAULT_SEASON, 15)
        snapshot, error = self.cache.request(key, lambda: self.fail("visitor must not fetch"))
        self.assertIsNone(error)
        self.assertEqual(snapshot.payload["revision"], self.revision)
        self.assertTrue(snapshot.fresh(self.now))

    def test_next_week_warms_without_a_visitor_and_failed_refresh_recovers(self):
        self.schedule[0]["home_score"] = 24
        self.advance(REFRESH_AGE)
        self.wait_for(lambda: self.ready("schedule"))
        self.advance(60)
        # Schedule and bracket are season-wide; only weekly views need rebuilding.
        self.wait_for(lambda: all(self.ready(kind, 16) for kind in WARM_VIEWS if kind != "bracket"))
        key, _ = view_loader("board", DEFAULT_SEASON, 16)
        self.fail_board = True
        self.advance(REFRESH_AGE)
        self.wait_for(lambda: self.cache._entries[key].error is not None)
        with self.cache._condition:
            snapshot = self.cache._entries[key].snapshot
            self.assertTrue(snapshot.fresh(self.now))
        self.fail_board = False
        self.advance(60)
        self.wait_for(lambda: self.ready("board", 16))
        snapshot, error = self.cache.request(key, lambda: self.fail("visitor must not fetch"))
        self.assertIsNone(error)
        self.assertEqual(snapshot.payload, {"feed": "board", "week": 16, "revision": self.revision})


if __name__ == "__main__":
    unittest.main()
