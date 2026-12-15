import pandas as pd
import pytest

from weather_scraper.client import Reading
from weather_scraper.processing import (
    HUMIDITY,
    TEMP_F,
    WIND_MPH,
    build_dataframe,
    celsius_to_fahrenheit,
    filter_rows,
    ms_to_mph,
    rank,
    summary,
)

READINGS = [
    Reading("New York", 10.0, 80.0, 5.0),
    Reading("Tokyo", 15.0, 60.0, 3.0),
    Reading("London", 12.0, 70.0, 4.0),
]


@pytest.mark.parametrize(("c", "f"), [(0, 32), (100, 212), (-40, -40), (12, 53.6)])
def test_celsius_to_fahrenheit(c: float, f: float) -> None:
    assert celsius_to_fahrenheit(c) == pytest.approx(f)


def test_ms_to_mph() -> None:
    assert ms_to_mph(1) == pytest.approx(2.236936, rel=1e-6)


def test_build_dataframe_matches_assignment_example() -> None:
    df = build_dataframe(READINGS)
    # The assignment's example rows: (C, F, mph) = (10, 50, 11.2), (15, 59, 6.7), (12, 53.6, 8.9)
    assert df[TEMP_F].tolist() == [50.0, 59.0, 53.6]
    assert df[WIND_MPH].tolist() == [11.2, 6.7, 8.9]


def test_rank_by_humidity_ascending() -> None:
    ranked = rank(build_dataframe(READINGS), by="humidity", ascending=True)
    assert ranked["City"].tolist() == ["Tokyo", "London", "New York"]
    assert ranked["Rank"].tolist() == [1, 2, 3]
    assert ranked[HUMIDITY].is_monotonic_increasing


def test_rank_ties_share_rank() -> None:
    tied = [
        Reading("A", 20.0, 50.0, 1.0),
        Reading("B", 20.0, 40.0, 1.0),
        Reading("C", 5.0, 30.0, 1.0),
    ]
    ranked = rank(build_dataframe(tied), by="temperature")
    assert ranked["Rank"].tolist() == [1, 1, 3]


def test_summary_picks_extremes() -> None:
    s = summary(build_dataframe(READINGS))
    assert s["Hottest"].startswith("Tokyo")
    assert s["Lowest humidity"].startswith("Tokyo")
    assert s["Windiest"].startswith("New York")


def test_empty_readings_give_empty_frame() -> None:
    df = build_dataframe([])
    assert isinstance(df, pd.DataFrame) and df.empty


def test_filter_rows_applies_every_threshold() -> None:
    df = build_dataframe(
        [Reading("Hot dry", 30, 20, 1), Reading("Hot wet", 30, 90, 1), Reading("Cold", 5, 20, 1)]
    )
    assert list(filter_rows(df, min_temp_c=20)["City"]) == ["Hot dry", "Hot wet"]
    assert list(filter_rows(df, min_temp_c=20, max_humidity=50)["City"]) == ["Hot dry"]
    assert len(filter_rows(df)) == 3  # no thresholds, no filtering
