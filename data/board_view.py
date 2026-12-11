"""Sortable matchup rows and whole-card navigation without grid selection controls."""
from __future__ import annotations

from html import escape
from math import floor, isfinite
from typing import NamedTuple

import streamlit as st


class BoardRow(NamedTuple):
    values: dict
    href: str
    kickoff_sort: str


class Column(NamedTuple):
    name: str
    help: str
    width: int
    kind: str = "text"


_COLUMNS = (
    Column("Kickoff", "Kickoff in Pacific time", 110),
    Column("Matchup", "Away team at home team", 120),
    Column("Score", "Final score, away-home", 80),
    Column("Spread", "Market spread. The favorite carries the negative number.", 100),
    Column("Home win%", "Win probability for the home team (second team listed) from nfelo, or the moneyline when nfelo has no line.", 150, "probability"),
    Column("Total", "Market over/under for combined points", 75, "number"),
    Column("Conditions", "Kickoff forecast for outdoor stadiums (Open-Meteo)", 160),
    Column("Away Adj Net", "Opponent-adjusted net EPA/g for the away team (Adj Off minus Adj Def). Higher is better.", 110, "signed"),
    Column("Home Adj Net", "Opponent-adjusted net EPA/g for the home team (Adj Off minus Adj Def). Higher is better.", 110, "signed"),
)

_CSS = """
.matchup-board { color: var(--board-text); cursor: default; }
.matchup-board a, .matchup-board button { cursor: inherit; }
.matchup-board .board-hint { color: var(--board-muted); font-size: .8rem; margin: 0 0 .75rem; }
.matchup-board .board-scroll { max-width: 100%; overflow-x: auto; border: 1px solid var(--board-border); border-radius: .6rem; }
.matchup-board table { width: 100%; min-width: 960px; table-layout: fixed; border-collapse: collapse; font-size: .8rem; line-height: 1.3; }
.matchup-board th { height: 35px; padding: 0 .55rem; background: var(--board-header); color: var(--board-muted); font-weight: 500; text-align: left; }
.matchup-board td { height: 33px; padding: .3rem .55rem; border-top: 1px solid var(--board-border); overflow-wrap: anywhere; }
.matchup-board th + th, .matchup-board td + td { border-left: 1px solid var(--board-border); }
.matchup-board th button { display: flex; align-items: center; justify-content: space-between; gap: .2rem; width: 100%; min-height: 35px; padding: 0; border: 0; border-radius: 0; background: transparent; color: inherit; font: inherit; text-align: inherit; }
.matchup-board th button:hover { background: transparent; color: var(--board-text); }
.matchup-board .sort-direction { color: var(--board-accent); }
.matchup-board .game-link { color: inherit; text-decoration: none; }
.matchup-board .numeric { text-align: right; font-variant-numeric: tabular-nums; }
.matchup-board .win-probability { display: flex; align-items: center; gap: .5rem; }
.matchup-board .win-track { height: .3rem; flex: 1; border-radius: 999px; background: var(--board-track); overflow: hidden; }
.matchup-board .win-fill { display: block; height: 100%; border-radius: inherit; background: var(--board-accent); }
.matchup-board .win-label { flex: 0 0 2.4rem; text-align: right; font-size: .72rem; }
@media (hover: hover) {
  .matchup-board tbody tr:hover, .matchup-board .game-card:hover {
    background: color-mix(in srgb, var(--board-accent) 5%, var(--board-bg));
    outline: 1px solid color-mix(in srgb, var(--board-accent) 25%, transparent);
    outline-offset: -1px;
  }
}
@media (max-width: 820px) { .matchup-board .desktop-board { display: none; } }
"""

