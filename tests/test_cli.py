from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from weather_scraper import cli
from weather_scraper.cities import CITIES


class FakeResponse:
    def __init__(self, payload: Any) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        pass

    def json(self) -> Any:
        return self.payload


class FakeSession:
    """Answers the forecast call with one location per requested latitude."""

    def get(self, url: str, params: dict[str, Any], timeout: float) -> FakeResponse:
        count = str(params["latitude"]).count(",") + 1
        units = {"temperature_2m": "°C", "relative_humidity_2m": "%", "wind_speed_10m": "m/s"}
        return FakeResponse(
            [
                {
                    "current_units": units,
                    "current": {
                        "temperature_2m": 10.0 + i,
                        "relative_humidity_2m": 50.0 + i,
                        "wind_speed_10m": 1.0,
                    },
                }
                for i in range(count)
            ]
        )


@pytest.fixture(autouse=True)
def fake_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "make_session", FakeSession)


def test_main_writes_csv_and_charts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "weather_data.csv"
    assert cli.main(["-o", str(out)]) == 0
    df = pd.read_csv(out)
    assert len(df) == len(CITIES) and df["Rank"].tolist() == list(range(1, 11))
    assert df.iloc[0]["City"] == CITIES[-1]["City"]  # warmest is the last city in the fake
    charts = {p.name for p in tmp_path.glob("*.png")}
    assert charts == {"temperature.png", "humidity.png", "wind.png"}
    printed = capsys.readouterr().out
    assert "Hottest" in printed and f"Saved {out}" in printed


def test_filters_and_sorting(tmp_path: Path) -> None:
    out = tmp_path / "w.csv"
    args = ["--min-temp", "15", "--max-humidity", "58", "--sort", "humidity", "--ascending"]
    assert cli.main([*args, "--no-charts", "-o", str(out)]) == 0
    df = pd.read_csv(out)
    assert df["Temperature (C)"].min() >= 15 and df["Humidity (%)"].max() <= 58
    assert df["Humidity (%)"].is_monotonic_increasing
    assert not list(tmp_path.glob("*.png"))


def test_no_city_passes_the_filter(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--min-temp", "99", "-o", str(tmp_path / "w.csv")]) == 0
    assert "No cities match the filters" in capsys.readouterr().out


def test_interactive_prompt(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("builtins.input", lambda _: "Tokyo, , London")
    assert cli.main(["-i", "--no-charts", "-o", str(tmp_path / "w.csv")]) == 0
    assert pd.read_csv(tmp_path / "w.csv")["City"].tolist() == ["London", "Tokyo"]


def test_network_error_exits_1(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import requests

    def boom(*args: Any, **kwargs: Any) -> None:
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(cli, "fetch_current_weather", boom)
    assert cli.main(["-o", str(tmp_path / "w.csv")]) == 1


def test_only_unknown_cities_stops_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    from weather_scraper.client import Resolved

    monkeypatch.setattr(cli, "resolve_cities", lambda names, s: Resolved([], ["Atlantis"]))
    with pytest.raises(SystemExit, match="No valid cities"):
        cli.main(["Atlantis"])


def test_python_dash_m_entry_point(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import runpy

    argv = ["weather_scraper", "--no-charts", "-o", str(tmp_path / "w.csv")]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as exit_:
        runpy.run_module("weather_scraper", run_name="__main__")
    assert exit_.value.code == 0 and (tmp_path / "w.csv").exists()


def test_help_and_version(capsys: pytest.CaptureFixture[str]) -> None:
    for flag in ("--help", "--version"):
        with pytest.raises(SystemExit) as exit_:
            cli.main([flag])
        assert exit_.value.code == 0
    out = capsys.readouterr().out
    assert "usage: weather-scraper" in out and "--min-temp" in out and "WEATHER_TIMEOUT" in out
    assert out.strip().endswith("weather-scraper 0.1.0")
