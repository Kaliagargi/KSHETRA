"""Choose settings on inner folds, then fit. Test rows are never seen here."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LinearRegression
from soil_model.features import STORES_MM, feature_names

from training.config import RunConfig, SearchSpace
from training.splits import site_folds

INNER_FOLDS = 3
WEIGHTS = np.linspace(0, 1, 11)


@dataclass(frozen=True, slots=True)
class Settings:
    trees: int
    min_leaf: int
    max_features: float
    model_weight: float


@dataclass(frozen=True, slots=True)
class FittedDepth:
    depth_cm: int
    settings: Settings
    forest: RandomForestRegressor
    store: str
    balance: LinearRegression
    dry_forest: RandomForestClassifier | None

    def balance_predict(self, rows: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.balance.predict(rows[[self.store]].to_numpy()))

    def predict(self, rows: pd.DataFrame) -> np.ndarray:
        w = self.settings.model_weight
        model = self.forest.predict(rows[feature_names()].to_numpy())
        return np.asarray(w * model + (1 - w) * self.balance_predict(rows))

    def dry_score(self, rows: pd.DataFrame) -> np.ndarray | None:
        if self.dry_forest is None:
            return None
        return np.asarray(self.dry_forest.predict_proba(rows[feature_names()].to_numpy())[:, 1])


def _forest(trees: int, leaf: int, share: float, seed: int) -> dict[str, object]:
    return {
        "n_estimators": trees, "min_samples_leaf": leaf, "max_features": share,
        "max_samples": 0.4, "random_state": seed, "n_jobs": -1,
    }  # fmt: skip


def _fit[T: (RandomForestRegressor, RandomForestClassifier)](
    forest: T, x: np.ndarray, y: pd.Series
) -> T:
    """Fit on all cores, then answer on one: adding trees in a changing order changes the last
    digits, and a run must repeat exactly."""
    forest.fit(x, y)
    forest.n_jobs = 1
    return forest


def best_store(rows: pd.DataFrame) -> str:
    """The soil store that moves most like this depth."""
    names = [f"bucket_{c}" for c in STORES_MM]
    return max(names, key=lambda n: float(np.corrcoef(rows[n], rows["wetness"])[0, 1]))


def tune(rows: pd.DataFrame, space: SearchSpace, seed: int) -> Settings:
    """Try random settings and pick the lowest average error on sites held out inside training."""
    rng = np.random.default_rng(seed)
    folds = site_folds(rows["site"], min(INNER_FOLDS, rows["site"].nunique()), seed)
    best: tuple[float, Settings] | None = None
    for _ in range(space.trials):
        trees = int(rng.integers(space.trees[0], space.trees[1] + 1))
        leaf = int(rng.integers(space.min_leaf[0], space.min_leaf[1] + 1))
        share = float(rng.uniform(*space.max_features))
        model, balance = np.empty(len(rows)), np.empty(len(rows))
        for k in sorted(folds.unique()):
            inner, held = rows[folds != k], (folds == k).to_numpy()
            store = best_store(inner)
            line = LinearRegression().fit(inner[[store]].to_numpy(), inner["wetness"])
            forest = RandomForestRegressor(**_forest(trees, leaf, share, seed))
            _fit(forest, inner[feature_names()].to_numpy(), inner["wetness"])
            model[held] = forest.predict(rows.loc[held, feature_names()].to_numpy())
            balance[held] = line.predict(rows.loc[held, [store]].to_numpy())
        for w in WEIGHTS:
            error = float(np.abs(w * model + (1 - w) * balance - rows["wetness"]).mean())
            if best is None or error < best[0]:
                best = (error, Settings(trees, leaf, share, float(w)))
    if best is None:
        raise ValueError("search.trials must be at least 1")
    return best[1]


def fit_depth(rows: pd.DataFrame, settings: Settings, config: RunConfig) -> FittedDepth:
    """Fit one depth with settings already chosen."""
    x, y = rows[feature_names()].to_numpy(), rows["wetness"]
    options = _forest(settings.trees, settings.min_leaf, settings.max_features, config.seed)
    store = best_store(rows)
    dry = None
    if config.dry_classifier:
        dry = _fit(RandomForestClassifier(**options), x, y < config.dry_limit / 100)
    return FittedDepth(
        depth_cm=int(rows["depth_cm"].iloc[0]),
        settings=settings,
        forest=_fit(RandomForestRegressor(**options), x, y),
        store=store,
        balance=LinearRegression().fit(rows[[store]].to_numpy(), y),
        dry_forest=dry,
    )
