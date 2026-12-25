"""Weather history to model inputs. The same code runs in training and in the live app."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import fields

import numpy as np
import pandas as pd

from soil_model.et0 import daily_et0
from soil_model.types import BadInput, Irrigation, WeatherDay
from soil_model.water_balance import run_stores

FEATURE_VERSION = 1
STORES_MM = (10, 25, 50, 100, 200, 350)  # small to large: shallow to deep soil
RAIN_DAYS = (1, 3, 7, 15, 30, 60, 90, 180)
DEMAND_DAYS = (3, 7, 30, 90)
MIN_HISTORY_DAYS = 365
MAX_GAP_DAYS = 5
WET_DAY_MM = 5.0
WEATHER_COLUMNS = [f.name for f in fields(WeatherDay) if f.name not in ("day", "source")]


def feature_names(version: int = FEATURE_VERSION) -> list[str]:
    """The exact columns, in order, that a model of this version expects."""
    if version != FEATURE_VERSION:
        raise BadInput(f"unknown feature version {version}")
    return [
        *(f"bucket_{c}" for c in STORES_MM),
        *(f"rain_{n}" for n in RAIN_DAYS),
        *(f"et0_{n}" for n in DEMAND_DAYS),
        "bal_30",
        "bal_90",
        "days_since_5mm",
        "tmean_7",
        "tmean_30",
        "rh_7",
        "trange_7",
        "rain_year",
        "et0_year",
        "aridity",
    ]


def weather_frame(days: Sequence[WeatherDay]) -> pd.DataFrame:
    """One row for every calendar day between the first and last, with gaps left as NaN."""
    if not days:
        raise BadInput("no weather was given")
    frame = pd.DataFrame(
        [[getattr(d, c) for c in WEATHER_COLUMNS] for d in days],
        columns=WEATHER_COLUMNS,
        index=pd.DatetimeIndex([pd.Timestamp(d.day) for d in days]),
        dtype="float64",
    )
    if frame.index.has_duplicates:
        raise BadInput("the same day appears twice")
    return frame.sort_index().asfreq("D")


def build_features(
    weather: pd.DataFrame,
    lat: float,
    elevation_m: float,
    irrigations: Sequence[Irrigation] = (),
) -> pd.DataFrame:
    """One row per day, using only that day and earlier ones.

    Temperature, humidity and wind gaps of up to five days are carried across. Longer gaps, and
    any missing rain, raise BadInput: a dry-looking result must never come from missing rain.
    An irrigation of unknown amount changes nothing here; the caller must widen the result.
    """
    w = weather.copy()
    steady = ["tmax_c", "tmin_c", "humidity_pct", "wind_ms"]
    w[steady] = w[steady].ffill(limit=MAX_GAP_DAYS)
    given = np.zeros(len(w))
    for item in irrigations:
        if item.amount_mm is not None:
            given[w.index == pd.Timestamp(item.day)] += item.amount_mm
    water = w["rain_mm"] + given
    demand = daily_et0(w, lat, elevation_m)
    if water.isna().any() or demand.isna().any():
        raise BadInput("weather has a gap that is too long to use")

    f = pd.DataFrame(index=w.index)
    stores = run_stores(water.to_numpy(), demand.to_numpy(), STORES_MM)
    for i, size in enumerate(STORES_MM):
        f[f"bucket_{size}"] = stores[:, i]
    for n in RAIN_DAYS:
        f[f"rain_{n}"] = water.rolling(n, min_periods=n).sum()
    for n in DEMAND_DAYS:
        f[f"et0_{n}"] = demand.rolling(n, min_periods=max(1, n - 3)).sum()
    f["bal_30"] = f["rain_30"] - f["et0_30"]
    f["bal_90"] = f["rain_90"] - f["et0_90"]
    f["days_since_5mm"] = _days_since(water >= WET_DAY_MM)
    mean = (w["tmax_c"] + w["tmin_c"]) / 2
    f["tmean_7"] = mean.rolling(7, min_periods=5).mean()
    f["tmean_30"] = mean.rolling(30, min_periods=25).mean()
    f["rh_7"] = w["humidity_pct"].rolling(7, min_periods=5).mean()
    f["trange_7"] = (w["tmax_c"] - w["tmin_c"]).rolling(7, min_periods=5).mean()
    f["rain_year"] = water.rolling(365, min_periods=300).sum()
    f["et0_year"] = demand.rolling(365, min_periods=300).sum()
    f["aridity"] = f["rain_year"] / f["et0_year"]
    return f[feature_names()].astype("float32")


def _days_since(wet: pd.Series) -> pd.Series:
    """Days since the last wet day, at most 120."""
    count = 0
    out = np.empty(len(wet))
    for i, is_wet in enumerate(wet.to_numpy()):
        count = 0 if is_wet else count + 1
        out[i] = min(count, 120)
    return pd.Series(out, index=wet.index)
