"""Repack the first model, v0.1, into the safe format. This changes no number and trains nothing.

The old files are joblib files, which can run code when opened. Only open files you made.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from soil_model.features import feature_names

from training.release import pack

CARD = """# Kshetra soil dryness model v0.1

Status: experimental. **Not checked against any soil reading in India or in an irrigated field.**

- Predicts relative wetness (0 = as dry as that soil normally gets, 100 = as wet) at 5, 10, 20,
  50 and 100 cm.
- Trained on 115 US climate stations (NOAA) and NASA POWER weather, 2011 to 2025.
- Tested on sites and years it had not seen (2022 to 2025).

| Depth | Error, all sites | Error, warm sites | "Dry" is right, all | Dry days caught |
|---|---|---|---|---|
| 5 cm | 14 | 16 | 79% | 69% |
| 10 cm | 15 | 17 | 77% | not reported |
| 20 cm | 18 | 20 | 76% | 49% |
| 50 cm | 22 | 23 | 75% | 23% |
| 100 cm | 23 | 25 | 67% | not reported |

Error is in points on the 0 to 100 scale.

Known problems:

- It misses many dry days at 20 cm and deeper.
- At warm sites it is no better than a plain water balance from 20 cm down.
- The blend with the water balance was chosen after seeing the test scores, so those scores are
  slightly optimistic.
- It does not meet the release gates in `training/gates.yaml`, so it is not signed.
- The live app uses Open-Meteo weather, while training used NASA weather. The two have not been
  compared yet.
"""


def repack(old: Path, new: Path) -> None:
    import joblib

    depths: list[dict[str, Any]] = []
    limits: dict[str, tuple[float, float]] = {}
    for depth in (5, 10, 20, 50, 100):
        m = joblib.load(old / f"model_{depth}cm.joblib")
        if m["X"] != feature_names():
            raise ValueError("the old model uses other features")
        for name, (low, high) in m["span"].items():
            a, b = limits.get(name, (low, high))
            # Any depth outside its own training range counts, so keep the narrowest limits.
            limits[name] = (max(a, low), min(b, high))
        depths.append(
            {
                "depth_cm": depth,
                "forest": m["rf"],
                "model_weight": float(m["w"]),
                "balance_store": m["bucket"],
                "balance_slope": float(m["wb"].coef_[0]),
                "balance_start": float(m["wb"].intercept_),
                "points": m["cal"]["p"],
                "low_error": m["cal"]["lo"],
                "high_error": m["cal"]["hi"],
                "dry_chance": m["cal"]["dry"],
            }
        )
    pack(new, "0.1", "experimental", 200.0, limits, depths, CARD)
