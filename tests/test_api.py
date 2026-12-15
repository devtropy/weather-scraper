import re
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from weather_scraper import api
from weather_scraper.cities import CITIES, City
from weather_scraper.client import Reading, Resolved, WeatherAPIError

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
    assert "/weather.csv?cities=Lisbon&amp;sort=wind" in r.text  # links use the resolved list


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
    html = client.get("/results", params={"cities": "Tokyo,London", "max_humidity": "65"}).text
    assert "London</td>" not in html and "max_humidity=65" in html


def test_chart_download_sets_attachment(client: TestClient) -> None:
    r = client.get("/charts/wind.png", params={"download": "true"})
    assert r.headers["content-disposition"] == 'attachment; filename="wind.png"'
    assert "content-disposition" not in client.get("/charts/wind.png").headers
    assert 'download="wind.png"' in client.get("/results", params={"cities": "Tokyo"}).text


def chips(html: str) -> list[str]:
    return re.findall(r'name="remove" value="([^"]+)"', html)


def test_index_lists_the_default_cities(client: TestClient) -> None:
    html = client.get("/").text
    assert chips(html) == [c["City"] for c in CITIES]
    assert 'hx-swap-oob' not in html


def test_adding_a_city_keeps_the_list(client: TestClient) -> None:
    html = client.get("/results", params={"cities": "Tokyo,London", "add": "Lisbon"}).text
    assert chips(html) == ["Tokyo", "London", "Lisbon"]
    assert 'id="city-list" class="city-list" hx-swap-oob="true"' in html
    assert 'name="cities" value="Tokyo,London,Lisbon"' in html


def test_removing_a_city(client: TestClient) -> None:
    html = client.get("/results", params={"cities": "Tokyo,London", "remove": "tokyo"}).text
    assert chips(html) == ["London"]
    assert "<td" in html and "Tokyo</td>" not in html


def test_unknown_added_city_is_reported_and_dropped(client: TestClient) -> None:
    html = client.get("/results", params={"cities": "Tokyo", "add": "Atlantis"}).text
    assert chips(html) == ["Tokyo"] and "No coordinates found for: Atlantis" in html


def test_removing_every_city_shows_an_empty_list(client: TestClient) -> None:
    html = client.get("/results", params={"cities": "Tokyo", "remove": "Tokyo"}).text
    assert chips(html) == [] and "No cities in the list." in html and "<table" not in html


def test_reset_restores_the_defaults() -> None:
    assert api.edit_city_list("Lisbon", "", "", reset=True) == api.DEFAULT_NAMES


def test_cache_evicts_the_oldest_list(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "CACHE_MAX_ENTRIES", 1)
    client.get("/weather", params={"cities": "Tokyo"})
    client.get("/weather", params={"cities": "London"})
    assert list(api._cache) == [("london",)]


def test_provider_error_is_a_502(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: object) -> None:
        raise WeatherAPIError("bad units")

    monkeypatch.setattr(api, "fetch_current_weather", boom)
    assert client.get("/weather").status_code == 502
    assert "weather provider error" in client.get("/results", params={"cities": "Tokyo"}).text


def test_chart_with_everything_filtered_out_is_404(client: TestClient) -> None:
    assert client.get("/charts/wind.png", params={"min_temp": "99"}).status_code == 404
