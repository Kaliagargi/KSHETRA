"""Measured soil moisture from NOAA's US Climate Reference Network, daily files."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import httpx
import pandas as pd

from training.sources.common import Plan, download_all

BASE = "https://www.ncei.noaa.gov/pub/data/uscrn/products/daily01"
FIRST_YEAR = 2011
DEPTHS_CM = (5, 10, 20, 50, 100)
# Column order from the network's own readme.txt.
COLUMNS = [
    "WBANNO", "LST_DATE", "CRX_VN", "LONGITUDE", "LATITUDE",
    "T_DAILY_MAX", "T_DAILY_MIN", "T_DAILY_MEAN", "T_DAILY_AVG", "P_DAILY_CALC",
    "SOLARAD_DAILY", "SUR_TEMP_DAILY_TYPE", "SUR_TEMP_DAILY_MAX", "SUR_TEMP_DAILY_MIN",
    "SUR_TEMP_DAILY_AVG", "RH_DAILY_MAX", "RH_DAILY_MIN", "RH_DAILY_AVG",
    *(f"SOIL_MOISTURE_{d}_DAILY" for d in DEPTHS_CM),
    *(f"SOIL_TEMP_{d}_DAILY" for d in DEPTHS_CM),
]  # fmt: skip


def plan() -> Plan:
    years = date.today().year - FIRST_YEAR + 1
    return Plan("noaa_crn", years * 150, years * 150 * 0.08, "US soil and weather stations.")


def fetch(folder: Path) -> int:
    files = []
    with httpx.Client(timeout=60) as client:
        for year in range(FIRST_YEAR, date.today().year + 1):
            page = client.get(f"{BASE}/{year}/")
            page.raise_for_status()
            names = sorted(set(re.findall(r'href="(CRND0103-[^"]+\.txt)"', page.text)))
            files += [(n, f"{BASE}/{year}/{n}") for n in names]
    return download_all(folder, files)


def read(folder: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Long table of readings, and one row per station with its position."""
    frames = []
    for path in sorted(folder.glob("CRND0103-*.txt")):
        df = pd.read_csv(
            path, sep=r"\s+", header=None, names=COLUMNS,
            na_values=["-99", "-9999", "-99.0", "-99.000", "-9999.0"],
        )  # fmt: skip
        frames.append(df.assign(station="-".join(path.stem.split("-")[2:])))
    if not frames:
        raise FileNotFoundError(f"no NOAA files in {folder}")
    wide = pd.concat(frames, ignore_index=True)
    wide["day"] = pd.to_datetime(wide["LST_DATE"].astype(str))
    stations = wide.groupby("station")[["LATITUDE", "LONGITUDE"]].median()
    parts = [
        pd.DataFrame(
            {
                "station": wide["station"],
                "day": wide["day"],
                "depth_cm": d,
                "theta": wide[f"SOIL_MOISTURE_{d}_DAILY"],
                # Frost is judged by the colder of this depth and 5 cm.
                "soil_temp_c": wide[[f"SOIL_TEMP_{d}_DAILY", "SOIL_TEMP_5_DAILY"]].min(axis=1),
            }
        )
        for d in DEPTHS_CM
    ]
    return pd.concat(parts, ignore_index=True), stations.set_axis(["lat", "lon"], axis=1)
