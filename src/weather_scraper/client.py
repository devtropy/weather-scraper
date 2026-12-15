"""HTTP access to Open-Meteo: current weather (forecast API) and city lookup (geocoding API).

Both APIs are free without a key. Endpoints, the optional key and the timeout come from
`config.get_settings()`, which reads them from the environment or a `.env` file.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from weather_scraper.cities import CITIES, City
from weather_scraper.config import get_settings

# The fields we ask for. Open-Meteo returns wind speed in km/h unless told otherwise,
# while the assignment assumes m/s, so we request m/s explicitly.
CURRENT_FIELDS = ("temperature_2m", "relative_humidity_2m", "wind_speed_10m")


class WeatherAPIError(RuntimeError):
    """Raised when Open-Meteo answers with something we can't use."""


class CityNotFoundError(LookupError):
    """Raised when the geocoding API has no match for a city name."""


@dataclass(frozen=True)
class Reading:
    """One city's current conditions, in the units the API returned them."""

    city: str
    temperature_c: float
    humidity_pct: float
    wind_speed_ms: float


def make_session(retries: int = 3) -> requests.Session:
    """A session that retries transient failures (429 and 5xx) with exponential backoff."""
    retry = Retry(
        total=retries,
        backoff_factor=0.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def fetch_current_weather(cities: list[City], session: requests.Session) -> list[Reading]:
    """Fetch current weather for all cities in a single request.

    Open-Meteo accepts comma-separated coordinates and returns one result per location,
    in the same order, so N cities cost one round trip instead of N.
    """
    if not cities:
        return []
    settings = get_settings()
    params: dict[str, str | int] = {
        "latitude": ",".join(str(c["Latitude"]) for c in cities),
        "longitude": ",".join(str(c["Longitude"]) for c in cities),
        "current": ",".join(CURRENT_FIELDS),
        "wind_speed_unit": "ms",
        "temperature_unit": "celsius",
    }
    response = session.get(
        settings.forecast_url, params=settings.authenticate(params), timeout=settings.timeout_s
    )
    response.raise_for_status()
    payload: Any = response.json()

    # A single location comes back as an object, several as a list. Normalise to a list.
    results: list[dict[str, Any]] = payload if isinstance(payload, list) else [payload]
    if len(results) != len(cities):
        raise WeatherAPIError(f"asked for {len(cities)} locations, got {len(results)}")
    return [
        _parse_reading(city["City"], result) for city, result in zip(cities, results, strict=True)
    ]


def _parse_reading(name: str, result: dict[str, Any]) -> Reading:
    """Turn one location's JSON into a Reading.

    Units are checked so that a silent API change fails loudly instead of corrupting the CSV.
    """
    try:
        units = result["current_units"]
        current = result["current"]
    except KeyError as exc:
        raise WeatherAPIError(f"{name}: response has no {exc}") from exc
    if units.get("wind_speed_10m") != "m/s" or units.get("temperature_2m") != "°C":
        raise WeatherAPIError(f"{name}: unexpected units {units}")
    return Reading(
        city=name,
        temperature_c=float(current["temperature_2m"]),
        humidity_pct=float(current["relative_humidity_2m"]),
        wind_speed_ms=float(current["wind_speed_10m"]),
    )


def geocode(name: str, session: requests.Session) -> City:
    """Look up a city's coordinates by name (the assignment's bonus question).

    Takes the top match, which Open-Meteo ranks by relevance and population.
    """
    settings = get_settings()
    params: dict[str, str | int] = {"name": name, "count": 1, "language": "en", "format": "json"}
    response = session.get(
        settings.geocoding_url, params=settings.authenticate(params), timeout=settings.timeout_s
    )
    response.raise_for_status()
    matches = response.json().get("results") or []
    if not matches:
        raise CityNotFoundError(name)
    top = matches[0]
    return {
        "City": str(top["name"]),
        "Latitude": float(top["latitude"]),
        "Longitude": float(top["longitude"]),
    }


@dataclass(frozen=True)
class Resolved:
    cities: list[City]
    missing: list[str]


def resolve_cities(names: list[str], session: requests.Session) -> Resolved:
    """Map names to coordinates: predefined cities come from the dict, others from geocoding.

    No names means the predefined list. Unknown names are collected in `missing` rather than
    aborting the whole run, so one typo doesn't cost the other cities.
    """
    if not names:
        return Resolved(list(CITIES), [])
    known = {c["City"].casefold(): c for c in CITIES}
    cities: list[City] = []
    missing: list[str] = []
    for name in names:
        city = known.get(name.casefold())
        if city is None:
            try:
                city = geocode(name, session)
            except CityNotFoundError:
                missing.append(name)
                continue
        cities.append(city)
    return Resolved(cities, missing)
