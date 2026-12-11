from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from data.opponent_media import resolve_opponent_media

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("convert_opponent_gifs", ROOT / "scripts/convert-opponent-gifs.py")
automation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(automation)


class GifAutomationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.media = self.root / "assets/opponents"
        self.media.mkdir(parents=True)
        self.manifest = self.root / "assets/opponent-media.toml"
        self.original = '# Keep this comment\n[opponents]\nSEA = "old.mp4" # Seattle\nDAL = "custom.webm"\n'
        self.manifest.write_text(self.original, encoding="utf-8")

    def upload(self, name, content=b"invalid GIF"):
        path = Path("assets/opponents") / name
        (self.root / path).write_bytes(content)
        return path

    def test_empty_batch_preserves_manual_assignments(self):
        self.assertEqual(automation.convert_uploads(self.root, []), 0)
        self.assertEqual(self.manifest.read_text(encoding="utf-8"), self.original)

    def test_invalid_name_rejects_entire_batch_before_conversion(self):
        valid = self.upload("SEA.gif")
        invalid = self.upload("seahawks.gif")
        with self.assertRaisesRegex(ValueError, "Name GIFs"):
            automation.convert_uploads(self.root, [valid, invalid])
        self.assertFalse((self.media / "SEA.mp4").exists())
        self.assertEqual(self.manifest.read_text(encoding="utf-8"), self.original)

    def test_duplicate_team_is_rejected(self):
        path = self.upload("SEA.gif")
        with self.assertRaisesRegex(ValueError, "Only one GIF"):
            automation.convert_uploads(self.root, [path, path])
        self.assertFalse((self.media / "SEA.mp4").exists())

    def test_oversized_upload_preserves_published_media(self):
        path = self.upload("SEA.gif")
        output = self.media / "SEA.mp4"
        output.write_bytes(b"previous video")
        with patch.object(automation, "MAX_INPUT_BYTES", 2):
            with self.assertRaisesRegex(ValueError, "25 MiB"):
                automation.convert_uploads(self.root, [path])
        self.assertEqual(output.read_bytes(), b"previous video")
        self.assertEqual(self.manifest.read_text(encoding="utf-8"), self.original)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_corrupt_gif_preserves_existing_video_and_assignment(self):
        path = self.upload("SEA.gif")
        output = self.media / "SEA.mp4"
        output.write_bytes(b"previous video")
        with self.assertRaises(subprocess.CalledProcessError):
            automation.convert_uploads(self.root, [path])
        self.assertEqual(output.read_bytes(), b"previous video")
        self.assertEqual(self.manifest.read_text(encoding="utf-8"), self.original)
        self.assertEqual(sorted(p.name for p in self.media.iterdir()), ["SEA.gif", "SEA.mp4"])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_real_conversion_replacement_and_resolver(self):
        path = Path("assets/opponents/sea.GIF")
        previous = None
        for color in ("red", "blue"):
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                "-i", f"color=c={color}:s=18x18:r=5", "-t", "0.4", str(self.root / path),
            ], check=True)
            self.assertEqual(automation.convert_uploads(self.root, [path]), 1)
            output = self.media / "SEA.mp4"
            encoded = output.read_bytes()
            self.assertNotEqual(encoded, previous)
            previous = encoded
            self.assertLessEqual(len(encoded), 8 * 1024 * 1024)
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width",
                "-of", "json", str(output),
            ], check=True, capture_output=True, text=True)
            import json
            metadata = json.loads(probe.stdout)
            self.assertLessEqual(float(metadata["format"]["duration"]), 8.25)
            self.assertEqual([s["codec_type"] for s in metadata["streams"]], ["video"])
            self.assertLessEqual(metadata["streams"][0]["width"], 720)
            text = self.manifest.read_text(encoding="utf-8")
            self.assertIn('# Keep this comment', text)
            self.assertIn('SEA = "SEA.mp4" # Seattle', text)
            self.assertEqual(tomllib.loads(text)["opponents"]["DAL"], "custom.webm")
            with patch("data.opponent_media.MEDIA_ROOT", self.media):
                selection = resolve_opponent_media(
                    [{"home_team": "SF", "away_team": "SEA"}], manifest_path=self.manifest,
                )
            self.assertEqual(selection.path, output)


if __name__ == "__main__":
    unittest.main()
