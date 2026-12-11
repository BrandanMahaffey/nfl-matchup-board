from __future__ import annotations

from contextlib import nullcontext
from html.parser import HTMLParser
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from data.opponent_media import (
    MAX_MEDIA_BYTES,
    find_49ers_game,
    render_opponent_media,
    resolve_opponent,
    resolve_opponent_media,
)


_ROWS = [
    {"season": 2026, "week": 3, "away_team": "SF", "home_team": "LAR"},
    {"season": 2026, "week": 4, "away_team": "SEA", "home_team": "SF"},
]
def _load_converter():
    path = Path(__file__).parents[1] / "scripts" / "convert-media.py"
    spec = importlib.util.spec_from_file_location("convert_media", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["convert_media"] = module
    spec.loader.exec_module(module)
    return module


class OpponentResolverTests(unittest.TestCase):
    def test_home_and_away_games_and_aliases(self):
        self.assertEqual(resolve_opponent(_ROWS, 2026, 3), "LA")
        self.assertEqual(resolve_opponent(_ROWS, 2026, 4), "SEA")
        self.assertEqual(resolve_opponent([{"home_team": "SF", "away_team": "STL"}]), "LA")

    def test_bye_and_unknown_team(self):
        self.assertIsNone(find_49ers_game([{"home_team": "KC", "away_team": "BUF"}], 2026, 3))
        self.assertIsNone(resolve_opponent([{"home_team": "SF", "away_team": "NOT_A_TEAM"}]))

    def test_manifest_states_are_graceful_and_path_is_confined(self):
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            root = temp_path / "opponents"
            root.mkdir()
            manifest = temp_path / "manifest.toml"
            manifest.write_text('[opponents]\nLA = "lar.mp4"\n', encoding="utf-8")
            with patch("data.opponent_media.MEDIA_ROOT", root):
                missing = resolve_opponent_media(_ROWS, 2026, 3, manifest_path=manifest)
                self.assertIsNone(missing.path)
                self.assertIn("missing", missing.status)
                (root / "lar.mp4").write_bytes(b"video")
                ready = resolve_opponent_media(_ROWS, 2026, 3, manifest_path=manifest)
                self.assertEqual(ready.path, root / "lar.mp4")
                manifest.write_text('[opponents]\nLA = "../secret.mp4"\n', encoding="utf-8")
                invalid = resolve_opponent_media(_ROWS, 2026, 3, manifest_path=manifest)
                self.assertIsNone(invalid.path)
                self.assertIn("invalid", invalid.status)

    def test_blank_manifest_reports_unconfigured_media(self):
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            root = temp_path / "opponents"
            root.mkdir()
            manifest = temp_path / "manifest.toml"
            manifest.write_text("", encoding="utf-8")
            with patch("data.opponent_media.MEDIA_ROOT", root):
                selection = resolve_opponent_media(_ROWS, 2026, 3, manifest_path=manifest)
            self.assertIsNone(selection.path)
            self.assertEqual(selection.status, "No media configured")

    def test_absent_manifest_reports_unavailable_media(self):
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            root = temp_path / "opponents"
            root.mkdir()
            with patch("data.opponent_media.MEDIA_ROOT", root):
                selection = resolve_opponent_media(
                    _ROWS,
                    2026,
                    3,
                    manifest_path=temp_path / "missing.toml",
                )
            self.assertIsNone(selection.path)
            self.assertEqual(selection.status, "Media manifest unavailable")

    def test_invalid_extension_and_size_are_not_rendered(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "opponents"
            root.mkdir()
            manifest = Path(temp) / "manifest.toml"
            (root / "lar.gif").write_bytes(b"gif")
            manifest.write_text('[opponents]\nLA = "lar.gif"\n', encoding="utf-8")
            with patch("data.opponent_media.MEDIA_ROOT", root):
                invalid = resolve_opponent_media(_ROWS, 2026, 3, manifest_path=manifest)
                self.assertIn("invalid", invalid.status)
                (root / "lar.mp4").write_bytes(b"x" * (MAX_MEDIA_BYTES + 1))
                manifest.write_text('[opponents]\nLA = "lar.mp4"\n', encoding="utf-8")
                oversized = resolve_opponent_media(_ROWS, 2026, 3, manifest_path=manifest)
                self.assertIn("size", oversized.status)

    def test_decorative_media_keeps_stills_and_has_no_player_controls(self):
        class MediaParser(HTMLParser):
            def __init__(self, markup):
                super().__init__()
                self.elements = []
                self.feed(markup)

            def handle_starttag(self, tag, attrs):
                self.elements.append((tag, dict(attrs)))

        class FakeStreamlit:
            def __init__(self):
                self.markup = []

            def container(self, **_kwargs):
                return nullcontext()

            def html(self, markup):
                self.markup.append(markup)

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "opponents"
            root.mkdir()
            manifest = Path(temp) / "manifest.toml"
            fake = FakeStreamlit()
            with patch("data.opponent_media.MEDIA_ROOT", root), patch("data.opponent_media.st", fake):
                for filename, tag in (("lar.mp4", "video"), ("lar.webm", "video"),
                                      ("lar.png", "img"), ("lar.jpg", "img"), ("lar.webp", "img")):
                    with self.subTest(filename=filename):
                        (root / filename).write_bytes(b"media")
                        manifest.write_text(f'[opponents]\nLA = "{filename}"\n', encoding="utf-8")
                        selection = render_opponent_media(_ROWS, 2026, 3, manifest_path=manifest)
                        self.assertEqual(selection.path, root / filename)
                        [(actual_tag, attrs)] = MediaParser(fake.markup[-1]).elements
                        self.assertEqual(actual_tag, tag)
                        self.assertNotIn("controls", attrs)
                        if tag == "video":
                            for attribute in ("autoplay", "loop", "muted", "playsinline"):
                                self.assertIn(attribute, attrs)
                        else:
                            self.assertEqual(attrs["alt"], "")
                fake.markup.clear()
                self.assertIsNone(render_opponent_media([], 2026, 3, manifest_path=manifest).path)
                for filename in ("", "missing.mp4", "unsupported.gif"):
                    manifest.write_text(f'[opponents]\nLA = "{filename}"\n', encoding="utf-8")
                    self.assertIsNone(render_opponent_media(_ROWS, 2026, 3, manifest_path=manifest).path)
                self.assertEqual(fake.markup, [])


class ConverterArgumentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.converter = _load_converter()

    def test_output_format_and_command(self):
        converter = self.converter
        self.assertEqual(converter.output_format(Path("clip.webm"), None), "webm")
        with self.assertRaises(converter.ConversionError):
            converter.output_format(Path("clip.avi"), None)
        command = converter.build_ffmpeg_command(Path("photo.jpg"), Path("clip.mp4"), "mp4", duration=5, width=480)
        self.assertIn("-an", command)
        self.assertIn("-loop", command)
        self.assertIn("480", " ".join(command))

    def test_odd_image_and_requested_widths_normalize_for_yuv420p(self):
        converter = self.converter
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            source = temp_path / "photo.jpg"
            destination = temp_path / "clip.mp4"
            source.write_bytes(b"image")
            commands = []

            def encode(command, *args, **kwargs):
                commands.append(command)
                Path(command[-1]).write_bytes(b"encoded")

            with patch.object(converter.subprocess, "run", side_effect=encode), patch.object(
                converter,
                "validate_output",
                return_value=converter.Probe(1.0, 480, False),
            ) as validate_output:
                result = converter.convert(
                    source,
                    destination,
                    fmt="mp4",
                    width=481,
                    force=True,
                )

            self.assertEqual(result, destination)
            self.assertEqual(destination.read_bytes(), b"encoded")
            validate_output.assert_called_once()
            video_filter = commands[0][commands[0].index("-vf") + 1]
            self.assertRegex(video_filter, r"(?i)scale=.*(?:trunc|floor|mod)")
            self.assertIn("yuv420p", commands[0])

    def test_forced_encoder_failure_preserves_existing_output_and_cleans_temp(self):
        converter = self.converter
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            source = temp_path / "photo.jpg"
            destination = temp_path / "clip.mp4"
            source.write_bytes(b"image")
            destination.write_bytes(b"existing")

            def fail_encoder(command, *args, **kwargs):
                Path(command[-1]).write_bytes(b"partial")
                raise subprocess.CalledProcessError(1, command)

            with patch.object(converter.subprocess, "run", side_effect=fail_encoder):
                with self.assertRaises(converter.ConversionError):
                    converter.convert(source, destination, fmt="mp4", force=True)

            self.assertEqual(destination.read_bytes(), b"existing")
            self.assertEqual(
                [path for path in temp_path.iterdir() if path not in {source, destination}],
                [],
            )

    def test_forced_validation_failure_preserves_existing_output_and_cleans_temp(self):
        converter = self.converter
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            source = temp_path / "photo.jpg"
            destination = temp_path / "clip.mp4"
            source.write_bytes(b"image")
            destination.write_bytes(b"existing")

            def encode(command, *args, **kwargs):
                Path(command[-1]).write_bytes(b"converted")

            with patch.object(converter.subprocess, "run", side_effect=encode), patch.object(
                converter,
                "validate_output",
                side_effect=converter.ConversionError("invalid output"),
            ):
                with self.assertRaises(converter.ConversionError):
                    converter.convert(source, destination, fmt="mp4", force=True)

            self.assertEqual(destination.read_bytes(), b"existing")
            self.assertEqual(
                [path for path in temp_path.iterdir() if path not in {source, destination}],
                [],
            )

    def test_input_and_overwrite_rules(self):
        converter = self.converter
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "photo.jpg"
            source.write_bytes(b"image")
            converter.DEFAULT_OUTPUT_DIR = Path(temp) / "outputs"
            destination = converter.output_path(source, None, "mp4")
            destination.parent.mkdir()
            destination.write_bytes(b"existing")
            with self.assertRaises(converter.ConversionError):
                converter.convert(source, destination)
            with self.assertRaises(converter.ConversionError):
                converter.validate_input(Path(temp) / "not-media.txt")


if __name__ == "__main__":
    unittest.main()
