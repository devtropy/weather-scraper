from pathlib import Path

import pytest

from weather_scraper.config import Settings, get_settings


def test_free_tier_uses_public_hosts_and_no_key() -> None:
    s = Settings(api_key=None, timeout=10, cache_ttl=300)
    assert s.forecast_url == "https://api.open-meteo.com/v1/forecast"
    assert s.authenticate({"name": "Lisbon"}) == {"name": "Lisbon"}


def test_api_key_switches_to_customer_hosts() -> None:
    s = Settings(api_key="k123", timeout=10, cache_ttl=300)
    assert s.forecast_url == "https://customer-api.open-meteo.com/v1/forecast"
    assert s.geocoding_url == "https://customer-geocoding-api.open-meteo.com/v1/search"
    assert s.authenticate({"name": "Lisbon"}) == {"name": "Lisbon", "apikey": "k123"}


def test_settings_read_from_dotenv_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for var in ("OPEN_METEO_API_KEY", "WEATHER_TIMEOUT", "WEATHER_CACHE_TTL"):
        monkeypatch.delenv(var, raising=False)
    (tmp_path / ".env").write_text("WEATHER_TIMEOUT=3\nOPEN_METEO_API_KEY=from-file\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WEATHER_CACHE_TTL", "60")
    get_settings.cache_clear()
    try:
        s = get_settings()
        assert (s.timeout, s.api_key, s.cache_ttl) == (3.0, "from-file", 60.0)
    finally:
        get_settings.cache_clear()
        for var in ("OPEN_METEO_API_KEY", "WEATHER_TIMEOUT"):  # load_dotenv set these
            monkeypatch.delenv(var, raising=False)
