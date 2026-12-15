# Weather scraper

Fetches current temperature, humidity and wind speed for a list of cities from
[Open-Meteo](https://open-meteo.com/), processes the data with pandas (unit conversions and a
ranking), prints it, and saves `weather_data.csv` plus bar charts. An optional FastAPI app
serves the same CSV and charts over HTTP.

Live demo: <https://singular.viniciusarre.dev>

## Run it

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/) (or plain pip, see below).

```bash
uv sync
uv run weather-scraper --help                           # all options
uv run weather-scraper                                  # the 10 cities from the assignment
uv run weather-scraper Lisbon "Buenos Aires" Nairobi    # any city, coordinates looked up by name
uv run weather-scraper --interactive                    # type city names at a prompt
uv run weather-scraper --sort humidity --ascending      # rank by lowest humidity instead
uv run weather-scraper --min-temp 20 --max-humidity 70  # filter: warm and not too humid
```

Output goes to `output/`: `weather_data.csv` and `temperature.png`, `humidity.png`, `wind.png`
(skip the charts with `--no-charts`; change the CSV path with `-o`).

Without uv: `python -m venv .venv && . .venv/bin/activate && pip install -e . && weather-scraper`.

### Configuration (.env)

Settings are read with python-dotenv from a `.env` file in the working directory, and real
environment variables override it. Nothing is required, because Open-Meteo's free tier needs no key:

```bash
cp .env.example .env
```

| Variable | Default | Purpose |
|---|---|---|
| `OPEN_METEO_API_KEY` | empty | paid-plan key; when set, requests go to Open-Meteo's `customer-*` hosts |
| `WEATHER_TIMEOUT` | `10` | seconds per HTTP request |
| `WEATHER_CACHE_TTL` | `300` | seconds the web app reuses a fetch |

All durations are in seconds.

`.env` is git-ignored, so a key never ends up in the repository.

### Web UI and HTTP endpoints (bonus plus)

```bash
uv run uvicorn weather_scraper.api:app --reload
# then open http://localhost:8000
```

![Web UI](docs/ui.png)

The page is server-rendered with [htmx](https://htmx.org/): the form asks `/results` for an
HTML fragment and swaps it in, so there is no JavaScript of our own and no build step. The
city list starts with the assignment's 10; adding cities appends to it, the × on each city
removes it, and "Reset to default" brings the 10 back. Names that can't be geocoded are
reported and left out of the list.

| Endpoint | Returns |
|---|---|
| `GET /` | the web UI |
| `GET /weather.csv` | the processed data as a CSV download |
| `GET /charts/{temperature,humidity,wind}.png` | a bar chart (add `download=true` to save it as a file) |
| `GET /weather` | the same rows as JSON |
| `GET /docs` | interactive API docs |

The data endpoints take `cities` (comma-separated, empty = the default 10, at most 25),
`sort` (`temperature`, `humidity`, `wind`), `ascending`, and the filters `min_temp` (°C) and
`max_humidity` (%), for example
`/weather.csv?cities=Lisbon,Nairobi&sort=humidity&ascending=true&min_temp=15`. The UI has
download links for the CSV and for each chart. Results are cached for
5 minutes per city list (Open-Meteo refreshes current conditions every 15 minutes).

## Reading the output

| Column | Meaning |
|---|---|
| Rank | position by the chosen metric (default: hottest first); ties share a rank |
| Temperature (C) / (F) | air temperature 2 m above ground |
| Humidity (%) | relative humidity 2 m above ground |
| Wind Speed (m/s) / (mph) | wind speed 10 m above ground |

Values are Open-Meteo's *current* conditions, which it updates every 15 minutes, so the
numbers change between runs. After the table the script prints the extremes (hottest,
coldest, most and least humid, windiest).

## Design notes

- **One request for all cities.** Open-Meteo accepts comma-separated coordinates, so ten
  cities cost one round trip, not ten.
- **Units are explicit.** Open-Meteo returns wind in km/h by default, while the assignment
  assumes m/s, so the request asks for `wind_speed_unit=ms`. The response's `current_units`
  are checked too: if the API ever returns something else, the run fails with a clear error
  instead of writing wrong numbers to the CSV.
- **City lookup (bonus question).** Names in the predefined list use its coordinates; any other
  name goes through Open-Meteo's free geocoding API. Names with no match are logged and skipped.
- **Resilience.** Requests have a 10 s timeout and retry 429/5xx responses with exponential
  backoff (3 attempts).
- **Filter, then rank.** `--min-temp` / `--max-humidity` drop cities first, so ranks run 1..N
  over the cities that are kept.
- **Configuration via `.env`** (python-dotenv), in `config.py`. No key is needed today; the
  optional paid-plan key and the timeouts live there rather than in the code.
- **Layout:** `config.py` (settings), `client.py` (HTTP), `processing.py` (pandas), `plot.py` (matplotlib), `cli.py`
  (entry point), `api.py` (FastAPI + htmx templates). The pipeline in `cli.run()` takes its session as a
  parameter, which keeps it testable without the network.

## Checks

```bash
uv run pytest --cov   # 53 tests, 100% line coverage (CI fails under 95%); HTTP calls are faked
uv run mypy        # strict mode
uv run ruff check .
```
