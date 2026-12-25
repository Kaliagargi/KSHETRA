"""One settings file per run. Unknown or missing keys stop the run."""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True, slots=True)
class CleanRules:
    min_theta: float
    max_theta: float
    max_jump: float
    min_soil_temp_c: float
    min_days: int
    min_range: float


@dataclass(frozen=True, slots=True)
class FoldRules:
    count: int
    min_km: float


@dataclass(frozen=True, slots=True)
class SearchSpace:
    trials: int
    trees: tuple[int, int]
    min_leaf: tuple[int, int]
    max_features: tuple[float, float]


@dataclass(frozen=True, slots=True)
class RunConfig:
    name: str
    seed: int
    depths_cm: tuple[int, ...]
    train_years: tuple[int, int]
    test_years: tuple[int, int]
    folds: FoldRules
    clean: CleanRules
    search: SearchSpace
    dry_limit: float
    dry_classifier: bool
    every_nth_day: int
    warm_site_c: float
    elevation_m: float

    def __post_init__(self) -> None:
        if self.train_years[1] >= self.test_years[0]:
            raise ValueError("test years must come after training years")


def load_config(path: Path) -> RunConfig:
    raw: dict[str, Any] = yaml.safe_load(path.read_text())
    raw["folds"] = _make(FoldRules, raw["folds"])
    raw["clean"] = _make(CleanRules, raw["clean"])
    raw["search"] = _make(SearchSpace, raw["search"])
    return _make(RunConfig, raw)


def _make[T](kind: type[T], raw: dict[str, Any]) -> T:
    names = {f.name for f in fields(kind)}  # type: ignore[arg-type]
    if names != raw.keys():
        raise ValueError(f"{kind.__name__}: wrong or missing settings {sorted(names ^ raw.keys())}")
    return kind(**{k: tuple(v) if isinstance(v, list) else v for k, v in raw.items()})