_SCRIPT = """
(() => {
  const root = document.currentScript.closest('.matchup-board');
  const table = root.querySelector('table');
  const body = table.tBodies[0];
  const headers = Array.from(table.tHead.rows[0].cells);
  const collator = new Intl.Collator(undefined, {numeric: true});
  const stateKey = Symbol.for('nfl-matchup-board.sort');
  const states = window[stateKey] ??= new Map();
  const viewKey = root.dataset.view;

  function sort(column, direction) {
    const index = headers.findIndex(header => header.dataset.column === column);
    if (index < 0) return;
    const numeric = headers[index].dataset.numeric === 'true';
    const rows = Array.from(body.rows);
    rows.sort((a, b) => {
      const av = a.cells[index].dataset.sort;
      const bv = b.cells[index].dataset.sort;
      if (av === '' || bv === '') {
        if (av !== bv) return av === '' ? 1 : -1;
      } else {
        const difference = numeric ? Number(av) - Number(bv) : collator.compare(av, bv);
        if (difference) return direction === 'ascending' ? difference : -difference;
      }
      return Number(a.dataset.order) - Number(b.dataset.order);
    });
    body.append(...rows);
    for (const header of headers) {
      const selected = header.dataset.column === column;
      header.setAttribute('aria-sort', selected ? direction : 'none');
      header.querySelector('.sort-direction').textContent = selected ? (direction === 'ascending' ? '↑' : '↓') : '';
    }
    states.set(viewKey, {column, direction});
  }

  const previous = states.get(viewKey);
  if (previous) sort(previous.column, previous.direction);

  root.addEventListener('click', event => {
    const button = event.target.closest('button[data-sort-column]');
    if (button) {
      const header = button.closest('th');
      sort(button.dataset.sortColumn, header.getAttribute('aria-sort') === 'ascending' ? 'descending' : 'ascending');
      return;
    }
    const row = event.target.closest('tr[data-game-row], .game-card');
    if (!row) return;
    const selection = window.getSelection();
    if (selection && !selection.isCollapsed && (row.contains(selection.anchorNode) || row.contains(selection.focusNode))) {
      event.preventDefault();
      return;
    }
    if (event.defaultPrevented || event.button !== 0 || event.target.closest('a')) return;
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    window.location.assign(row.querySelector('a').href);
  });
})();
"""


def _cell(column: Column, row: BoardRow) -> str:
    value = row.values[column.name]
    numeric = column.kind != "text"
    missing = value is None or (isinstance(value, float) and not isfinite(value))
    sort_value = "" if missing else str(value)
    if missing:
        content = ""
    elif column.kind == "probability":
        content = (
            '<span class="win-probability"><span class="win-track">'
            f'<span class="win-fill" style="width:{min(100, max(0, value)):.1f}%"></span></span>'
            f'<span class="win-label">{floor(value + 0.5)}%</span></span>'
        )
    elif column.kind in {"number", "signed"}:
        content = f"{value:+.1f}" if column.kind == "signed" else f"{value:.1f}"
    else:
        content = escape(str(value))
        if column.name == "Matchup":
            content = f'<a class="game-link" href="{escape(row.href, quote=True)}" draggable="false">{content}</a>'
        elif column.name == "Kickoff":
            sort_value = row.kickoff_sort
    return (
        f'<td class="{"numeric" if numeric else "text"}" data-sort="{escape(sort_value, quote=True)}">'
        f'{content}</td>'
    )


def board_html(rows: list[BoardRow], mobile_html: str, view_key: str) -> str:
    """Escape every data value; executable code is a fixed, trusted script."""
    columns = [column for column in _COLUMNS if column.name in rows[0].values]
    width = sum(column.width for column in columns)
    colgroup = "".join(f'<col style="width:{column.width / width * 100:.4f}%">' for column in columns)
    headings = "".join(
        f'<th scope="col" data-column="{escape(column.name, quote=True)}" '
        f'data-numeric="{str(column.kind != "text").lower()}" aria-sort="none">'
        f'<button type="button" data-sort-column="{escape(column.name, quote=True)}" title="{escape(column.help, quote=True)}">'
        f'{escape(column.name)}<span class="sort-direction" aria-hidden="true"></span></button></th>'
        for column in columns
    )
    games = "".join(
        f'<tr data-game-row data-order="{index}">' + "".join(_cell(column, row) for column in columns) + '</tr>'
        for index, row in enumerate(rows)
    )
    return (
        f'<style>{_CSS}</style><section class="matchup-board" data-view="{escape(view_key, quote=True)}">'
        + mobile_html
        + '<div class="desktop-board"><p class="board-hint">Click a game for its breakdown. '
        'Click a column header to sort; hover a header for its meaning.</p>'
        '<div class="board-scroll"><table aria-label="Weekly NFL matchups">'
        f'<colgroup>{colgroup}</colgroup><thead><tr>{headings}</tr></thead><tbody>{games}</tbody>'
        f'</table></div></div><script>{_SCRIPT}</script></section>'
    )


def render_board(rows: list[BoardRow], mobile_html: str, view_key: str) -> None:
    st.html(board_html(rows, mobile_html, view_key), unsafe_allow_javascript=True)
