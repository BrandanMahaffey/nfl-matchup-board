#!/usr/bin/env python3
"""Convert user-supplied pictures/GIFs/videos to a small silent loop asset.

Requires ``ffmpeg`` and ``ffprobe`` already installed on the host; this script
never downloads media or installs dependencies.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "assets" / "opponents"
DEFAULT_MAX_SIZE = 8 * 1024 * 1024
DEFAULT_DURATION = 8.0
DEFAULT_WIDTH = 720
_OUTPUT_FORMATS = {"mp4", "webm"}
_IMAGE_EXTENSIONS = {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
_VIDEO_EXTENSIONS = {".avi", ".m4v", ".mkv", ".mov", ".mp4", ".mpeg", ".mpg", ".webm"}


class ConversionError(RuntimeError):
    """A user-fixable conversion or validation error."""


@dataclass(frozen=True)
class Probe:
    duration: float
    width: int
    has_audio: bool


def output_format(output: Path | None, requested: str | None) -> str:
    if requested:
        fmt = requested.lower().lstrip(".")
    elif output is not None:
        fmt = output.suffix.lower().lstrip(".")
    else:
        fmt = "mp4"
    if fmt not in _OUTPUT_FORMATS:
        raise ConversionError("output format must be mp4 or webm")
    return fmt


def validate_input(path: Path) -> None:
    if not path.is_file():
        raise ConversionError(f"input does not exist or is not a file: {path}")
    if path.suffix.lower() not in _IMAGE_EXTENSIONS | _VIDEO_EXTENSIONS:
        raise ConversionError("input must be a supported picture, GIF, or video")


def output_path(input_path: Path, output: Path | None, fmt: str) -> Path:
    if output is None:
        return DEFAULT_OUTPUT_DIR / f"{input_path.stem}.{fmt}"
    if output.suffix.lower() != f".{fmt}":
        # A supplied extension should not disagree with --format.
        raise ConversionError(f"output extension must be .{fmt}")
    return output


def _video_bitrate(max_size: int, duration: float) -> int:
    # Reserve room for container headers while retaining a hard bitrate cap.
    return max(32_000, int(max_size * 8 * 0.88 / max(duration, 0.1)))


def build_ffmpeg_command(
    input_path: Path,
    output_path: Path,
    fmt: str,
    *,
    duration: float = DEFAULT_DURATION,
    width: int = DEFAULT_WIDTH,
    max_size: int = DEFAULT_MAX_SIZE,
) -> list[str]:
    """Build the deterministic ffmpeg invocation (without executing it)."""
    bitrate = _video_bitrate(max_size, duration)
    # ``-loop 1`` makes still pictures into video; GIFs/videos are naturally
    # read as streams and are trimmed by ``-t``.
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    if input_path.suffix.lower() in _IMAGE_EXTENSIONS and input_path.suffix.lower() != ".gif":
        command += ["-loop", "1"]
    command += ["-i", str(input_path), "-t", f"{duration:g}"]
    scale_width = f"max(2,trunc(min(iw,{width})/2)*2)"
    command += ["-vf", f"scale=w='{scale_width}':h=-2", "-r", "24", "-an"]
    if fmt == "mp4":
        command += [
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "28",
            "-pix_fmt",
            "yuv420p",
            "-maxrate",
            str(bitrate),
            "-bufsize",
            str(bitrate * 2),
            "-movflags",
            "+faststart",
        ]
    else:
        command += [
            "-c:v",
            "libvpx-vp9",
            "-deadline",
            "good",
            "-cpu-used",
            "4",
            "-crf",
            "35",
            "-b:v",
            str(bitrate),
            "-maxrate",
            str(bitrate),
            "-bufsize",
            str(bitrate * 2),
            "-pix_fmt",
            "yuv420p",
        ]
    command.append(str(output_path))
    return command


def probe_media(path: Path, ffprobe: str = "ffprobe") -> Probe:
    command = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type,width,height",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(command, check=True, capture_output=True, text=True)
        payload = json.loads(result.stdout)
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        raise ConversionError(f"could not inspect converted media with ffprobe: {exc}") from exc
    streams = payload.get("streams", [])
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    if not isinstance(video, dict):
        raise ConversionError("converted output has no video stream")
    try:
        duration = float(payload.get("format", {}).get("duration", 0.0))
        width = int(video.get("width", 0))
    except (TypeError, ValueError) as exc:
        raise ConversionError("ffprobe returned invalid media metadata") from exc
    return Probe(duration, width, any(stream.get("codec_type") == "audio" for stream in streams))


def validate_output(path: Path, *, max_size: int, max_duration: float, max_width: int) -> Probe:
    if not path.is_file():
        raise ConversionError("ffmpeg did not create an output file")
    if path.stat().st_size > max_size:
        raise ConversionError(f"output exceeds size limit ({max_size} bytes)")
    probe = probe_media(path)
    if probe.duration <= 0 or probe.duration > max_duration + 0.25:
        raise ConversionError("output exceeds duration limit")
    if probe.width <= 0 or probe.width > max_width:
        raise ConversionError("output exceeds width limit")
    if probe.has_audio:
        raise ConversionError("output contains audio; conversion must be silent")
    return probe


def convert(
    input_path: Path,
    output: Path | None = None,
    *,
    fmt: str | None = None,
    duration: float = DEFAULT_DURATION,
    width: int = DEFAULT_WIDTH,
    max_size: int = DEFAULT_MAX_SIZE,
    force: bool = False,
    ffmpeg: str = "ffmpeg",
) -> Path:
    """Convert one input and return its output path."""
    validate_input(input_path)
    if duration <= 0 or width < 2 or max_size <= 0:
        raise ConversionError("duration must be positive, width must be at least 2, and max-size must be positive")
    selected_format = output_format(output, fmt)
    destination = output_path(input_path, output, selected_format)
    if destination.resolve() == input_path.resolve():
        raise ConversionError("output must differ from input")
    if destination.exists() and not force:
        raise ConversionError(f"refusing to overwrite existing output: {destination} (use --force)")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.stem}.",
        suffix=f".{selected_format}",
        dir=destination.parent,
    )
    os.close(temporary_fd)
    temporary = Path(temporary_name)
    try:
        command = build_ffmpeg_command(
            input_path,
            temporary,
            selected_format,
            duration=duration,
            width=width,
            max_size=max_size,
        )
        command[0] = ffmpeg
        try:
            subprocess.run(command, check=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise ConversionError(f"ffmpeg conversion failed: {exc}") from exc
        validate_output(temporary, max_size=max_size, max_duration=duration, max_width=width)
        if destination.exists() and not force:
            raise ConversionError(f"refusing to overwrite existing output: {destination} (use --force)")
        try:
            os.replace(temporary, destination)
        except OSError as exc:
            raise ConversionError(f"could not install converted output: {exc}") from exc
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="picture, GIF, or video to convert")
    parser.add_argument("-o", "--output", type=Path, help="output .mp4 or .webm path")
    parser.add_argument("--format", choices=sorted(_OUTPUT_FORMATS), help="output format (default: output suffix or mp4)")
    parser.add_argument("--duration", type=float, default=DEFAULT_DURATION, help=f"maximum duration in seconds (default: {DEFAULT_DURATION:g})")
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH, help=f"maximum width in pixels (default: {DEFAULT_WIDTH})")
    parser.add_argument("--max-size", type=int, default=DEFAULT_MAX_SIZE, help=f"maximum output bytes (default: {DEFAULT_MAX_SIZE})")
    parser.add_argument("--force", "--overwrite", action="store_true", dest="force", help="allow replacing an existing output")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if shutil.which("ffmpeg") is None:
        print("ffmpeg is required but was not found on PATH", file=sys.stderr)
        return 2
    if shutil.which("ffprobe") is None:
        print("ffprobe is required but was not found on PATH", file=sys.stderr)
        return 2
    try:
        result = convert(
            args.input,
            args.output,
            fmt=args.format,
            duration=args.duration,
            width=args.width,
            max_size=args.max_size,
            force=args.force,
        )
    except ConversionError as exc:
        print(f"convert-media: {exc}", file=sys.stderr)
        return 2
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
