import unittest
from datetime import date
from unittest.mock import Mock, patch

import polars as pl

from data import io, weather


class WeatherRegressions(unittest.TestCase):
    def setUp(self):
        weather._FORECAST_CACHE.clear()
        weather._FORECAST_CACHE_TIMES.clear()

    def test_forecast_cache_expires_after_five_minutes(self):
        clock = [100.0]
        responses = []
        for temperature in (61.0, 72.0):
            response = Mock()
            response.json.return_value = {
                "hourly": {
                    "time": ["2026-09-13T13:00"],
                    "temperature_2m": [temperature],
                }
            }
            responses.append(response)

        with patch("time.time", side_effect=lambda: clock[0]):
            with patch.object(weather.httpx, "get", side_effect=responses) as request:
                with io.source_snapshot() as status:
                    first = weather._fetch_forecast(40.0, -75.0, date(2026, 9, 13))
                    clock[0] = 399.0
                    cached = weather._fetch_forecast(40.0, -75.0, date(2026, 9, 13))
                    clock[0] = 401.0
                    refreshed = weather._fetch_forecast(40.0, -75.0, date(2026, 9, 13))
                    io._record_source_warning("weather failure")

        self.assertEqual(first["temperature_2m"], [61.0])
        self.assertEqual(cached["temperature_2m"], [61.0])
        self.assertEqual(refreshed["temperature_2m"], [72.0])
        self.assertEqual(status.oldest_at, 100.0)
        self.assertEqual(status.warnings, ["weather failure"])
        self.assertEqual(request.call_count, 2)

    def test_weather_workers_inherit_snapshot_context(self):
        games = pl.DataFrame([{
            "game_id": "g1", "venue": "outdoor", "stadium_id": "ATL97",
            "gameday": date(2026, 9, 13), "gametime": "13:00",
        }])
        def fetch(*args):
            self.assertIsNotNone(io._ACTIVE_SNAPSHOT.get())
            return {"time": ["2026-09-13T13:00"]}
        with patch.object(weather, "_fetch_forecast", side_effect=fetch):
            with io.source_snapshot() as status:
                weather.weather_for_games(games)
        self.assertIsNotNone(status)
    def test_non_object_json_payload_returns_none(self):
        response = Mock()
        response.json.return_value = []

        with patch.object(weather.httpx, "get", return_value=response):
            result = weather._fetch_forecast(40.0, -75.0, date(2026, 9, 13))

        self.assertIsNone(result)
        response.raise_for_status.assert_called_once_with()

    def test_object_payload_returns_hourly_forecast(self):
        hourly = {"time": ["2026-09-13T13:00"], "temperature_2m": [72.0]}
        response = Mock()
        response.json.return_value = {"hourly": hourly}

        with patch.object(weather.httpx, "get", return_value=response):
            result = weather._fetch_forecast(40.0, -75.0, date(2026, 9, 13))

        self.assertEqual(result, hourly)

    def test_completed_outdoor_game_keeps_observed_values_and_adds_precipitation(self):
        games = pl.DataFrame(
            [
                {
                    "game_id": "2026_01_BUF_KC",
                    "venue": "outdoor",
                    "home_score": 24,
                    "temp": 61.0,
                    "wind": 7.0,
                    "stadium_id": "ATL97",
                    "gameday": date(2026, 9, 13),
                    "gametime": "13:00",
                }
            ]
        )
        hourly = {
            "time": ["2026-09-13T13:00"],
            "temperature_2m": [59.0],
            "wind_speed_10m": [9.0],
            "rain": [0.06],
            "snowfall": [0.0],
        }

        with patch.object(weather, "_fetch_forecast", return_value=hourly):
            row = weather.weather_for_games(games).row(0, named=True)

        self.assertEqual(row["temp_f"], 61.0)
        self.assertEqual(row["wind_mph"], 7.0)
        self.assertEqual(row["rain_in"], 0.06)
        self.assertEqual(row["snow_in"], 0.0)

if __name__ == "__main__":
    unittest.main()
