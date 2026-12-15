"""Unit conversions, the DataFrame build, ranking and CSV export."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Literal

import pandas as pd

from weather_scraper.client import Reading

# 1 m/s = 3600 / 1609.344 mph (exact: the international mile is 1609.344 m).
MS_TO_MPH = 3600 / 1609.344

# Column names match the assignment's example output.
CITY = "City"
TEMP_C = "Temperature (C)"
TEMP_F = "Temperature (F)"
HUMIDITY = "Humidity (%)"
WIND_MS = "Wind Speed (m/s)"
WIND_MPH = "Wind Speed (mph)"
COLUMNS = [CITY, TEMP_C, TEMP_F, HUMIDITY, WIND_MS, WIND_MPH]

SortKey = Literal["temperature", "humidity", "wind"]
SORT_COLUMNS: dict[SortKey, str] = {"temperature": TEMP_C, "humidity": HUMIDITY, "wind": WIND_MS}


def celsius_to_fahrenheit(celsius: float) -> float:
    return celsius * 9 / 5 + 32


def ms_to_mph(speed_ms: float) -> float:
    return speed_ms * MS_TO_MPH


def build_dataframe(readings: Sequence[Reading]) -> pd.DataFrame:
    """One row per city, with the derived Fahrenheit and mph columns added."""
    df = pd.DataFrame(
        {
            CITY: [r.city for r in readings],
            TEMP_C: [r.temperature_c for r in readings],
            HUMIDITY: [r.humidity_pct for r in readings],
            WIND_MS: [r.wind_speed_ms for r in readings],
        }
    )
    # Same formulas as the scalar helpers, applied per column. One decimal, like the example.
    df[TEMP_F] = df[TEMP_C].map(celsius_to_fahrenheit).round(1)
    df[WIND_MPH] = df[WIND_MS].map(ms_to_mph).round(1)
    return df[COLUMNS]


def filter_rows(
    df: pd.DataFrame, min_temp_c: float | None = None, max_humidity: float | None = None
) -> pd.DataFrame:
    """Keep the cities that pass every threshold given; None means no limit on that metric."""
    keep = pd.Series(True, index=df.index)
    if min_temp_c is not None:
        keep &= df[TEMP_C] >= min_temp_c
    if max_humidity is not None:
        keep &= df[HUMIDITY] <= max_humidity
    return df[keep]


def rank(df: pd.DataFrame, by: SortKey = "temperature", ascending: bool = False) -> pd.DataFrame:
    """Sort by the chosen metric and add a 1-based Rank column (ties share the best rank)."""
    column = SORT_COLUMNS[by]
    ranked = df.sort_values(column, ascending=ascending, kind="stable").reset_index(drop=True)
    ranked.insert(0, "Rank", ranked[column].rank(ascending=ascending, method="min").astype(int))
    return ranked


def summary(df: pd.DataFrame) -> dict[str, str]:
    """The extremes worth printing: hottest, coldest, most humid, driest, windiest."""

    def city_at(column: str, largest: bool) -> str:
        idx = df[column].idxmax() if largest else df[column].idxmin()
        return f"{str(df.at[idx, CITY])} ({str(df.at[idx, column])})"

    return {
        "Hottest": city_at(TEMP_C, True),
        "Coldest": city_at(TEMP_C, False),
        "Most humid": city_at(HUMIDITY, True),
        "Lowest humidity": city_at(HUMIDITY, False),
        "Windiest": city_at(WIND_MS, True),
    }


def export_csv(df: pd.DataFrame, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    return path
