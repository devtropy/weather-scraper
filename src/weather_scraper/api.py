"""Web UI and HTTP endpoints for the CSV and the charts (the assignment's "bonus plus").

    uvicorn weather_scraper.api:app --reload
    GET /                       htmx page: pick cities and ranking, see table and charts
    GET /weather.csv            processed data as a CSV download
    GET /charts/{metric}.png    temperature | humidity | wind (?download=true to save it)
    GET /weather                the same rows as JSON

Every data endpoint takes `cities` (comma-separated names; empty means the predefined list),
`sort`, `ascending` and the filters `min_temp` and `max_humidity`, so the UI's links and
images always match what's on screen.

Data is cached for a few minutes per city list: Open-Meteo updates current conditions every
15 minutes, so refetching on every request would only add latency and load.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, cast
from urllib.parse import urlencode

import pandas as pd
import requests
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates

from weather_scraper.client import (
    WeatherAPIError,
    fetch_current_weather,
    make_session,
    resolve_cities,
)
from weather_scraper.config import get_settings
from weather_scraper.plot import METRICS, render_png
from weather_scraper.processing import (
    COLUMNS,
    SORT_COLUMNS,
    SortKey,
    build_dataframe,
    filter_rows,
    rank,
    summary,
)

CACHE_TTL_S = get_settings().cache_ttl_s
CACHE_MAX_ENTRIES = 32
MAX_CITIES = 25

app = FastAPI(title="Weather scraper", version="0.2.0")
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
_session = make_session()
_lock = threading.Lock()


@dataclass(frozen=True)
class Snapshot:
    df: pd.DataFrame
    missing: list[str]
    fetched_at: float


# Keyed by the normalised city list; oldest entry evicted first once the cache is full.
_cache: OrderedDict[tuple[str, ...], Snapshot] = OrderedDict()

CitiesParam = Annotated[str, Query(description="comma-separated city names; empty = default list")]
# Filters arrive as strings because an empty HTML number input is sent as "", not omitted.
MinTempParam = Annotated[str, Query(description="keep cities at least this warm (°C)")]
MaxHumidityParam = Annotated[str, Query(description="keep cities at most this humid (%)")]


def parse_number(raw: str, name: str) -> float | None:
    """'' -> None (no limit); anything else must be a number."""
    if not raw.strip():
        return None
    try:
        return float(raw)
    except ValueError:
        raise HTTPException(422, f"{name} must be a number, got {raw!r}") from None


def parse_cities(raw: str) -> tuple[str, ...]:
    """'tokyo, Lisbon,,tokyo' -> ('tokyo', 'Lisbon'): trimmed, de-duplicated, order kept."""
    seen: dict[str, str] = {}
    for name in raw.split(","):
        name = name.strip()
        if name and name.casefold() not in seen:
            seen[name.casefold()] = name
    names = tuple(seen.values())
    if len(names) > MAX_CITIES:
        raise HTTPException(422, f"at most {MAX_CITIES} cities per request")
    return names


def load(names: tuple[str, ...]) -> Snapshot:
    """Resolve, fetch and process the cities, served from cache while fresh."""
    key = tuple(n.casefold() for n in names)
    with _lock:  # FastAPI runs sync endpoints in a thread pool, so guard the cache
        hit = _cache.get(key)
        if hit and time.monotonic() - hit.fetched_at < CACHE_TTL_S:
            _cache.move_to_end(key)
            return hit
    # Network calls happen outside the lock so one slow request doesn't block the others.
    try:
        resolved = resolve_cities(list(names), _session)
        readings = fetch_current_weather(resolved.cities, _session)
    except (requests.RequestException, WeatherAPIError) as exc:
        raise HTTPException(502, f"weather provider error: {exc}") from exc
    snap = Snapshot(build_dataframe(readings), resolved.missing, time.monotonic())
    with _lock:
        _cache[key] = snap
        _cache.move_to_end(key)
        while len(_cache) > CACHE_MAX_ENTRIES:
            _cache.popitem(last=False)
    return snap


def ranked(
    cities: str, sort: SortKey, ascending: bool, min_temp: str = "", max_humidity: str = ""
) -> tuple[pd.DataFrame, list[str]]:
    """Cached data for the city list, filtered, then ranked (the cache holds unfiltered rows)."""
    snap = load(parse_cities(cities))
    df = filter_rows(
        snap.df, parse_number(min_temp, "min_temp"), parse_number(max_humidity, "max_humidity")
    )
    return rank(df, by=sort, ascending=ascending), snap.missing


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "index.html", {"sort_keys": list(SORT_COLUMNS), "metrics": list(METRICS)}
    )


@app.get("/results", response_class=HTMLResponse)
def results(
    request: Request,
    cities: CitiesParam = "",
    sort: SortKey = "temperature",
    ascending: bool = False,
    min_temp: MinTempParam = "",
    max_humidity: MaxHumidityParam = "",
) -> HTMLResponse:
    """The htmx fragment: summary, table, charts and CSV link for the current form values."""
    try:
        df, missing = ranked(cities, sort, ascending, min_temp, max_humidity)
    except HTTPException as exc:
        return templates.TemplateResponse(
            request, "_error.html", {"message": exc.detail}, status_code=200
        )
    # Same parameters for the CSV link and the chart images, so they show what the table shows.
    query = urlencode(
        {
            "cities": cities,
            "sort": sort,
            "ascending": str(ascending).lower(),
            "min_temp": min_temp,
            "max_humidity": max_humidity,
        }
    )
    context = {
        "columns": ["Rank", *COLUMNS],
        "rows": df.to_dict("records"),
        "missing": missing,
        "summary": summary(df) if not df.empty else {},
        "metrics": list(METRICS),
        "query": query,
        "sort_column": SORT_COLUMNS[sort],
    }
    return templates.TemplateResponse(request, "_results.html", context)


@app.get("/weather")
def weather(
    cities: CitiesParam = "",
    sort: SortKey = "temperature",
    ascending: bool = False,
    min_temp: MinTempParam = "",
    max_humidity: MaxHumidityParam = "",
) -> list[dict[str, Any]]:
    df, _ = ranked(cities, sort, ascending, min_temp, max_humidity)
    return cast(list[dict[str, Any]], df.to_dict("records"))  # column labels are all str


@app.get("/weather.csv")
def weather_csv(
    cities: CitiesParam = "",
    sort: SortKey = "temperature",
    ascending: bool = False,
    min_temp: MinTempParam = "",
    max_humidity: MaxHumidityParam = "",
) -> Response:
    df, _ = ranked(cities, sort, ascending, min_temp, max_humidity)
    return Response(
        content=df.to_csv(index=False),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="weather_data.csv"'},
    )


@app.get("/charts/{metric}.png")
def chart(
    metric: str,
    cities: CitiesParam = "",
    min_temp: MinTempParam = "",
    max_humidity: MaxHumidityParam = "",
    download: bool = False,
) -> Response:
    """A bar chart as PNG; `download=true` makes browsers save it instead of showing it."""
    if metric not in METRICS:
        raise HTTPException(404, f"unknown metric {metric!r}; use one of {sorted(METRICS)}")
    # The chart sorts its own bars, so the ranking parameters don't matter here.
    df, _ = ranked(cities, "temperature", False, min_temp, max_humidity)
    if df.empty:
        raise HTTPException(404, "no cities to plot")
    headers = {"Content-Disposition": f'attachment; filename="{metric}.png"'} if download else None
    return Response(render_png(df, metric), media_type="image/png", headers=headers)
