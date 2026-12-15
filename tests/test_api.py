from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from weather_scraper import api
from weather_scraper.cities import City
from weather_scraper.client import Reading, Resolved

WEATHER = {"Tokyo": (15.0, 60.0, 3.0), "London": (12.0, 70.0, 4.0), "Lisbon": (18.0, 55.0, 2.0)}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """App with the network faked: known names resolve, anything else is 'missing'."""

    def fake_resolve(names: list[str], session: object) -> Resolved:
        names = names or ["Tokyo", "London"]
        found = [n for n in names if n in WEATHER]
        cities: list[City] = [{"City": n, "Latitude": 0.0, "Longitude": 0.0} for n in found]
        return Resolved(cities, [n for n in names if n not in WEATHER])

    def fake_fetch(cities: list[City], session: object) -> list[Reading]:
        return [Reading(c["City"], *WEATHER[c["City"]]) for c in cities]

    monkeypatch.setattr(api, "resolve_cities", fake_resolve)
    monkeypatch.setattr(api, "fetch_current_weather", fake_fetch)
    api._cache.clear()
    yield TestClient(api.app)
    api._cache.clear()


def test_csv_download(client: TestClient) -> None:
    r = client.get("/weather.csv")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "weather_data.csv" in r.headers["content-disposition"]
    assert r.text.splitlines()[1].startswith("1,Tokyo")


def test_json_sorted_by_humidity(client: TestClient) -> None:
    rows = client.get("/weather", params={"sort": "humidity"}).json()
    assert [row["City"] for row in rows] == ["London", "Tokyo"]


def test_custom_cities(client: TestClient) -> None:
    rows = client.get("/weather", params={"cities": "Lisbon, tokyo ,Lisbon"}).json()
    assert [row["City"] for row in rows] == ["Lisbon"]  # 'tokyo' (lowercase) is unknown to the fake


def test_chart_png(client: TestClient) -> None:
    r = client.get("/charts/temperature.png", params={"cities": "Lisbon,London"})
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")


def test_unknown_chart_is_404(client: TestClient) -> None:
    assert client.get("/charts/pressure.png").status_code == 404


def test_index_page_wires_htmx(client: TestClient) -> None:
    html = client.get("/").text
    assert 'hx-get="/results"' in html and "htmx.min.js" in html


def test_results_fragment(client: TestClient) -> None:
    r = client.get("/results", params={"cities": "Lisbon,Atlantis", "sort": "wind"})
    assert r.status_code == 200
    assert "<html" not in r.text  # a fragment, not a full page
    assert "Lisbon" in r.text and "No coordinates found for: Atlantis" in r.text
    assert "/weather.csv?cities=Lisbon%2CAtlantis&amp;sort=wind" in r.text


def test_too_many_cities_is_rejected(client: TestClient) -> None:
    many = ",".join(f"City{i}" for i in range(api.MAX_CITIES + 1))
    assert client.get("/weather", params={"cities": many}).status_code == 422
    assert "at most" in client.get("/results", params={"cities": many}).text


def test_cache_avoids_refetch(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    client.get("/weather")
    monkeypatch.setattr(api, "fetch_current_weather", lambda *a: pytest.fail("refetched"))
    assert client.get("/weather.csv").status_code == 200


def test_filters_apply_to_table_and_links(client: TestClient) -> None:
    rows = client.get("/weather", params={"min_temp": "13", "cities": "Tokyo,London,Lisbon"})
    assert [row["City"] for row in rows.json()] == ["Lisbon", "Tokyo"]
    # An empty number input arrives as "" and means no limit.
    assert len(client.get("/weather", params={"min_temp": "", "max_humidity": ""}).json()) == 2
    assert client.get("/weather", params={"min_temp": "warm"}).status_code == 422
    html = client.get("/results", params={"max_humidity": "65"}).text
    assert "London" not in html and "max_humidity=65" in html


def test_chart_download_sets_attachment(client: TestClient) -> None:
    r = client.get("/charts/wind.png", params={"download": "true"})
    assert r.headers["content-disposition"] == 'attachment; filename="wind.png"'
    assert "content-disposition" not in client.get("/charts/wind.png").headers
    assert 'download="wind.png"' in client.get("/results").text
