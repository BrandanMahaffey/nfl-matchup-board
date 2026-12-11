"""Standings-only playoff bracket; later rounds deliberately have no picks."""
from __future__ import annotations

from html import escape

import streamlit as st

from data.teamref import logo_url, team_name
from data.theme import PALETTES


# Keep this editorial graphic dark in every board theme, using the board palette.
_PALETTE = PALETTES["default"]
_TOKENS = f"""
.nfl-bracket {{
  --br-bg: {_PALETTE.bg}; --br-panel: {_PALETTE.panel};
  --br-border: {_PALETTE.border}; --br-text: {_PALETTE.text};
  --br-muted: {_PALETTE.muted}; --br-gold: {_PALETTE.accent};
  --br-nfc: #79b6ff; --br-afc: #ff9292;
  --br-space-1: .25rem; --br-space-2: .5rem; --br-space-3: .75rem;
  --br-space-4: 1rem; --br-space-6: 1.5rem; --br-space-8: 2rem;
  --br-small: .75rem; --br-body: .875rem; --br-title: 1.5rem;
  --br-display: 2rem; --br-radius: .5rem; --br-line: 1px;
  --br-logo: 2rem; --br-min-width: 78rem; --br-final-width: 10rem;
}}
"""
_CSS = """
.nfl-bracket { color: var(--br-text); background: var(--br-bg);
  border: var(--br-line) solid var(--br-border); border-radius: var(--br-radius);
  padding: var(--br-space-6); min-width: 0; max-width: 100%; overflow: hidden;
  font-size: var(--br-body); line-height: 1.5; }
.nfl-bracket, .nfl-bracket * { box-sizing: border-box; }
.nfl-bracket h2, .nfl-bracket h3, .nfl-bracket h4, .nfl-bracket p { margin: 0; padding: 0; }
.nfl-bracket .br-eyebrow, .nfl-bracket .br-stage h4, .nfl-bracket .br-match-label {
  font-size: var(--br-small); font-weight: 700; letter-spacing: .08em;
  text-transform: uppercase; }
.nfl-bracket .br-eyebrow { color: var(--br-gold); }
.nfl-bracket h2 { color: var(--br-gold); font-size: var(--br-display);
  font-weight: 800; letter-spacing: .08em; line-height: 1.25; }
.nfl-bracket .br-subtitle { margin-top: var(--br-space-2); color: var(--br-muted); }
.nfl-bracket .br-scroll { max-width: 100%; overflow-x: auto;
  overscroll-behavior-x: contain; padding-block: var(--br-space-6); }
.nfl-bracket .br-scroll:focus-visible { outline: var(--br-space-1) solid var(--br-gold);
  outline-offset: calc(-1 * var(--br-space-1)); }
.nfl-bracket .br-grid { min-width: var(--br-min-width); display: grid;
  grid-template-columns: minmax(0, 1fr) var(--br-final-width) minmax(0, 1fr);
  gap: var(--br-space-4); align-items: stretch; }
.nfl-bracket .br-conference { min-width: 0; --br-conf: var(--br-nfc); }
.nfl-bracket .br-afc { --br-conf: var(--br-afc); }
.nfl-bracket .br-conference h3 { color: var(--br-conf); font-size: var(--br-title);
  border-bottom: var(--br-line) solid var(--br-conf); padding-bottom: var(--br-space-2);
  margin-bottom: var(--br-space-4); font-weight: 800; letter-spacing: .08em; }
.nfl-bracket .br-afc h3 { text-align: right; }
.nfl-bracket .br-rounds { display: grid; grid-template-columns: 1.7fr 1fr .9fr;
  gap: var(--br-space-4); }
.nfl-bracket .br-afc .br-rounds { grid-template-columns: .9fr 1fr 1.7fr; }
.nfl-bracket .br-afc .br-wildcard { grid-column: 3; grid-row: 1; }
.nfl-bracket .br-afc .br-divisional { grid-column: 2; grid-row: 1; }
.nfl-bracket .br-afc .br-championship { grid-column: 1; grid-row: 1; }
.nfl-bracket .br-stage { min-width: 0; display: flex; flex-direction: column; position: relative; }
.nfl-bracket .br-stage h4 { color: var(--br-muted); min-height: var(--br-space-8); }
.nfl-bracket .br-stage-body { display: flex; flex-direction: column; justify-content: center;
  gap: var(--br-space-4); flex: 1; }
/* One connector per entire round, never individual wildcard winner paths. */
.nfl-bracket .br-wildcard::after, .nfl-bracket .br-divisional::after,
.nfl-bracket .br-championship::after {
  content: "→"; position: absolute; top: 50%; left: 100%; width: var(--br-space-4);
  text-align: center; color: var(--br-muted); }
.nfl-bracket .br-afc .br-wildcard::after, .nfl-bracket .br-afc .br-divisional::after,
.nfl-bracket .br-afc .br-championship::after {
  content: "←"; left: auto; right: 100%; }
.nfl-bracket .br-match { border: var(--br-line) solid var(--br-border);
  border-inline-start: var(--br-space-1) solid var(--br-conf);
  border-radius: var(--br-radius); background: var(--br-panel); overflow: hidden; }
.nfl-bracket .br-afc .br-match { border-inline-start: var(--br-line) solid var(--br-border);
  border-inline-end: var(--br-space-1) solid var(--br-conf); }
.nfl-bracket .br-match-label { color: var(--br-conf); padding: var(--br-space-2) var(--br-space-3) 0; }
.nfl-bracket .br-team { display: grid; grid-template-columns: var(--br-logo) minmax(0, 1fr);
  align-items: center; gap: var(--br-space-2); padding: var(--br-space-3); }
.nfl-bracket .br-team + .br-team { border-top: var(--br-line) solid var(--br-border); }
.nfl-bracket .br-team img { width: var(--br-logo); height: var(--br-logo); object-fit: contain; }
.nfl-bracket .br-team-name { font-weight: 700; overflow-wrap: anywhere; }
.nfl-bracket .br-record { font-size: var(--br-small); color: var(--br-muted);
  font-variant-numeric: tabular-nums; }
.nfl-bracket .br-slot { border-block: var(--br-line) dashed var(--br-border);
  padding-block: var(--br-space-4); }
.nfl-bracket .br-slot strong { display: block; color: var(--br-muted);
  font-size: var(--br-title); font-weight: 500; }
.nfl-bracket .br-slot p { margin-top: var(--br-space-2); }
.nfl-bracket .br-slot small { display: block; color: var(--br-muted);
  font-size: var(--br-small); margin-top: var(--br-space-2); }
.nfl-bracket .br-final { display: flex; flex-direction: column; justify-content: center;
  text-align: center; gap: var(--br-space-3); }
.nfl-bracket .br-final h3 { color: var(--br-gold); font-size: var(--br-title);
  font-weight: 800; line-height: 1.25; letter-spacing: .08em; }
.nfl-bracket .br-final .br-slot { border-color: var(--br-gold); }
.nfl-bracket .br-final .br-slot p { font-weight: 700; }
.nfl-bracket .br-final .br-slot span { display: block; color: var(--br-muted);
  font-size: var(--br-small); font-weight: 400; margin-block: var(--br-space-2); }
.nfl-bracket .br-note { border-top: var(--br-line) solid var(--br-border);
  padding-top: var(--br-space-4); color: var(--br-muted); font-size: var(--br-small); }
.nfl-bracket .br-note b { color: var(--br-text); }
"""


