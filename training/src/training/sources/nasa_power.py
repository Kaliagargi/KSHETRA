"""Daily weather from NASA POWER's public store. Needs: uv sync --extra weather"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from training.sources.common import Plan

STORE = "s3://nasa-power"
SETS = {
    "imerg/temporal/power_imerg_daily_temporal_utc.zarr": ["IMERG_PRECTOT"],
    "merra2/temporal/power_merra2_daily_temporal_utc.zarr": [
        "T2M_MAX", "T2M_MIN", "RH2M", "WS2M", "PRECTOTCORR",
    ],
    "syn1deg/temporal/power_syn1deg_daily_temporal_utc.zarr": ["ALLSKY_SFC_SW_DWN"],
}  # fmt: skip
WATTS_TO_MJ = 0.0864


def plan(stations: int = 150) -> Plan:
    return Plan("nasa_power", stations * len(SETS), stations * 1.5, "Weather at each station.")


def fetch(folder: Path, stations: pd.DataFrame, first: str, last: str) -> int:
    """One Parquet file per station; finished stations are skipped."""
    import xarray as xr

    folder.mkdir(parents=True, exist_ok=True)
    todo = [s for s in stations.index if not (folder / f"{s}.parquet").exists()]
    options = {"anon": True, "client_kwargs": {"region_name": "us-west-2"}}
    stores = [
        (xr.open_zarr(f"{STORE}/{p}", storage_options=options, chunks=None)[names], names)
        for p, names in SETS.items()
    ]

    def one(station: str) -> None:
        lat, lon = stations.loc[station, ["lat", "lon"]]
        parts = [
            data.sel(lat=lat, lon=lon, method="nearest")
            .sel(time=slice(first, last))
            .load()
            .to_dataframe()[names]
            for data, names in stores
        ]
        pd.concat(parts, axis=1).to_parquet(folder / f"{station}.parquet")

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one, todo))
    return len(todo)


def read(folder: Path) -> pd.DataFrame:
    """Same names and units as WeatherDay, plus station and day."""
    frames = [
        to_common(pd.read_parquet(p)).assign(station=p.stem)
        for p in sorted(folder.glob("*.parquet"))
    ]
    if not frames:
        raise FileNotFoundError(f"no NASA files in {folder}")
    return pd.concat(frames, ignore_index=True)


def to_common(raw: pd.DataFrame) -> pd.DataFrame:
    """Rain is the average of the two NASA products, or the one that exists."""
    rain = raw[["PRECTOTCORR", "IMERG_PRECTOT"]].mean(axis=1)
    return pd.DataFrame(
        {
            "day": np.asarray(raw.index),
            "rain_mm": rain.to_numpy(),
            "tmin_c": raw["T2M_MIN"].to_numpy(),
            "tmax_c": raw["T2M_MAX"].to_numpy(),
            "humidity_pct": raw["RH2M"].to_numpy(),
            "wind_ms": raw["WS2M"].to_numpy(),
            "solar_mj": raw["ALLSKY_SFC_SW_DWN"].to_numpy() * WATTS_TO_MJ,
        }
    )
