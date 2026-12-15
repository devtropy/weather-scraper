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
uv run weather-scraper                                  # the 10 cities from the assignment
uv run weather-scraper Lisbon "Buenos Aires" Nairobi    # any city, coordinates looked up by name
uv run weather-scraper --interactive                    # type city names at a prompt
uv run weather-scraper --sort humidity --ascending      # rank by lowest humidity instead
```

Output goes to `output/`: `weather_data.csv` and `temperature.png`, `humidity.png`, `wind.png`
(skip the charts with `--no-charts`; change the CSV path with `-o`).

Without uv: `python -m venv .venv && . .venv/bin/activate && pip install -e . && weather-scraper`.

### Web UI and HTTP endpoints (bonus plus)

```bash
uv run uvicorn weather_scraper.api:app --reload
# then open http://localhost:8000
```

![Web UI](docs/ui.png)

The page is server-rendered with [htmx](https://htmx.org/): the form asks `/results` for an
HTML fragment and swaps it in, so there is no JavaScript of our own and no build step.

| Endpoint | Returns |
|---|---|
| `GET /` | the web UI |
| `GET /weather.csv` | the processed data as a CSV download |
| `GET /charts/{temperature,humidity,wind}.png` | a bar chart |
| `GET /weather` | the same rows as JSON |
| `GET /docs` | interactive API docs |

The data endpoints take `cities` (comma-separated, empty = the default 10, at most 25),
`sort` (`temperature`, `humidity`, `wind`) and `ascending`, for example
`/weather.csv?cities=Lisbon,Nairobi&sort=humidity&ascending=true`. Results are cached for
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
- **No API key needed**, so there is no `.env`. A keyed provider would read its key from the
  environment.
- **Layout:** `client.py` (HTTP), `processing.py` (pandas), `plot.py` (matplotlib), `cli.py`
  (entry point), `api.py` (FastAPI + htmx templates). The pipeline in `cli.run()` takes its session as a
  parameter, which keeps it testable without the network.

## Checks

```bash
uv run pytest      # 29 tests; HTTP calls are faked, no network needed
uv run mypy        # strict mode
uv run ruff check .
```
