"""Command-line entry point: pick cities, fetch, process, display, save.

weather-scraper                         # the 10 predefined cities
weather-scraper "Lisbon" "Buenos Aires" # any cities, looked up by name
weather-scraper --interactive           # type city names at a prompt
weather-scraper --min-temp 20           # only cities at 20 °C or warmer
"""

from __future__ import annotations

import argparse
import logging
import sys
from importlib.metadata import version
from pathlib import Path
from typing import cast

import pandas as pd
import requests

from weather_scraper.client import (
    WeatherAPIError,
    fetch_current_weather,
    make_session,
    resolve_cities,
)
from weather_scraper.plot import METRICS, bar_chart
from weather_scraper.processing import (
    SORT_COLUMNS,
    SortKey,
    build_dataframe,
    export_csv,
    filter_rows,
    rank,
    summary,
)

log = logging.getLogger("weather_scraper")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="weather-scraper",  # same name under `python -m weather_scraper`
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Settings (optional): OPEN_METEO_API_KEY, WEATHER_TIMEOUT, WEATHER_CACHE_TTL "
        "in the environment or a .env file; durations in seconds. See .env.example.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {version(__package__)}")
    parser.add_argument("cities", nargs="*", help="city names; omit to use the predefined list")
    parser.add_argument("-i", "--interactive", action="store_true", help="prompt for city names")
    parser.add_argument(
        "--sort",
        choices=list(SORT_COLUMNS),
        default="temperature",
        help="ranking metric (default: temperature)",
    )
    parser.add_argument(
        "--ascending", action="store_true", help="rank lowest first (default: highest)"
    )
    parser.add_argument(
        "--min-temp", type=float, metavar="C", help="keep cities at least this warm (°C)"
    )
    parser.add_argument(
        "--max-humidity", type=float, metavar="PCT", help="keep cities at most this humid (%%)"
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("output/weather_data.csv"),
        metavar="CSV",
        help="where to save the CSV; charts go next to it (default: %(default)s)",
    )
    parser.add_argument("--no-charts", action="store_true", help="skip the PNG charts")
    return parser.parse_args(argv)


def prompt_for_cities() -> list[str]:
    raw = input("Cities, comma-separated (Enter for the predefined list): ")
    return [name.strip() for name in raw.split(",") if name.strip()]


def run(
    names: list[str],
    sort: SortKey,
    ascending: bool,
    output: Path,
    charts: bool,
    session: requests.Session | None = None,
    min_temp_c: float | None = None,
    max_humidity: float | None = None,
) -> pd.DataFrame:
    """The whole pipeline, separated from argument parsing so tests and the API can call it."""
    session = session or make_session()
    resolved = resolve_cities(names, session)
    for name in resolved.missing:
        log.warning("No coordinates found for %r, skipping it", name)
    cities = resolved.cities
    if not cities:
        raise SystemExit("No valid cities to fetch.")

    readings = fetch_current_weather(cities, session)
    # Filter before ranking, so ranks run 1..N over the cities that are kept.
    df = filter_rows(build_dataframe(readings), min_temp_c, max_humidity)
    df = rank(df, by=sort, ascending=ascending)

    export_csv(df, output)
    if charts and not df.empty:
        for metric in METRICS:
            bar_chart(df, metric, output.parent / f"{metric}.png")
    return df


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = parse_args(argv)
    names: list[str] = args.cities
    if args.interactive:
        names = prompt_for_cities()

    try:
        df = run(
            names,
            cast(SortKey, args.sort),
            args.ascending,
            args.output,
            charts=not args.no_charts,
            min_temp_c=args.min_temp,
            max_humidity=args.max_humidity,
        )
    except (requests.RequestException, WeatherAPIError) as exc:
        log.error("Could not fetch weather data: %s", exc)
        return 1

    if df.empty:
        print(f"No cities match the filters. Saved an empty {args.output}")
        return 0
    with pd.option_context("display.width", 120, "display.max_columns", None):
        print(df.to_string(index=False))
    print()
    for label, value in summary(df).items():
        print(f"{label:>16}: {value}")
    print(f"\nSaved {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
