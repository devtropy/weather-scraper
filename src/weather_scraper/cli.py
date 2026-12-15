"""Command-line entry point: pick cities, fetch, process, display, save.

weather-scraper                         # the 10 predefined cities
weather-scraper "Lisbon" "Buenos Aires" # any cities, looked up by name
weather-scraper --interactive           # type city names at a prompt
"""

from __future__ import annotations

import argparse
import logging
import sys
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
    rank,
    summary,
)

log = logging.getLogger("weather_scraper")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("cities", nargs="*", help="city names; omit to use the predefined list")
    parser.add_argument("-i", "--interactive", action="store_true", help="prompt for city names")
    parser.add_argument(
        "--sort", choices=list(SORT_COLUMNS), default="temperature", help="ranking metric"
    )
    parser.add_argument("--ascending", action="store_true", help="rank lowest first")
    parser.add_argument("-o", "--output", type=Path, default=Path("output/weather_data.csv"))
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
    df = rank(build_dataframe(readings), by=sort, ascending=ascending)

    export_csv(df, output)
    if charts:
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
        df = run(names, cast(SortKey, args.sort), args.ascending, args.output, not args.no_charts)
    except (requests.RequestException, WeatherAPIError) as exc:
        log.error("Could not fetch weather data: %s", exc)
        return 1

    with pd.option_context("display.width", 120, "display.max_columns", None):
        print(df.to_string(index=False))
    print()
    for label, value in summary(df).items():
        print(f"{label:>16}: {value}")
    print(f"\nSaved {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
