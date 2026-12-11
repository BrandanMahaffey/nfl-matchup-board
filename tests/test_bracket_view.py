import unittest
from html.parser import HTMLParser

from data.bracket_view import bracket_html
from data.teamref import team_name


class BracketMarkup(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.matchups = []
        self.elements = []
        self.active = None
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        self.elements.append((tag, attributes))
        if tag == "article":
            self.active = {"label": attributes["aria-label"], "text": []}

    def handle_data(self, data):
        if self.active is not None:
            self.active["text"].append(data)

    def handle_endtag(self, tag):
        if tag == "article":
            self.active["text"] = " ".join(self.active["text"])
            self.matchups.append(self.active)
            self.active = None


def standings():
    return {
        "season": 2026,
        "conferences": {
            conference: [
                {"seed": seed, "team": team, "wins": 12 - seed, "losses": seed, "ties": 0}
                for seed, team in enumerate(teams, start=1)
            ]
            for conference, teams in {
                "NFC": ["SF", "PHI", "DET", "TB", "SEA", "GB", "DAL"],
                "AFC": ["BUF", "KC", "BAL", "HOU", "LAC", "PIT", "DEN"],
            }.items()
        },
    }


class BracketViewTest(unittest.TestCase):
    def test_each_seed_has_correct_bye_or_wildcard_opponent(self):
        payload = standings()
        parsed = BracketMarkup(bracket_html(payload))
        for conference in ("NFC", "AFC"):
            teams = payload["conferences"][conference]
            bye = next(m for m in parsed.matchups if team_name(teams[0]["team"]) in m["text"])
            self.assertEqual(bye["label"], "First-round bye")
            for high, low in ((2, 7), (3, 6), (4, 5)):
                match = next(m for m in parsed.matchups if m["label"] == f"{conference} wildcard: seed {high} vs seed {low}")
                for seed in (high, low):
                    self.assertIn(team_name(teams[seed - 1]["team"]), match["text"])
                    self.assertIn(f"Seed {seed}", match["text"])
            for row in teams:
                appearances = [m for m in parsed.matchups if team_name(row["team"]) in m["text"]]
                self.assertEqual(len(appearances), 1, row["team"])

    def test_changed_seeds_and_tied_record_follow_payload(self):
        payload = standings()
        rows = payload["conferences"]["NFC"]
        rows[0]["seed"], rows[6]["seed"] = 7, 1
        rows[0].update(wins=8, losses=4, ties=1)
        parsed = BracketMarkup(bracket_html(payload))
        bye = next(m for m in parsed.matchups if team_name("DAL") in m["text"])
        self.assertEqual(bye["label"], "First-round bye")
        matchup = next(m for m in parsed.matchups if team_name("SF") in m["text"])
        self.assertEqual(matchup["label"], "NFC wildcard: seed 2 vs seed 7")
        self.assertIn("Philadelphia Eagles", matchup["text"])
        self.assertIn("Seed 7 · 8–4–1 W–L–T", matchup["text"])
        self.assertNotIn("11–1", matchup["text"])

    def test_untrusted_team_text_cannot_create_elements_or_attributes(self):
        payload = standings()
        payload["conferences"]["NFC"][0]["team"] = '<script>alert("x")</script><img src=x onerror=alert(1)>'
        parsed = BracketMarkup(bracket_html(payload))
        bye = parsed.matchups[0]
        self.assertIn('<SCRIPT>ALERT("X")</SCRIPT>', bye["text"])
        self.assertFalse(any(tag == "script" for tag, _ in parsed.elements))
        for tag, attributes in parsed.elements:
            self.assertFalse(any(key.startswith("on") for key in attributes))
            if tag == "img":
                self.assertTrue(attributes["src"].startswith("https://a.espncdn.com/i/teamlogos/nfl/500/"))


if __name__ == "__main__":
    unittest.main()
