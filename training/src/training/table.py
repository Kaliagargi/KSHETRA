"""Join soil readings with weather features into one training table."""

from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd
from soil_model.features import build_features

from training.clean import clean
from training.config import RunConfig
from training.splits import site_groups
from training.target import wetness


def build_table(
    readings: pd.DataFrame, weather: pd.DataFrame, stations: pd.DataFrame, config: RunConfig
) -> tuple[pd.DataFrame, dict[str, int]]:
    """One row per station, depth and day. Also returns how many readings each rule removed."""
    good, removed = clean(readings, config.clean)
    good = wetness(good, config.train_years)
    sites = site_groups(stations.loc[sorted(good["station"].unique())], config.folds.min_km)
    parts = []
    for station, rows in good.groupby("station"):
        history = weather[weather["station"] == station].set_index("day").sort_index()
        history = history.drop(columns="station").asfreq("D")
        f = build_features(history, float(stations["lat"].loc[str(station)]), config.elevation_m)
        f = f.dropna()
        parts.append(rows.merge(f, left_on="day", right_index=True).assign(site=sites[station]))
    table = pd.concat(parts, ignore_index=True)
    thin = table["day"].dt.day_of_year % config.every_nth_day == 0
    table = table[thin].sort_values(["station", "depth_cm", "day"]).reset_index(drop=True)
    if table.duplicated(["station", "depth_cm", "day"]).any():
        raise ValueError("the table has duplicates")
    return table, removed


def fingerprint(table: pd.DataFrame) -> str:
    """The same table always gives the same text; any change gives another."""
    rows = np.asarray(pd.util.hash_pandas_object(table, index=False))
    return hashlib.sha256(rows.tobytes() + ",".join(table.columns).encode()).hexdigest()
