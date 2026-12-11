from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from data.board_cache import view_loader
from data.snapshots import Snapshot, SnapshotCache

_GAME = {"season": 2026, "week": 9, "game_type": "REG", "game_id": "2026_09_SEA_SF",
         "gameday": "2026-11-08", "gametime": "16:25", "home_team": "SF", "away_team": "SEA",
         "home_score": None, "away_score": None}

_TEAM = {
    "Team": "SF",
    "nfelo": 1510,
    "Pts vs avg": 10,
    "Off EPA/g": 0.4,
    "Def EPA/g": -0.2,
    "PF/g": 24,
    "PA/g": 17,
    "TO": 2,
    "CPOE": 1.2,
    "Games": 8,
}


class CacheInterfaceTests(unittest.TestCase):
    def setUp(self):
        import app
        self.directory = tempfile.TemporaryDirectory()
        self.cache = SnapshotCache(Path(self.directory.name), start_worker=False)
        self.patch = patch.object(app, "snapshot_cache", return_value=self.cache)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.cache.close()
        self.directory.cleanup()

    def snapshot(self, kind, payload, *, age=0):
        key, _ = view_loader(kind, 2026, 0 if kind == "schedule" else 9)
        self.cache._write(key, Snapshot(payload, time.time() - age))

    def run_app(self):
        app = AppTest.from_string("from app import main\nmain()")
        app.query_params.update({"season": "2026", "week": "9"})
        return app.run()

    def test_cold_start_renders_header_and_pending_status_without_network(self):
        app = self.run_app()
        self.assertFalse(app.exception)
        self.assertIn("Preparing schedule data", app.info[0].value)
        self.assertTrue(any("NFL Matchup Board" in item.value for item in app.markdown))
        self.assertEqual(len(app.selectbox), 2)

    def test_warm_start_shows_board_without_loading_unvisited_reference_views(self):
        self.snapshot("schedule", [_GAME])
        self.snapshot("board", {"cards": [_GAME], "adj_epa": []})
        app = self.run_app()
        self.assertFalse(app.exception)
        self.assertEqual([tab.label for tab in app.tabs][-2:], ["Injury report", "The Bracket"])
        self.assertEqual(set(self.cache._entries), {view_loader("schedule", 2026)[0],
                                                   view_loader("board", 2026, 9)[0]})
        board = next(item.proto.body for item in app.get("html") if 'class="matchup-board"' in item.proto.body)
        self.assertIn("SEA @ SF", board)
        self.assertIn("game=2026_09_SEA_SF", board)
        self.assertFalse(any("oldest source" in item.value or "49ers opponent:" in item.value for item in app.caption))

    def test_selected_reference_tab_loads_only_after_navigation(self):
        self.snapshot("schedule", [_GAME])
        self.snapshot("board", {"cards": [_GAME], "adj_epa": []})
        self.snapshot("teams", {"rows": [_TEAM], "coverage": [1, 8]})
        app = self.run_app()
        self.assertEqual(set(self.cache._entries), {view_loader("schedule", 2026)[0],
                                                   view_loader("board", 2026, 9)[0]})

        app.session_state["hub_tabs"] = "Power ratings"
        app.run()
        self.assertFalse(app.exception)
        self.assertIn("SF", str(app.dataframe[0].value))
        self.assertIn(view_loader("teams", 2026, 9)[0], self.cache._entries)

    def test_bracket_standings_ignore_week_and_do_not_require_board_data(self):
        self.snapshot("schedule", [_GAME, {**_GAME, "week": 10}])
        field = {
            "season": 2026,
            "conferences": {
                "NFC": [
                    {"seed": seed, "team": team, "wins": 12 - seed, "losses": seed, "ties": 0}
                    for seed, team in enumerate(["SF", "CHI", "NYG", "CAR", "DET", "MIN", "GB"], 1)
                ],
                "AFC": [
                    {"seed": seed, "team": team, "wins": 12 - seed, "losses": seed, "ties": 0}
                    for seed, team in enumerate(["BUF", "DEN", "JAX", "PIT", "KC", "CIN", "NE"], 1)
                ],
            },
        }
        key, _ = view_loader("bracket", 2026)
        self.cache._write(key, Snapshot(field, time.time()))
        app = AppTest.from_string("from app import main\nmain()")
        app.session_state["hub_tabs"] = "The Bracket"
        app.query_params.update({"season": "2026", "week": "9"})
        app.run()
        self.assertFalse(app.exception)
        self.assertTrue(any("San Francisco" in item.proto.body for item in app.get("html")))
        app.selectbox[2].select(10).run()
        self.assertFalse(app.exception)
        self.assertEqual(set(self.cache._entries), {view_loader("schedule", 2026)[0], key})
        self.assertTrue(any("Buffalo" in item.proto.body for item in app.get("html")))

    def test_expired_board_is_not_presented_while_refresh_is_pending(self):
        self.snapshot("schedule", [_GAME])
        self.snapshot("board", {"cards": [_GAME], "adj_epa": []}, age=3601)
        app = self.run_app()
        self.assertFalse(app.exception)
        self.assertIn("Preparing board data", app.info[-1].value)
        self.assertFalse(any('class="matchup-board"' in item.proto.body for item in app.get("html")))

    def test_manual_query_params_select_season_week_and_game(self):
        self.snapshot("schedule", [_GAME])
        self.snapshot("board", {"cards": [_GAME], "adj_epa": []})
        app = AppTest.from_string("from app import main\nmain()")
        app.query_params.update({"season": "2026", "week": "9", "game": _GAME["game_id"]})
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(app.query_params["season"], ["2026"])
        self.assertEqual(app.query_params["week"], ["9"])
        self.assertEqual(app.query_params["game"], [_GAME["game_id"]])
        self.assertTrue(any("SEA" in item.value and "SF" in item.value for item in app.markdown))

if __name__ == "__main__":
    unittest.main()
