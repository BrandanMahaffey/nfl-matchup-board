"""Data-driven playoff field with a graphic, unpicked path to the Super Bowl."""
from __future__ import annotations

import base64
from html import escape

import streamlit as st

from data.teamref import logo_url, team_name


_CSS = """
.nfl-bracket { max-width: 100%; min-width: 0; overflow: hidden; border-radius: 10px;
  border: 1px solid #303b46; background: #080d12; }
.nfl-bracket .br-scroll { max-width: 100%; overflow-x: auto; overscroll-behavior-x: contain; }
.nfl-bracket .br-scroll:focus-visible { outline: 2px solid #e1bb60; outline-offset: -3px; }
.nfl-bracket .br-canvas { position: relative; width: 100%; min-width: 1080px;
  aspect-ratio: 1320 / 650; container-type: inline-size; isolation: isolate; }
.nfl-bracket .br-art { position: absolute; inset: 0; width: 100%; height: 100%; }
.nfl-bracket .br-match { position: absolute; width: 19.545455%; margin: 0; z-index: 1;
  --br-edge: #9ddcff; --br-glow: #167ac266; --br-deep: #031827; --br-light: #198bd4; }
.nfl-bracket .br-afc { --br-edge: #ffb8b0; --br-glow: #e72b2466;
  --br-deep: #260809; --br-light: #cf271e; }
.nfl-bracket .br-team { display: grid; grid-template-columns: 16% 33% minmax(0, 1fr);
  align-items: center; height: 4.242424cqi; box-sizing: border-box;
  color: #fff; border: 2px solid var(--br-edge); border-radius: 7px;
  background: linear-gradient(165deg, #ffffff18, transparent 38%),
    linear-gradient(180deg, var(--br-deep), #03090f 82%);
  box-shadow: 0 0 0 1px #020609, inset 0 1px 2px #ffffff80,
    inset 0 -2px 5px #000, 0 0 11px var(--br-glow), 0 5px 8px #0009;
  overflow: hidden; }
.nfl-bracket .br-team + .br-team { margin-top: 2px; }
.nfl-bracket .br-seed { display: flex; align-items: center; justify-content: center;
  height: 100%; font: 900 3.25cqi/1 Impact, 'Arial Narrow', sans-serif;
  background: linear-gradient(135deg, var(--br-light), var(--br-deep));
  box-shadow: inset -1px 0 0 #ffffff30; text-shadow: 0 2px 2px #0008; }
.nfl-bracket .br-team img { width: 100%; height: 3.9cqi; object-fit: contain;
  filter: drop-shadow(0 2px 2px #000); }
.nfl-bracket .br-team-copy { min-width: 0; padding-right: .4cqi; text-shadow: 0 2px 2px #000; }
.nfl-bracket .br-team-name { font: 700 1.9cqi/1.06 'Arial Narrow', Impact, 'Segoe UI', sans-serif;
  white-space: nowrap; letter-spacing: -.035em; }
.nfl-bracket .br-record { font: 700 1.65cqi/1.12 'Arial Narrow', Impact, 'Segoe UI', sans-serif;
  font-variant-numeric: tabular-nums; }
.nfl-bracket .br-bye-label { margin: 4px 2px 0; padding: .13cqi 0;
  background: linear-gradient(#fff, #b6bcc4 48%, #e6e7e8 52%, #9fa5ae);
  border: 1px solid #c7ccd2; border-radius: 2px; color: #14171b;
  font: 800 1.35cqi/1.1 'Arial Narrow', Impact, sans-serif;
  text-align: center; box-shadow: 0 3px 5px #0009; }
"""

