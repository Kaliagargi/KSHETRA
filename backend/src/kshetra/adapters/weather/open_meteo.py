"""Weather from Open-Meteo: past days from the ERA5 record, recent days and the forecast."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx
from soil_model.types import WeatherDay

DAILY = (
    "precipitation_sum", "temperature_2m_min", "temperature_2m_max", "relative_humidity_2m_mean",
    "wind_speed_10m_mean", "shortwave_radiation_sum",
)  # fmt: skip
WIND_10M_TO_2M = 0.748  # FAO-56 equation 47


class OpenMeteo:
    name = "open-meteo"
    is_test_data = False

    def __init__(self, client: httpx.Client, history_url: str, forecast_url: str) -> None:
        self._client = client
        self._history_url = history_url
        self._forecast_url = forecast_url

    def history(self, lat: float, lon: float, first: date, last: date) -> list[WeatherDay]:
        dates = {"start_date": first.isoformat(), "end_date": last.isoformat()}
        return self._get(self._history_url, lat, lon, dates)

    def recent_and_forecast(self, lat: float, lon: float) -> list[WeatherDay]:
        return self._get(self._forecast_url, lat, lon, {"past_days": "10", "forecast_days": "10"})

    def _get(self, url: str, lat: float, lon: float, extra: dict[str, str]) -> list[WeatherDay]:
        query = {
            "latitude": f"{lat:.2f}",
            "longitude": f"{lon:.2f}",
            "daily": ",".join(DAILY),
            "timezone": "Asia/Kolkata",
            "wind_speed_unit": "ms",
        }
        reply = self._client.get(url, params=query | extra)
        reply.raise_for_status()
        return read_days(reply.json()["daily"], self.name)


def read_days(daily: dict[str, list[Any]], source: str) -> list[WeatherDay]:
    rain, low, high, humidity, wind, solar = (daily[name] for name in DAILY)
    return [
        WeatherDay(
            day=date.fromisoformat(day),
            rain_mm=rain[i],
            tmin_c=low[i],
            tmax_c=high[i],
            humidity_pct=humidity[i],
            wind_ms=None if wind[i] is None else wind[i] * WIND_10M_TO_2M,
            solar_mj=solar[i],
            source=source,
        )
        for i, day in enumerate(daily["time"])
    ]
