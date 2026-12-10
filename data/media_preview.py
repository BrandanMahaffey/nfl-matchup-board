"""Render the browser-only local media preview component."""

from __future__ import annotations

from pathlib import Path
from typing import Any

try:  # Keep the HTML asset importable by resolver-only callers.
    import streamlit as st
except ImportError:  # pragma: no cover - only relevant outside the app env
    st = None  # type: ignore[assignment]


_HTML_PATH = Path(__file__).resolve().parents[1] / "assets" / "media-preview.html"


def render_media_preview(*, height: int = 800) -> Any:
    """Render the self-contained, browser-only media preview component.

    The selected file is handled entirely by the iframe's native file input and
    object URL.  No file bytes are read by Python or sent back to Streamlit.
    """
    markup = _HTML_PATH.read_text(encoding="utf-8")
    if st is None:  # pragma: no cover - only relevant outside Streamlit
        return markup
    return st.iframe(markup, height=height)


__all__ = ["render_media_preview"]
