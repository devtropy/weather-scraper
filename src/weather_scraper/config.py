"""Settings from environment variables, loaded from a `.env` file by python-dotenv.

Open-Meteo's free tier needs no key, so every setting is optional. Copy `.env.example` to
`.env` to change one. Variables already set in the real environment win over the file, so
a deployment can override `.env` without editing it. The key never appears in the code.

All durations are in seconds.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import cache

from dotenv import find_dotenv, load_dotenv


@dataclass(frozen=True)
class Settings:
    api_key: str | None  # OPEN_METEO_API_KEY: only for Open-Meteo's paid (commercial) plan
    timeout: float  # WEATHER_TIMEOUT: seconds per HTTP request
    cache_ttl: float  # WEATHER_CACHE_TTL: seconds the web app reuses a fetch

    # With a key, Open-Meteo serves the same API from its "customer-" hosts.
    @property
    def forecast_url(self) -> str:
        host = "customer-api" if self.api_key else "api"
        return f"https://{host}.open-meteo.com/v1/forecast"

    @property
    def geocoding_url(self) -> str:
        host = "customer-geocoding-api" if self.api_key else "geocoding-api"
        return f"https://{host}.open-meteo.com/v1/search"

    def authenticate(self, params: dict[str, str | int]) -> dict[str, str | int]:
        """The request parameters plus `apikey` when a key is configured."""
        return {**params, "apikey": self.api_key} if self.api_key else params


@cache
def get_settings() -> Settings:
    """Read `.env` (searched from the working directory up) once, then the environment."""
    load_dotenv(find_dotenv(usecwd=True))  # override=False: real env vars take precedence
    return Settings(
        api_key=os.getenv("OPEN_METEO_API_KEY") or None,
        timeout=float(os.getenv("WEATHER_TIMEOUT", "10")),
        cache_ttl=float(os.getenv("WEATHER_CACHE_TTL", "300")),
    )
