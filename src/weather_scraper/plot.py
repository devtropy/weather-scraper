"""Bar chart of the processed data (the assignment's first bonus)."""

from __future__ import annotations

import io
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # render to files only; no display needed (also safe inside the web server)
import matplotlib.pyplot as plt
import pandas as pd

from weather_scraper.processing import CITY, HUMIDITY, TEMP_C, WIND_MS

METRICS = {
    "temperature": (TEMP_C, "Temperature (°C)"),
    "humidity": (HUMIDITY, "Relative humidity (%)"),
    "wind": (WIND_MS, "Wind speed (m/s)"),
}


def render_png(df: pd.DataFrame, metric: str) -> bytes:
    """A sorted horizontal bar chart of one metric, as PNG bytes."""
    column, label = METRICS[metric]
    data = df.sort_values(column)
    fig, ax = plt.subplots(figsize=(8, 0.45 * len(data) + 1.5))
    try:
        bars = ax.barh(data[CITY], data[column], color="#3b82f6")
        ax.bar_label(bars, fmt="%.1f", padding=3)
        ax.set_xlabel(label)
        ax.set_title(f"Current {label.split(' (')[0].lower()} by city")
        ax.margins(x=0.12)
        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=120)
    finally:
        # matplotlib keeps figures alive until closed, which leaks memory in a long-running server.
        plt.close(fig)
    return buf.getvalue()


def bar_chart(df: pd.DataFrame, metric: str, path: Path) -> Path:
    """Write the chart for one metric to `path`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(render_png(df, metric))
    return path
