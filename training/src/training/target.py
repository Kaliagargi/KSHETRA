"""Turn measured moisture into relative wetness, 0 to 1 within each station and depth."""

from __future__ import annotations

import pandas as pd


def wetness(readings: pd.DataFrame, train_years: tuple[int, int]) -> pd.DataFrame:
    """Adds `wetness`. The dry and wet ends come from training years only.

    A series with no training years cannot be scaled without looking at the test, so it is
    left out.
    """
    early = readings[readings["day"].dt.year.between(*train_years)]
    ends = (
        early.groupby(["station", "depth_cm"])["theta"].quantile([0.02, 0.98]).unstack()
    ).rename(columns={0.02: "dry_end", 0.98: "wet_end"})
    out = readings.merge(ends.reset_index(), on=["station", "depth_cm"])
    out = out[out["wet_end"] > out["dry_end"]]
    scaled = (out["theta"] - out["dry_end"]) / (out["wet_end"] - out["dry_end"])
    return out.assign(wetness=scaled.clip(0, 1)).reset_index(drop=True)
