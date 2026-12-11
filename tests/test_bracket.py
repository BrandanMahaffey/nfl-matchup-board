import copy
import json
import unittest
from unittest.mock import patch

import httpx

from data import bracket, io
from data.io import DataLoadError
from data.teamref import canonical, division


ORDERS = {
    "AFC": ["BUF", "DEN", "JAX", "PIT", "KC", "CIN", "NE", "CLE", "HOU", "LV", "NYJ", "BAL", "IND", "TEN", "LAC", "MIA"],
    "NFC": ["SF", "CHI", "NYG", "CAR", "DET", "MIN", "GB", "SEA", "LA", "WAS", "DAL", "TB", "PHI", "ARI", "ATL", "NO"],
}


def feed_fixture():
    payload = {"children": []}
    for conference, teams in ORDERS.items():
        groups = {f"{conference} {name}": [] for name in ("East", "North", "South", "West")}
        for seed, team in enumerate(teams, 1):
            wins, losses, ties = {
                "NYG": (7, 4, 1), "CAR": (6, 6, 0), "DET": (9, 3, 0),
                "MIN": (9, 3, 0), "DEN": (9, 3, 0), "KC": (9, 3, 0),
                "WAS": (5, 6, 1),
            }.get(team, (max(0, 12 - seed), min(12, seed), 0))
            entry = {"team": {"abbreviation": {"LA": "LAR", "WAS": "WSH"}.get(team, team)},
                     "stats": [{"name": name, "value": value} for name, value in
                               (("playoffSeed", seed), ("wins", wins), ("losses", losses), ("ties", ties))]}
            groups[division(team)].append(entry)
        payload["children"].append({
            "name": "American Football Conference" if conference == "AFC" else "National Football Conference",
            "abbreviation": conference,
            "children": [{"name": name, "abbreviation": name.split()[-1].upper(),
                          "standings": {"season": 2026, "seasonType": 2, "entries": list(reversed(entries))}}
                         for name, entries in reversed(list(groups.items()))],
        })
    payload["children"].reverse()
    return payload


def entry_for(payload, team):
    return next(entry for conference in payload["children"] for group in conference["children"]
                for entry in group["standings"]["entries"]
                if canonical(entry["team"]["abbreviation"]) == team)


def set_stat(payload, team, name, value):
    next(stat for stat in entry_for(payload, team)["stats"] if stat["name"] == name)["value"] = value


class BracketLoaderTests(unittest.TestCase):
    def test_published_seeds_not_wins_determine_field_and_division_priority(self):
        with patch.object(bracket, "load_json", return_value=feed_fixture()):
            result = bracket.load_bracket(2026)
        for conference, teams in ORDERS.items():
            self.assertEqual([row["team"] for row in result["conferences"][conference]], teams[:7])
        nfc = result["conferences"]["NFC"]
        self.assertEqual((nfc[3]["team"], nfc[3]["wins"]), ("CAR", 6))
        self.assertEqual((nfc[4]["team"], nfc[4]["wins"]), ("DET", 9))
        self.assertEqual((nfc[2]["wins"], nfc[2]["losses"], nfc[2]["ties"]), (7, 4, 1))

    def test_aliases_are_normalized_when_they_enter_the_playoff_field(self):
        payload = feed_fixture()
        set_stat(payload, "LA", "playoffSeed", 7)
        set_stat(payload, "GB", "playoffSeed", 9)
        set_stat(payload, "WAS", "playoffSeed", 6)
        set_stat(payload, "MIN", "playoffSeed", 10)
        with patch.object(bracket, "load_json", return_value=payload):
            teams = [row["team"] for row in bracket.load_bracket(2026)["conferences"]["NFC"]]
        self.assertEqual(teams[-2:], ["WAS", "LA"])

    def test_new_fetch_updates_bye_and_records_without_rebuilding_graphic(self):
        before = feed_fixture()
        after = copy.deepcopy(before)
        set_stat(after, "SF", "playoffSeed", 2)
        set_stat(after, "CHI", "playoffSeed", 1)
        set_stat(after, "CHI", "wins", 12)
        with patch.object(bracket, "load_json", side_effect=[before, after]):
            first = bracket.load_bracket(2026)
            second = bracket.load_bracket(2026)
        self.assertEqual(first["conferences"]["NFC"][0]["team"], "SF")
        self.assertEqual(second["conferences"]["NFC"][0]["team"], "CHI")
        self.assertEqual(second["conferences"]["NFC"][0]["wins"], 12)

    def test_invalid_feed_is_rejected_instead_of_fabricating_a_bracket(self):
        for case in ("season", "postseason", "duplicate_seed", "missing_seed", "fractional_seed", "negative_record", "unknown_team", "invalid_team_type", "missing_team", "division_leaders"):
            with self.subTest(case=case):
                payload = feed_fixture()
                standings = payload["children"][0]["children"][0]["standings"]
                if case == "season":
                    standings["season"] = 2025
                elif case == "postseason":
                    standings["seasonType"] = 3
                elif case == "duplicate_seed":
                    set_stat(payload, "CHI", "playoffSeed", 1)
                elif case == "missing_seed":
                    entry_for(payload, "SF")["stats"] = [s for s in entry_for(payload, "SF")["stats"] if s["name"] != "playoffSeed"]
                elif case == "fractional_seed":
                    set_stat(payload, "SF", "playoffSeed", 1.5)
                elif case == "negative_record":
                    set_stat(payload, "SF", "wins", -1)
                elif case in ("unknown_team", "invalid_team_type"):
                    entry_for(payload, "SF")["team"]["abbreviation"] = "XXX" if case == "unknown_team" else 1
                elif case == "missing_team":
                    standings["entries"].pop()
                else:
                    set_stat(payload, "MIN", "playoffSeed", 4)
                    set_stat(payload, "CAR", "playoffSeed", 6)
                with patch.object(bracket, "load_json", return_value=payload):
                    with self.assertRaisesRegex(DataLoadError, "Invalid ESPN bracket standings"):
                        bracket.load_bracket(2026)


class JsonSourceTests(unittest.TestCase):
    def test_snapshot_reuses_one_json_fetch_and_records_actual_request_time(self):
        url = "https://example.com/standings"
        response = httpx.Response(200, json={"seed": 1}, request=httpx.Request("GET", url))
        with patch.object(io.httpx, "get", return_value=response) as fetch:
            with io.source_snapshot() as status:
                status.oldest_at = 9999999999
                with patch.object(io.time, "time", return_value=123):
                    first = io.load_json(url)
                    second = io.load_json(url)
                self.assertIs(first, second)
                self.assertEqual(status.oldest_at, 123)
        self.assertEqual(first, {"seed": 1})
        fetch.assert_called_once()

    def test_malformed_json_is_a_typed_source_failure(self):
        with io.source_snapshot() as status:
            with patch.object(io, "_fetch", return_value=b"not JSON"):
                with self.assertRaisesRegex(DataLoadError, "invalid JSON") as failure:
                    io.load_json("https://example.com/standings")
        self.assertIsInstance(failure.exception.__cause__, json.JSONDecodeError)
        self.assertTrue(any("invalid JSON" in warning for warning in status.warnings))


if __name__ == "__main__":
    unittest.main()
