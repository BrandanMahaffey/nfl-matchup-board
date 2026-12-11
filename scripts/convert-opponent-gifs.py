#!/usr/bin/env python3
"""Convert team-named GIF uploads and update the opponent manifest."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib

REPO_ROOT = Path(__file__).resolve().parents[1]
MEDIA_DIR = Path("assets/opponents")
MANIFEST = Path("assets/opponent-media.toml")
MAX_INPUT_BYTES = 25 * 1024 * 1024


def tracked_gifs(root: Path, before: str | None) -> list[Path]:
    if before and set(before) != {"0"}:
        command = ["git", "diff", "--no-renames", "--name-only", "-z", "--diff-filter=AM", before, "HEAD", "--", MEDIA_DIR.as_posix()]
    else:
        command = ["git", "ls-files", "-z", "--", MEDIA_DIR.as_posix()]
    result = subprocess.run(command, cwd=root, check=True, capture_output=True)
    return [
        path for name in result.stdout.decode("utf-8").split("\0") if name
        for path in [Path(name)]
        if path.parent == MEDIA_DIR and path.suffix.lower() == ".gif" and (root / path).is_file()
    ]


def convert_uploads(root: Path, paths: list[Path]) -> int:
    manifest_path = root / MANIFEST
    original = manifest_path.read_text(encoding="utf-8")
    opponents = tomllib.loads(original)["opponents"]
    uploads: dict[str, Path] = {}
    # Validate the whole batch before replacing any output.
    for path in paths:
        team = path.stem.upper()
        source = root / path
        if path.parent != MEDIA_DIR or path.suffix.lower() != ".gif" or team not in opponents or team == "SF":
            raise ValueError(f"Name GIFs after a listed opponent, for example assets/opponents/SEA.gif: {path}")
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"GIF must be a regular file: {path}")
        if source.stat().st_size > MAX_INPUT_BYTES:
            raise ValueError(f"GIF exceeds the 25 MiB upload limit: {path}")
        if team in uploads:
            raise ValueError(f"Only one GIF per opponent is allowed: {uploads[team]} and {path}")
        uploads[team] = path

    updated = original
    for team, path in sorted(uploads.items()):
        destination = root / MEDIA_DIR / f"{team}.mp4"
        subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts/convert-media.py"), str(root / path), "--output", str(destination), "--force"],
            check=True,
        )
        # Preserve comments, ordering and all other manually configured opponents.
        pattern = rf'(?m)^({re.escape(team)}\s*=\s*)"[^"\r\n]*"'
        updated, count = re.subn(pattern, lambda match: f'{match[1]}"{team}.mp4"', updated)
        if count != 1:
            raise ValueError(f"Expected one plain {team} entry in {MANIFEST}")
        print(f"Assigned {path.as_posix()} -> {team}.mp4", flush=True)

    if updated != original:
        manifest_path.write_text(updated, encoding="utf-8")
    return len(uploads)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--changed-from", help="convert only GIFs added or modified since this Git revision; otherwise convert all tracked GIFs")
    args = parser.parse_args(argv)
    try:
        paths = tracked_gifs(REPO_ROOT, args.changed_from)
        # Detect case-variant duplicates even when only one of them changed.
        selected = {path.stem.upper() for path in paths}
        paths = [path for path in tracked_gifs(REPO_ROOT, None) if path.stem.upper() in selected]
        count = convert_uploads(REPO_ROOT, paths)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"convert-opponent-gifs: {exc}", file=sys.stderr)
        return 1
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as handle:
            handle.write(f"converted={'true' if count else 'false'}\n")
    print(f"Converted {count} opponent GIF(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
