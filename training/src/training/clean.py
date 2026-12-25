"""Remove readings that cannot be trusted, and count what each rule removed."""

from __future__ import annotations

import pandas as pd

from training.config import CleanRules


def clean(readings: pd.DataFrame, rules: CleanRules) -> tuple[pd.DataFrame, dict[str, int]]:
    """`readings` has station, depth_cm, day, theta, soil_temp_c. Returns kept rows and counts."""
    if readings.duplicated(["station", "depth_cm", "day"]).any():
        raise ValueError("the same station, depth and day appears twice")
    df = readings.dropna(subset=["theta"]).sort_values(["station", "depth_cm", "day"])
    removed: dict[str, int] = {}

    def keep(name: str, good: pd.Series) -> None:
        nonlocal df
        removed[name] = int((~good).sum())
        df = df[good]

    keep("impossible_value", df["theta"].between(rules.min_theta, rules.max_theta, "neither"))
    keep("frozen_soil", df["soil_temp_c"] > rules.min_soil_temp_c)
    groups = df.groupby(["station", "depth_cm"])
    jump = groups["theta"].diff().abs()
    next_day = groups["day"].diff() == pd.Timedelta(days=1)
    sudden: pd.Series = ~(next_day & (jump >= rules.max_jump))
    keep("sudden_jump", sudden)
    series = df.groupby(["station", "depth_cm"])["theta"]
    enough = series.transform("count") >= rules.min_days
    spread = series.transform("quantile", 0.98) - series.transform("quantile", 0.02)
    keep("series_too_weak", enough & (spread >= rules.min_range))
    return df.reset_index(drop=True), removed
