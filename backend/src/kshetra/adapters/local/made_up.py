"""Made-up weather and images for trying the app without outside services.

Every result that uses them is saved as test data, and the website says so in red. They are
refused online by the settings check.
"""

from __future__ import annotations

import math
import random
from datetime import date, timedelta

import numpy as np
from shapely.geometry import Polygon
from soil_model.patches import CellGrid
from soil_model.types import SceneValues, WeatherDay

from kshetra.ports import Clock


class MadeUpWeather:
    name = "made-up"
    is_test_data = True

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def _day(self, day: date) -> WeatherDay:
        rng = random.Random(day.toordinal())  # the same day always gets the same numbers
        season = math.cos(2 * math.pi * (day.timetuple().tm_yday - 150) / 365)
        wet = 6 <= day.month <= 9
        rain = round(rng.expovariate(1 / 12), 1) if rng.random() < (0.45 if wet else 0.03) else 0.0
        high = 30 + 8 * season + rng.uniform(-2, 2)
        return WeatherDay(
            day=day,
            rain_mm=rain,
            tmin_c=round(high - (8 if wet else 13), 1),
            tmax_c=round(high, 1),
            humidity_pct=round((80 if wet else 52) + rng.uniform(-8, 8), 1),
            wind_ms=round(1.5 + rng.uniform(0, 1.5), 1),
            solar_mj=round(17 + 5 * season + rng.uniform(-2, 2), 1),
            source=self.name,
        )

    def history(self, lat: float, lon: float, first: date, last: date) -> list[WeatherDay]:
        return [self._day(first + timedelta(days=i)) for i in range((last - first).days + 1)]

    def recent_and_forecast(self, lat: float, lon: float) -> list[WeatherDay]:
        today = self._clock.today_india()
        return self.history(lat, lon, today - timedelta(days=10), today + timedelta(days=7))


class MadeUpImages:
    """One clear image, five days old, that is drier towards the north-east corner."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def find(self, boundary: Polygon, first: date, last: date) -> list[tuple[str, date, str]]:
        day = self._clock.today_india() - timedelta(days=5)
        return [("sentinel-2", day, "")] if first <= day <= last else []

    def fetch(
        self, satellite: str, day: date, direction: str, grid: CellGrid
    ) -> SceneValues | None:
        down, across = np.mgrid[0 : grid.rows, 0 : grid.cols]
        slope = down / max(1, grid.rows - 1) - across / max(1, grid.cols - 1)
        noise = np.random.default_rng(day.toordinal()).normal(0, 0.01, slope.shape)
        ndmi = 0.15 + 0.1 * slope + noise
        return SceneValues(day, satellite, None, {"ndmi": ndmi, "ndvi": ndmi + 0.4})
