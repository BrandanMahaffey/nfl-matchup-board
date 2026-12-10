import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
