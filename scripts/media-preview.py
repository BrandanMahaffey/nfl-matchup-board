"""Local-only entry point for previewing media on the actual matchup board."""
from __future__ import annotations

import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import streamlit as st

from data.opponent_media import MAX_MEDIA_BYTES, MEDIA_MIME_TYPES


@st.cache_data(show_spinner="Preparing the published media format…", max_entries=2, ttl=3600)
def prepare_media(content: bytes, suffix: str) -> tuple[bytes, str]:
    """Keep stills and final videos unchanged; convert GIFs with the publishing CLI."""
    if suffix in MEDIA_MIME_TYPES:
        if len(content) > MAX_MEDIA_BYTES:
            raise ValueError("Published media must be at most 8 MiB. Resize the picture or convert the video first.")
        return content, MEDIA_MIME_TYPES[suffix]

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        ffmpeg = next((str(path) for path in sorted(
            (ROOT / ".cache" / "tools" / "ffmpeg").glob("*/bin/ffmpeg.exe")
        )), None)
    if ffmpeg is None:
        raise ValueError("Install ffmpeg and ffprobe, or choose an already-converted MP4/WebM file.")
    environment = os.environ.copy()
    environment["PATH"] = str(Path(ffmpeg).parent) + os.pathsep + environment.get("PATH", "")
    if shutil.which("ffprobe", path=environment["PATH"]) is None:
        raise ValueError("Install ffprobe alongside ffmpeg to preview the converted result.")

    with tempfile.TemporaryDirectory(prefix="nfl-media-preview-") as directory:
        source = Path(directory) / ("input" + suffix)
        output = Path(directory) / "preview.mp4"
        source.write_bytes(content)
        try:
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "convert-media.py"), str(source),
                 "--output", str(output)],
                env=environment, capture_output=True, text=True, timeout=60,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Conversion exceeded one minute. Use a smaller or shorter file.") from exc
        if result.returncode:
            raise ValueError(result.stderr.strip() or "This file could not be converted.")
        return output.read_bytes(), "video/mp4"


def reset_preview() -> None:
    st.session_state["local_preview_generation"] = st.session_state.get("local_preview_generation", 0) + 1


def main() -> None:
    board = runpy.run_path(str(ROOT / "app.py"), run_name="nfl_media_preview")
    st.markdown(
        """<style>
        .st-key-local_preview_controls {
          position: fixed; right: 16px; bottom: 16px; width: auto; z-index: 1000;
        }
        </style>""",
        unsafe_allow_html=True,
    )
    media = None
    with st.container(key="local_preview_controls"):
        with st.popover("Local media preview"):
            st.caption("Actual site, local only. Nothing is saved to the repository or published.")
            generation = st.session_state.get("local_preview_generation", 0)
            upload = st.file_uploader(
                "Choose media", type=["png", "jpg", "jpeg", "webp", "gif", "mp4", "webm"],
                max_upload_size=25, key=f"local_preview_file_{generation}",
            )
            st.button("Reset preview", on_click=reset_preview)
            if upload is not None:
                try:
                    media = prepare_media(upload.getvalue(), Path(upload.name).suffix.lower())
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    st.caption("Previewing the published format. Close this panel and resize the browser to inspect it.")
            st.caption("Media uses only the spare left margin and hides below 1820px viewport width.")
    board["main"](media_preview=media)


if __name__ == "__main__":
    main()
