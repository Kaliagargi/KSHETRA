"""Lab samples from the research centre, as a CSV file."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

COLUMNS = ["plot", "day", "top_cm", "bottom_cm", "gravimetric_pct", "bulk_density"]


def read(path: Path) -> pd.DataFrame:
    """Adds moisture by volume. A sample without bulk density keeps an empty value."""
    df = pd.read_csv(path, parse_dates=["day"])
    if list(df.columns) != COLUMNS:
        raise ValueError(f"expected the columns {COLUMNS}")
    return df.assign(theta=df["gravimetric_pct"] / 100 * df["bulk_density"])