def _team(row: dict) -> str:
    name = escape(team_name(row["team"]))
    logo = logo_url(row["team"])
    image = f'<img src="{escape(logo, quote=True)}" alt="" loading="lazy">' if logo else '<span></span>'
    wins, losses, ties = row["wins"], row["losses"], row["ties"]
    record = f"{wins}–{losses}" + (f"–{ties}" if ties else "")
    record_label = "W–L–T" if ties else "W–L"
    return (
        f'<div class="br-team">{image}<div>'
        f'<div class="br-team-name">{name}</div>'
        f'<div class="br-record">Seed {escape(str(row["seed"]))} · '
        f'{escape(record)} {record_label}</div></div></div>'
    )


def _slot(description: str, detail: str = "") -> str:
    note = f"<small>{escape(detail)}</small>" if detail else ""
    return f'<div class="br-slot"><strong>TBD</strong><p>{escape(description)}</p>{note}</div>'


def _conference(name: str, rows: list[dict]) -> str:
    seeds = {row["seed"]: row for row in rows}
    matchups = [
        '<article class="br-match" aria-label="First-round bye">'
        f'<p class="br-match-label">First-round bye</p>{_team(seeds[1])}</article>'
    ]
    for home, away in ((2, 7), (3, 6), (4, 5)):
        matchups.append(
            f'<article class="br-match" aria-label="{name} wildcard: seed {home} vs seed {away}">'
            f'<p class="br-match-label">{home} vs {away}</p>'
            f'{_team(seeds[home])}{_team(seeds[away])}</article>'
        )
    return (
        f'<section class="br-conference br-{name.lower()}" aria-label="{name} playoff bracket">'
        f'<h3>{name}</h3><div class="br-rounds">'
        '<section class="br-stage br-wildcard"><h4>Wild card</h4>'
        f'<div class="br-stage-body">{"".join(matchups)}</div></section>'
        '<section class="br-stage br-divisional"><h4>Divisional</h4><div class="br-stage-body">'
        + _slot("No. 1 vs lowest remaining seed", "Reseeded after wild card")
        + _slot("Other two winners", "Higher seed hosts")
        + '</div></section><section class="br-stage br-championship">'
        '<h4>Conference</h4><div class="br-stage-body">'
        + _slot("Divisional winners", "Higher seed hosts")
        + '</div></section></div></section>'
    )


def bracket_html(payload: dict) -> str:
    """Render current seeds, not predictions, from the shared bracket payload."""
    season = escape(str(payload["season"]))
    conferences = payload["conferences"]
    return (
        f'<style>{_TOKENS}{_CSS}</style><section class="nfl-bracket" aria-label="NFL playoff bracket">'
        '<header><p class="br-eyebrow">NFL · Playoff bracket</p><h2>THE BRACKET</h2>'
        f'<p class="br-subtitle">{season} season · If the playoffs started today. Latest regular-season standings, not a forecast.'
        ' The week selector does not rewind this view.</p></header>'
        '<div class="br-scroll" tabindex="0" role="region" '
        'aria-label="Playoff bracket; scroll horizontally to see both conferences on smaller screens">'
        '<div class="br-grid">'
        + _conference("NFC", conferences["NFC"])
        + '<section class="br-final" aria-label="Super Bowl"><p class="br-eyebrow">The final</p>'
        '<h3>SUPER<br>BOWL</h3><div class="br-slot"><strong>TBD</strong>'
        '<p>NFC champion<span>vs</span>AFC champion</p></div></section>'
        + _conference("AFC", conferences["AFC"])
        + '</div></div><p class="br-note"><b>Reseeded, not fixed.</b> After the wild card, '
        'No. 1 hosts the lowest remaining seed (highest seed number); the other two winners meet. '
        'Arrows connect rounds, not individual matchups. Later rounds stay TBD — no winners are predicted.'
        '</p></section>'
    )


def render_bracket(payload: dict) -> None:
    """Display the bracket without an iframe, scripts, or extra data requests."""
    st.html(bracket_html(payload))
