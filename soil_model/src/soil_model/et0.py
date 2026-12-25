"""Daily water demand of a reference grass surface: FAO-56 Penman-Monteith."""

from __future__ import annotations

import numpy as np
import pandas as pd

ALBEDO = 0.23


def saturation_pressure(temp_c: pd.Series) -> pd.Series:
    """kPa, FAO-56 equation 11."""
    result: pd.Series = 0.6108 * np.exp(17.27 * temp_c / (temp_c + 237.3))
    return result


def sky_radiation(day_of_year: pd.Series, lat: float) -> pd.Series:
    """Radiation above the atmosphere, MJ per square metre per day, FAO-56 equation 21."""
    phi = np.radians(lat)
    distance = 1 + 0.033 * np.cos(2 * np.pi * day_of_year / 365)
    tilt = 0.409 * np.sin(2 * np.pi * day_of_year / 365 - 1.39)
    sunset = np.arccos(np.clip(-np.tan(phi) * np.tan(tilt), -1, 1))
    daily = sunset * np.sin(phi) * np.sin(tilt) + np.cos(phi) * np.cos(tilt) * np.sin(sunset)
    result: pd.Series = 24 * 60 / np.pi * 0.082 * distance * daily
    return result


def daily_et0(weather: pd.DataFrame, lat: float, elevation_m: float) -> pd.Series:
    """Millimetres per day for a frame indexed by date, with WeatherDay's column names.

    Missing sunshine is estimated from the day-night temperature range (FAO-56 equation 50).
    Any other missing input gives a missing result.
    """
    tmax, tmin = weather["tmax_c"], weather["tmin_c"]
    mean = (tmax + tmin) / 2
    wind = weather["wind_ms"].clip(lower=0.1)
    pressure = 101.3 * ((293 - 0.0065 * elevation_m) / 293) ** 5.26
    gamma = 0.000665 * pressure
    es = (saturation_pressure(tmax) + saturation_pressure(tmin)) / 2
    ea = es * weather["humidity_pct"].clip(0, 100) / 100
    slope = 4098 * saturation_pressure(mean) / (mean + 237.3) ** 2

    day_of_year = pd.Series(pd.DatetimeIndex(weather.index).day_of_year, index=weather.index)
    above = sky_radiation(day_of_year, lat)
    solar = weather["solar_mj"].fillna(0.16 * np.sqrt((tmax - tmin).clip(lower=0.1)) * above)
    clear = (0.75 + 2e-5 * elevation_m) * above
    lost = (
        4.903e-9
        * ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4)
        / 2
        * (0.34 - 0.14 * np.sqrt(ea))
        * (1.35 * (solar / clear).clip(0.3, 1) - 0.35)
    )
    net = (1 - ALBEDO) * solar - lost
    top = 0.408 * slope * net + gamma * 900 / (mean + 273) * wind * (es - ea)
    result: pd.Series = (top / (slope + gamma * (1 + 0.34 * wind))).clip(lower=0)
    return result
