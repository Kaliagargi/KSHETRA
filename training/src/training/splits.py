"""Folds by place. Stations close together always stay on the same side."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import AgglomerativeClustering
from sklearn.model_selection import GroupKFold


class Leak(RuntimeError):
    """The same place or year is on both sides of a test."""


def site_groups(stations: pd.DataFrame, min_km: float) -> pd.Series:
    """Site number per station (indexed by station, columns lat and lon)."""
    if len(stations) == 1:
        return pd.Series(0, index=stations.index)
    east = stations["lon"] * 111.32 * np.cos(np.radians(stations["lat"]))
    km = np.column_stack([stations["lat"] * 111.32, east])
    tree = AgglomerativeClustering(None, distance_threshold=min_km, linkage="single")
    return pd.Series(tree.fit_predict(km), index=stations.index, name="site")


def site_folds(sites: pd.Series, count: int, seed: int) -> pd.Series:
    """Fold number per row, from each row's site."""
    fold = np.empty(len(sites), dtype=int)
    split = GroupKFold(count, shuffle=True, random_state=seed)
    for i, (_, test) in enumerate(split.split(sites, groups=sites)):
        fold[test] = i
    return pd.Series(fold, index=sites.index, name="fold")


def check_no_leak(train: pd.DataFrame, test: pd.DataFrame) -> None:
    """Run before every fit that will be scored."""
    if set(train["site"]) & set(test["site"]):
        raise Leak("a site is in both training and test")
    if train["day"].max() >= test["day"].min():
        raise Leak("training days overlap test days")
