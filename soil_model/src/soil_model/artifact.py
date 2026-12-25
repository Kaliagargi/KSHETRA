"""A model folder: plain number arrays and JSON. Opening it can never run hidden code."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from soil_model.features import FEATURE_VERSION, feature_names
from soil_model.types import BadInput

MANIFEST = "model.json"


@dataclass(frozen=True, slots=True)
class Forest:
    """Decision trees as arrays. `left` is -1 at a leaf; `roots` is each tree's first node."""

    feature: NDArray[np.int32]
    threshold: NDArray[np.float64]
    left: NDArray[np.int32]
    right: NDArray[np.int32]
    value: NDArray[np.float32]
    roots: NDArray[np.int32]

    def predict(self, rows: NDArray[np.float32]) -> NDArray[np.float64]:
        """Average of all trees, one number per row."""
        total = np.zeros(len(rows))
        index = np.arange(len(rows))
        for root in self.roots:
            node = np.full(len(rows), root)
            while True:
                inner = self.left[node] >= 0
                if not inner.any():
                    break
                goes_left = rows[index, self.feature[node]] <= self.threshold[node]
                step = np.where(goes_left, self.left[node], self.right[node])
                node = np.where(inner, step, node)
            total += self.value[node]
        return total / len(self.roots)


@dataclass(frozen=True, slots=True)
class DryModel:
    """A second forest trained only to spot dry days, with its answers calibrated."""

    forest: Forest
    points: tuple[float, ...]
    dry_chance: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class DepthModel:
    depth_cm: int
    forest: Forest
    model_weight: float  # the rest of the weight goes to the water balance
    balance_store: str  # name of the soil store that follows this depth best
    balance_slope: float
    balance_start: float
    points: tuple[float, ...]  # estimates at which the next three were measured
    low_error: tuple[float, ...]
    high_error: tuple[float, ...]
    dry_chance: tuple[float, ...]
    dry_model: DryModel | None = None


@dataclass(frozen=True, slots=True)
class ModelBundle:
    version: str
    status: str
    elevation_m: float
    names: tuple[str, ...]
    limits: dict[str, tuple[float, float]]
    depths: tuple[DepthModel, ...]


def _read_forest(path: Path) -> Forest:
    with np.load(path, allow_pickle=False) as arrays:
        return Forest(**{k: arrays[k] for k in Forest.__slots__})


def read_bundle(folder: Path) -> ModelBundle:
    """Read a model folder. Call this only after its signature or fingerprints were checked."""
    meta = json.loads((folder / MANIFEST).read_text())
    if meta["feature_version"] != FEATURE_VERSION or meta["feature_names"] != feature_names():
        raise BadInput("this model was made for other features")
    depths = []
    for item in meta["depths"]:
        dry = item.get("dry_model")
        depths.append(
            DepthModel(
                depth_cm=item["depth_cm"],
                forest=_read_forest(folder / item["file"]),
                model_weight=item["model_weight"],
                balance_store=item["balance_store"],
                balance_slope=item["balance_slope"],
                balance_start=item["balance_start"],
                points=tuple(item["points"]),
                low_error=tuple(item["low_error"]),
                high_error=tuple(item["high_error"]),
                dry_chance=tuple(item["dry_chance"]),
                dry_model=DryModel(
                    _read_forest(folder / dry["file"]),
                    tuple(dry["points"]),
                    tuple(dry["dry_chance"]),
                )
                if dry
                else None,
            )
        )
    return ModelBundle(
        version=meta["version"],
        status=meta["status"],
        elevation_m=meta["elevation_m"],
        names=tuple(meta["feature_names"]),
        limits={k: (v[0], v[1]) for k, v in meta["limits"].items()},
        depths=tuple(sorted(depths, key=lambda d: d.depth_cm)),
    )
