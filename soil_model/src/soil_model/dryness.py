"""Features to relative wetness at each depth, always with a range."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd

from soil_model.artifact import DepthModel, ModelBundle
from soil_model.types import BadInput, DepthEstimate, Method

DRY_LIMIT = 30.0
BALANCE_EXTRA_RANGE = 5.0  # points added on each side when the machine learning is not used


def blend(model_value: float, balance_value: float, weight: float) -> float:
    return weight * model_value + (1 - weight) * balance_value


def outside_training(row: pd.Series, bundle: ModelBundle) -> list[str]:
    """Names of inputs beyond anything seen in training."""
    return [n for n, (low, high) in bundle.limits.items() if not low <= float(row[n]) <= high]


def predict_depths(bundle: ModelBundle, features: pd.DataFrame) -> list[DepthEstimate]:
    """Estimates for the last row of `features`."""
    row = _last_row(bundle, features)
    rows = row[list(bundle.names)].to_numpy(dtype=np.float32).reshape(1, -1)
    out = []
    for m in bundle.depths:
        value = blend(float(m.forest.predict(rows)[0]), _balance(m, row), m.model_weight)
        estimate = _estimate(m, value, Method.MODEL, 0.0)
        if m.dry_model:
            score = float(m.dry_model.forest.predict(rows)[0])
            chance = float(np.interp(score, m.dry_model.points, m.dry_model.dry_chance))
            estimate = replace(estimate, dry_chance=round(chance, 3))
        out.append(estimate)
    return out


def balance_only(bundle: ModelBundle, features: pd.DataFrame) -> list[DepthEstimate]:
    """The fallback: the water balance alone, with a wider range."""
    row = _last_row(bundle, features)
    return [
        _estimate(m, _balance(m, row), Method.WATER_BALANCE, BALANCE_EXTRA_RANGE)
        for m in bundle.depths
    ]


def _last_row(bundle: ModelBundle, features: pd.DataFrame) -> pd.Series:
    if list(features.columns) != list(bundle.names):
        raise BadInput("features do not match the model")
    row = features.iloc[-1]
    if row.isna().any():
        raise BadInput("not enough weather history for this model")
    return row


def _balance(model: DepthModel, row: pd.Series) -> float:
    return model.balance_start + model.balance_slope * float(row[model.balance_store])


def _estimate(m: DepthModel, value: float, method: Method, extra: float) -> DepthEstimate:
    """`value` is on a 0-1 scale; the calibration arrays were measured on that scale."""
    centre = float(np.clip(value * 100, 0, 100))
    low = value * 100 + float(np.interp(value, m.points, m.low_error)) * 100 - extra
    high = value * 100 + float(np.interp(value, m.points, m.high_error)) * 100 + extra
    return DepthEstimate(
        depth_cm=m.depth_cm,
        estimate=round(centre, 1),
        low=round(float(np.clip(min(low, centre), 0, 100)), 1),
        high=round(float(np.clip(max(high, centre), 0, 100)), 1),
        dry_chance=round(float(np.interp(value, m.points, m.dry_chance)), 3),
        method=method,
    )