# All connections are schematic. Wild-card winners join a shared conference
# rail, not hardwired divisional opponents: the NFL reseeds those matchups.
_ART = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1320 650">
  <defs>
    <linearGradient id="br-bg" x2="1" y2="1"><stop stop-color="#1a232c"/><stop offset=".5" stop-color="#080d13"/><stop offset="1" stop-color="#141c25"/></linearGradient>
    <linearGradient id="br-steel" x2="0" y2="1"><stop stop-color="#fff"/><stop offset=".44" stop-color="#e9edf1"/><stop offset=".53" stop-color="#8a949f"/><stop offset="1" stop-color="#f4f5f6"/></linearGradient>
    <linearGradient id="br-slot" x2="0" y2="1"><stop stop-color="#102435"/><stop offset=".45" stop-color="#07121c"/><stop offset="1" stop-color="#020609"/></linearGradient>
    <linearGradient id="br-gold" x2="0" y2="1"><stop stop-color="#fff3bd"/><stop offset=".45" stop-color="#edc35e"/><stop offset=".55" stop-color="#8d631f"/><stop offset="1" stop-color="#f4d477"/></linearGradient>
    <radialGradient id="br-corner"><stop stop-color="#ddb547" stop-opacity=".38"/><stop offset="1" stop-color="#ddb547" stop-opacity="0"/></radialGradient>
    <pattern id="br-grain" width="7" height="7" patternUnits="userSpaceOnUse"><path d="M0 0L7 7M-2 5L2 9M5-2L9 2" stroke="#e3ebf2" stroke-opacity=".035" stroke-width=".7"/></pattern>
    <filter id="br-shadow" x="-15%" y="-15%" width="130%" height="140%"><feDropShadow dx="0" dy="3" stdDeviation="3" flood-opacity=".8"/></filter>
  </defs>
  <rect width="1320" height="650" fill="url(#br-bg)"/>
  <g stroke="#7c8d9d" stroke-opacity=".1" stroke-width="1">
    <path d="M0 0H660L420 240Z" fill="#ffffff05"/><path d="M0 0L420 240L0 485Z" fill="#0004"/>
    <path d="M660 0L420 240L660 465Z" fill="#ffffff06"/><path d="M0 485L420 240L660 650H0Z" fill="#ffffff03"/>
    <path d="M1320 0H660L900 240Z" fill="#0003"/><path d="M1320 0L900 240L1320 485Z" fill="#ffffff05"/>
    <path d="M660 0L900 240L660 465Z" fill="#ffffff03"/><path d="M1320 485L900 240L660 650H1320Z" fill="#0003"/>
  </g>
  <rect width="1320" height="650" fill="url(#br-grain)"/>
  <ellipse cx="0" cy="0" rx="390" ry="300" fill="url(#br-corner)"/>
  <ellipse cx="1320" cy="650" rx="390" ry="230" fill="url(#br-corner)"/>
  <g fill="none" stroke="#000" stroke-width="9" opacity=".6" transform="translate(0 3)">
    <path d="M282 188H307V246H282M307 217H330M282 358H307V416H282M307 387H330M282 528H307V586H282M307 557H330M443 58H520V557M495 217H520M495 387H520M495 557H520M520 338H560"/>
    <path d="M1038 188H1013V246H1038M1013 217H990M1038 358H1013V416H1038M1013 387H990M1038 528H1013V586H1038M1013 557H990M877 58H800V557M825 217H800M825 387H800M825 557H800M800 426H760"/>
  </g>
  <g fill="none" stroke="url(#br-steel)" stroke-width="4.5" stroke-linejoin="round">
    <path d="M282 188H307V246H282M307 217H330M282 358H307V416H282M307 387H330M282 528H307V586H282M307 557H330M443 58H520V557M495 217H520M495 387H520M495 557H520M520 338H560"/>
    <path d="M1038 188H1013V246H1038M1013 217H990M1038 358H1013V416H1038M1013 387H990M1038 528H1013V586H1038M1013 557H990M877 58H800V557M825 217H800M825 387H800M825 557H800M800 426H760"/>
  </g>
  <g fill="url(#br-slot)" stroke="url(#br-steel)" stroke-width="3" filter="url(#br-shadow)">
    <rect x="330" y="192" width="165" height="50" rx="8"/><rect x="330" y="362" width="165" height="50" rx="8"/><rect x="330" y="532" width="165" height="50" rx="8"/>
    <rect x="825" y="192" width="165" height="50" rx="8"/><rect x="825" y="362" width="165" height="50" rx="8"/><rect x="825" y="532" width="165" height="50" rx="8"/>
    <rect x="560" y="306" width="200" height="64" rx="10"/><rect x="560" y="394" width="200" height="64" rx="10"/>
  </g>
  <g font-family="Impact, Arial Narrow, sans-serif" text-anchor="middle" font-weight="900" filter="url(#br-shadow)">
    <text x="85" y="92" font-size="90" fill="#1568ae" stroke="#e8f4ff" stroke-width="2" paint-order="stroke">N</text>
    <text x="85" y="124" font-size="29" font-style="italic" fill="url(#br-steel)">NFC</text>
    <text x="1235" y="92" font-size="90" fill="#ce2c25" stroke="#fff0ee" stroke-width="2" paint-order="stroke">A</text>
    <text x="1235" y="124" font-size="29" font-style="italic" fill="url(#br-steel)">AFC</text>
    <text x="660" y="276" font-size="35" fill="url(#br-steel)" letter-spacing="1">SUPER BOWL</text>
  </g>
  <path d="M0 636H290L309 625H1011L1030 636H1320" fill="none" stroke="#483519" stroke-width="9"/>
  <path d="M0 634H290L309 623H1011L1030 634H1320" fill="none" stroke="url(#br-gold)" stroke-width="4"/>
  <path d="M0 3H220M1100 3H1320" fill="none" stroke="url(#br-gold)" stroke-width="3"/>
