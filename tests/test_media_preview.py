from __future__ import annotations

from pathlib import Path
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).parents[1] / "app.py"


class MediaPreviewRouteTests(unittest.TestCase):
    def test_preview_route_bypasses_board_provider_work(self):
        script = (
            "import runpy\n"
            f"runpy.run_path({str(APP_PATH)!r}, run_name='__main__')\n"
        )
        with patch("data.board_cache.snapshot_cache", side_effect=AssertionError("board provider called")):
            app = AppTest.from_string(script)
            app.query_params["preview"] = "media"
            app = app.run()

        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, "Media preview")
        self.assertTrue(any(button.proto.label == "← Back to board" for button in app.get("link_button")))

    def test_cold_ordinary_board_does_not_render_preview_frame(self):
        import app as board

        class ColdCache:
            def request(self, *_args):
                return None, "provider unavailable"

        with patch.object(board, "snapshot_cache", return_value=ColdCache()):
            app = AppTest.from_string("from app import main\nmain()\n").run()

        self.assertFalse(app.exception)
        self.assertEqual(len(app.get("iframe")), 0)


if __name__ == "__main__":
    unittest.main()
