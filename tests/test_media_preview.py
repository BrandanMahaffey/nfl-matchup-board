from __future__ import annotations

from pathlib import Path
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).parents[1] / "app.py"


class MediaPreviewIsolationTests(unittest.TestCase):
    def setUp(self):
        # Match the interface tests: load application dependencies outside AppTest's run timeout.
        import app

    def test_board_has_no_public_preview_even_with_old_link(self):
        class ColdCache:
            def request(self, *_args):
                return None, "provider unavailable"

        script = (
            "import runpy\n"
            f"runpy.run_path({str(APP_PATH)!r}, run_name='__main__')\n"
        )
        for legacy_url in (False, True):
            with self.subTest(legacy_url=legacy_url):
                with patch("data.board_cache.snapshot_cache", return_value=ColdCache()):
                    app = AppTest.from_string(script)
                    if legacy_url:
                        app.query_params["preview"] = "media"
                    app = app.run()
                self.assertFalse(app.exception)
                self.assertTrue(any("NFL Matchup Board" in item.value for item in app.markdown))
                self.assertEqual(len(app.get("iframe")), 0)
                self.assertEqual(len(app.get("file_uploader")), 0)
                self.assertFalse(any("Preview your media" == button.proto.label for button in app.get("link_button")))


if __name__ == "__main__":
    unittest.main()