</svg>
"""


# Streamlit sanitizes inline SVG out of st.html; a static SVG image preserves
# vector quality while the live team cards remain semantic HTML.
_ART_URI = "data:image/svg+xml;base64," + base64.b64encode(_ART.encode()).decode("ascii")


def _team(row: dict) -> str:
    full_name = team_name(row["team"])
    nickname = full_name.rsplit(" ", 1)[-1]
    record = f'{row["wins"]}–{row["losses"]}' + (f'–{row["ties"]}' if row["ties"] else "")
    label = escape(f'{full_name}, seed {row["seed"]}, {record}', quote=True)
    logo = logo_url(row["team"])
    image = f'<img src="{escape(logo, quote=True)}" alt="" loading="lazy">' if logo else '<span></span>'
    return (
        f'<div class="br-team" aria-label="{label}"><span class="br-seed">{escape(str(row["seed"]))}</span>'
        f'{image}<div class="br-team-copy"><div class="br-team-name">{escape(nickname)}</div>'
        f'<div class="br-record">{escape(record)}</div></div></div>'
    )


def _conference(name: str, rows: list[dict]) -> str:
    seeds = {row["seed"]: row for row in rows}
    bye_x, game_x = (185, 24) if name == "NFC" else (877, 1038)
    side = "br-nfc" if name == "NFC" else "br-afc"
    cards = [
        f'<article class="br-match {side}" style="left:{bye_x / 1320 * 100:.6f}%;top:{30 / 650 * 100:.6f}%" aria-label="First-round bye">'
        f'{_team(seeds[1])}<div class="br-bye-label">FIRST-ROUND BYE</div></article>'
    ]
    for y, (home, away) in zip((160, 330, 500), ((2, 7), (3, 6), (4, 5))):
        cards.append(
            f'<article class="br-match {side}" style="left:{game_x / 1320 * 100:.6f}%;top:{y / 650 * 100:.6f}%" '
            f'aria-label="{name} wildcard: seed {home} vs seed {away}">{_team(seeds[home])}{_team(seeds[away])}</article>'
        )
    return "".join(cards)


def bracket_html(payload: dict) -> str:
    """Render reusable cards over a vector bracket; no results are predicted."""
    season = escape(str(payload["season"]), quote=True)
    label = f"{season} NFL playoff field. Current seeds, not predictions. Future opponents are reseeded after the wild card."
    return (
        f'<style>{_CSS}</style><section class="nfl-bracket" aria-label="{label}">'
        '<div class="br-scroll" tabindex="0" role="region" aria-label="Playoff bracket; scroll horizontally on smaller screens">'
        f'<div class="br-canvas"><img class="br-art" src="{_ART_URI}" alt="NFC and AFC playoff paths to the Super Bowl">'
        + _conference("NFC", payload["conferences"]["NFC"])
        + _conference("AFC", payload["conferences"]["AFC"])
        + '</div></div></section>'
    )


def render_bracket(payload: dict) -> None:
    st.html(bracket_html(payload))
