import base64
import xml.etree.ElementTree as ET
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
        self.visible_text = []
        self.in_style = False
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        self.elements.append((tag, attributes))
        if tag == "style":
            self.in_style = True
        if tag == "img" and attributes.get("src", "").startswith("data:image/svg+xml;base64,"):
            vector = ET.fromstring(base64.b64decode(attributes["src"].split(",", 1)[1]))
            self.visible_text.extend(vector.itertext())
        if tag == "article":
            self.active = {"label": attributes["aria-label"], "text": [], "teams": []}
        elif self.active is not None and "br-team" in attributes.get("class", "").split():
            self.active["teams"].append(attributes["aria-label"])

    def handle_data(self, data):
        if not self.in_style:
            self.visible_text.append(data)
        if self.active is not None:
            self.active["text"].append(data)

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False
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
            bye = next(m for m in parsed.matchups if any(team_name(teams[0]["team"]) in team for team in m["teams"]))
            self.assertEqual(bye["label"], "First-round bye")
            for high, low in ((2, 7), (3, 6), (4, 5)):
                match = next(m for m in parsed.matchups if m["label"] == f"{conference} wildcard: seed {high} vs seed {low}")
                for seed in (high, low):
                    self.assertTrue(any(f'{team_name(teams[seed - 1]["team"])}, seed {seed},' in team for team in match["teams"]))
            for row in teams:
                appearances = [m for m in parsed.matchups if any(team_name(row["team"]) in team for team in m["teams"])]
                self.assertEqual(len(appearances), 1, row["team"])

    def test_changed_seeds_and_tied_record_follow_payload(self):
        payload = standings()
        rows = payload["conferences"]["NFC"]
        rows[0]["seed"], rows[6]["seed"] = 7, 1
        rows[0].update(wins=8, losses=4, ties=1)
        parsed = BracketMarkup(bracket_html(payload))
        bye = next(m for m in parsed.matchups if any(team_name("DAL") in team for team in m["teams"]))
        self.assertEqual(bye["label"], "First-round bye")
        matchup = next(m for m in parsed.matchups if any(team_name("SF") in team for team in m["teams"]))
        self.assertEqual(matchup["label"], "NFC wildcard: seed 2 vs seed 7")
        self.assertIn("Eagles", matchup["text"])
        self.assertTrue(any("San Francisco 49ers, seed 7, 8–4–1" == team for team in matchup["teams"]))
        self.assertIn("8–4–1", matchup["text"])
        self.assertNotIn("11–1", matchup["text"])

    def test_visible_graphic_omits_legends_and_future_round_explanations(self):
        parsed = BracketMarkup(bracket_html(standings()))
        text = " ".join(parsed.visible_text)
        for removed in ("W–L", "TBD", "Reseeded", "Divisional winners", "lowest remaining", "PLAYOFF BRACKET"):
            self.assertNotIn(removed, text)
        self.assertIn("FIRST-ROUND BYE", text)
        self.assertIn("SUPER BOWL", text)
        labels = [part.strip() for part in parsed.visible_text]
        for conference in ("NFC", "AFC"):
            self.assertEqual(labels.count(conference), 1)
        self.assertNotIn("N", labels)
        self.assertNotIn("A", labels)

    def test_untrusted_team_text_cannot_create_elements_or_attributes(self):
        payload = standings()
        payload["conferences"]["NFC"][0]["team"] = '<script>alert("x")</script><img src=x onerror=alert(1)>'
        parsed = BracketMarkup(bracket_html(payload))
        bye = parsed.matchups[0]
        self.assertIn('<SCRIPT>ALERT("X")</SCRIPT>', bye["teams"][0])
        self.assertFalse(any(tag == "script" for tag, _ in parsed.elements))
        for tag, attributes in parsed.elements:
            self.assertFalse(any(key.startswith("on") for key in attributes))
            if tag == "img" and not attributes["src"].startswith("data:image/svg+xml;base64,"):
                self.assertTrue(attributes["src"].startswith("https://a.espncdn.com/i/teamlogos/nfl/500/"))


if __name__ == "__main__":
    unittest.main()
