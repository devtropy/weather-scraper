from typing import Any

import pytest

from weather_scraper.cities import CITIES
from weather_scraper.client import (
    CityNotFoundError,
    WeatherAPIError,
    fetch_current_weather,
    geocode,
    resolve_cities,
)


class FakeResponse:
    def __init__(self, payload: Any) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        pass

    def json(self) -> Any:
        return self.payload


class FakeSession:
    """Stands in for requests.Session: records calls and returns a canned payload."""

    def __init__(self, payload: Any) -> None:
        self.payload = payload
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, params: dict[str, Any], timeout: float) -> FakeResponse:
        self.calls.append({"url": url, "params": params, "timeout": timeout})
        return FakeResponse(self.payload)


def location(temp: float, humidity: float, wind: float, wind_unit: str = "m/s") -> dict[str, Any]:
    return {
        "current_units": {
            "temperature_2m": "°C",
            "relative_humidity_2m": "%",
            "wind_speed_10m": wind_unit,
        },
        "current": {
            "temperature_2m": temp,
            "relative_humidity_2m": humidity,
            "wind_speed_10m": wind,
        },
    }


def test_fetch_batches_all_cities_in_one_request() -> None:
    session = FakeSession([location(i, 50, 1) for i in range(len(CITIES))])
    readings = fetch_current_weather(list(CITIES), session)  # type: ignore[arg-type]
    assert len(session.calls) == 1
    params = session.calls[0]["params"]
    assert params["wind_speed_unit"] == "ms"
    assert params["latitude"].count(",") == len(CITIES) - 1
    assert [r.city for r in readings] == [c["City"] for c in CITIES]
    assert readings[3].temperature_c == 3.0


def test_single_city_object_response_is_normalised() -> None:
    session = FakeSession(location(21.5, 40, 2.5))
    (reading,) = fetch_current_weather([CITIES[0]], session)  # type: ignore[arg-type]
    assert reading.city == "New York" and reading.wind_speed_ms == 2.5


def test_unexpected_units_fail_loudly() -> None:
    session = FakeSession(location(21.5, 40, 9.0, wind_unit="km/h"))
    with pytest.raises(WeatherAPIError, match="unexpected units"):
        fetch_current_weather([CITIES[0]], session)  # type: ignore[arg-type]


def test_count_mismatch_is_an_error() -> None:
    session = FakeSession([location(1, 1, 1)])
    with pytest.raises(WeatherAPIError, match="asked for 2"):
        fetch_current_weather(list(CITIES[:2]), session)  # type: ignore[arg-type]


def test_no_cities_makes_no_request() -> None:
    session = FakeSession([])
    assert fetch_current_weather([], session) == []  # type: ignore[arg-type]
    assert session.calls == []


def test_geocode_takes_top_match() -> None:
    session = FakeSession({"results": [{"name": "Lisbon", "latitude": 38.72, "longitude": -9.13}]})
    assert geocode("lisbon", session) == {"City": "Lisbon", "Latitude": 38.72, "Longitude": -9.13}  # type: ignore[arg-type]


def test_geocode_without_results_raises() -> None:
    session = FakeSession({"generationtime_ms": 0.1})
    with pytest.raises(CityNotFoundError):
        geocode("Atlantis", session)  # type: ignore[arg-type]


def test_resolve_uses_predefined_coordinates_then_geocodes() -> None:
    session = FakeSession({"results": [{"name": "Lisbon", "latitude": 38.72, "longitude": -9.13}]})
    resolved = resolve_cities(["tokyo", "Lisbon"], session)  # type: ignore[arg-type]
    assert [c["City"] for c in resolved.cities] == ["Tokyo", "Lisbon"]
    assert len(session.calls) == 1  # only Lisbon needed the geocoding API
    assert resolved.missing == []


def test_resolve_collects_missing_names() -> None:
    resolved = resolve_cities(["Atlantis"], FakeSession({}))  # type: ignore[arg-type]
    assert resolved.cities == [] and resolved.missing == ["Atlantis"]


def test_resolve_defaults_to_predefined_list() -> None:
    assert resolve_cities([], FakeSession({})).cities == list(CITIES)  # type: ignore[arg-type]


def test_response_without_current_block_fails_loudly() -> None:
    with pytest.raises(WeatherAPIError, match="has no 'current'"):
        fetch_current_weather([CITIES[0]], FakeSession({"current_units": {}}))  # type: ignore[arg-type]
