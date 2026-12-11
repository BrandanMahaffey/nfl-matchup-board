from html.parser import HTMLParser
from math import nan
import unittest
from urllib.parse import parse_qs, urlsplit

from data.board_view import BoardRow, board_html


class BoardParser(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.cells = []
        self.links = []
        self.tags = []
        self.current = None
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        self.tags.append((tag, values))
        if tag == "td":
            self.current = [values, []]
        elif tag == "a":
            self.links.append(values)

    def handle_data(self, text):
        if self.current is not None:
            self.current[1].append(text)

    def handle_endtag(self, tag):
        if tag == "td":
            self.cells.append((self.current[0], "".join(self.current[1])))
            self.current = None


class BoardViewTests(unittest.TestCase):
    def row(self, **changes):
        values = {
            "Kickoff": "Sun 1:25 PM", "Matchup": "LA @ SF", "Score": "0-7",
            "Spread": "SF -5.5", "Home win%": 64.7, "Total": 46.5,
            "Conditions": '54°F · 4 mph wind · 0.01" rain',
            "Away Adj Net": -2.4, "Home Adj Net": 0.0,
        }
        values.update(changes)
        return BoardRow(values, "?season=2026&week=14&game=2026_14_LA_SF&theme=light", "2026-12-13T21:25")

    def test_game_link_and_values_preserve_context_without_selection_controls(self):
        parsed = BoardParser(board_html([self.row()], "", "2026/14"))
        self.assertEqual(parse_qs(urlsplit(parsed.links[0]["href"]).query), {
            "season": ["2026"], "week": ["14"], "game": ["2026_14_LA_SF"], "theme": ["light"],
        })
        self.assertEqual([text for _, text in parsed.cells], [
            "Sun 1:25 PM", "LA @ SF", "0-7", "SF -5.5", "65%", "46.5",
            '54°F · 4 mph wind · 0.01" rain', "-2.4", "+0.0",
        ])
        self.assertEqual(parsed.cells[0][0]["data-sort"], "2026-12-13T21:25")
        self.assertEqual(parsed.cells[4][0]["data-sort"], "64.7")
        self.assertFalse(any(tag == "input" for tag, _ in parsed.tags))

    def test_missing_numeric_values_remain_blank_but_zero_is_not_missing(self):
        row = self.row(**{"Home win%": 0.0, "Total": None, "Away Adj Net": nan})
        parsed = BoardParser(board_html([row], "", "2026/14"))
        self.assertEqual(parsed.cells[4][1], "0%")
        for index in (5, 7):
            self.assertEqual(parsed.cells[index][1], "")
            self.assertEqual(parsed.cells[index][0]["data-sort"], "")
        self.assertEqual(parsed.cells[8][1], "+0.0")

    def test_half_percent_probability_keeps_the_existing_grid_rounding(self):
        row = self.row(**{"Home win%": 38.5})
        parsed = BoardParser(board_html([row], "", "2026/14"))
        self.assertEqual(parsed.cells[4][1], "39%")
        self.assertEqual(parsed.cells[4][0]["data-sort"], "38.5")

    def test_provider_text_cannot_inject_executable_markup(self):
        hostile = '</script><img src=x onerror="alert(1)"> & <team>'
        row = self.row(**{"Matchup": hostile, "Conditions": hostile})
        parsed = BoardParser(board_html([row], "", "2026/14"))
        self.assertEqual(parsed.cells[1][1], hostile)
        self.assertEqual(parsed.cells[6][1], hostile)
        self.assertFalse(any(tag in {"img", "team"} for tag, _ in parsed.tags))
        self.assertEqual(sum(tag == "script" for tag, _ in parsed.tags), 1)


if __name__ == "__main__":
    unittest.main()
