"""Honest scores: only places and years the model has not seen."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression

from training.config import RunConfig
from training.fit import Settings, fit_depth, tune
from training.splits import check_no_leak, site_folds

BINS = 6


def cross_test(rows: pd.DataFrame, config: RunConfig) -> tuple[pd.DataFrame, list[Settings]]:
    """Test every site with a model that never saw it, in years the model never saw."""
    folds = site_folds(rows["site"], config.folds.count, config.seed)
    parts, chosen = [], []
    for k in sorted(folds.unique()):
        train = rows[(folds != k) & rows["day"].dt.year.between(*config.train_years)]
        test = rows[(folds == k) & rows["day"].dt.year.between(*config.test_years)]
        if test.empty:
            continue
        check_no_leak(train, test)
        settings = tune(train, config.search, config.seed)
        model = fit_depth(train, settings, config)
        since = IsotonicRegression(out_of_bounds="clip", increasing=False)
        since.fit(train["days_since_5mm"], train["wetness"])
        keep = test[["station", "site", "day", "depth_cm", "wetness", "tmean_30"]]
        parts.append(
            keep.assign(
                predicted=model.predict(test),
                balance=model.balance_predict(test),
                days_since_rain=since.predict(test["days_since_5mm"]),
                dry_score=model.dry_score(test),
            )
        )
        chosen.append(settings)
    return pd.concat(parts, ignore_index=True), chosen


def range_table(tested: pd.DataFrame, dry_limit: float) -> dict[str, list[float]]:
    """How far off the estimate usually is, and how often soil is dry, by size of estimate."""
    error = tested["wetness"] - tested["predicted"]
    return _by_bin(
        tested["predicted"],
        {
            "low_error": lambda i: float(error[i].quantile(0.1)),
            "high_error": lambda i: float(error[i].quantile(0.9)),
            "dry_chance": lambda i: float((tested["wetness"][i] < dry_limit / 100).mean()),
        },
    )


def dry_table(tested: pd.DataFrame, dry_limit: float) -> dict[str, list[float]]:
    """What a dry score really means, measured on unseen sites."""
    truly = tested["wetness"] < dry_limit / 100
    return _by_bin(tested["dry_score"], {"dry_chance": lambda i: float(truly[i].mean())})


def _by_bin(
    by: pd.Series, columns: dict[str, Callable[[pd.Index], float]]
) -> dict[str, list[float]]:
    bins = pd.qcut(by, BINS, labels=False, duplicates="drop")
    out: dict[str, list[float]] = {"points": []} | {c: [] for c in columns}
    for _, index in by.groupby(bins).groups.items():
        out["points"].append(float(by[index].mean()))
        for name, rule in columns.items():
            out[name].append(rule(index))
    return out


def coverage(tested: pd.DataFrame, dry_limit: float, seed: int) -> float:
    """Share of readings inside the 80% range, with the range built on other sites."""
    sites = tested["site"].drop_duplicates().sample(frac=0.5, random_state=seed)
    a, b = tested[tested["site"].isin(sites)], tested[~tested["site"].isin(sites)]
    t = range_table(a, dry_limit)
    low = b["predicted"] + np.interp(b["predicted"], t["points"], t["low_error"])
    high = b["predicted"] + np.interp(b["predicted"], t["points"], t["high_error"])
    return float(((b["wetness"] >= low) & (b["wetness"] <= high)).mean())


def score(tested: pd.DataFrame, config: RunConfig) -> dict[str, dict[str, float]]:
    """Scores on all sites and on warm sites, with the simple methods beside the model."""
    warm = tested.groupby("station")["tmean_30"].transform("mean") >= config.warm_site_c
    out = {}
    for name, rows in (("all", tested), ("warm", tested[warm])):
        if rows.empty:
            continue
        limit = config.dry_limit / 100
        truly = rows["wetness"] < limit
        called = rows["dry_score"] >= 0.5 if config.dry_classifier else rows["predicted"] < limit
        low, high = gain_range(rows, "balance", config.seed)
        out[name] = {
            "sites": int(rows["site"].nunique()),
            "error": 100 * float((rows["predicted"] - rows["wetness"]).abs().mean()),
            "error_balance": 100 * float((rows["balance"] - rows["wetness"]).abs().mean()),
            "error_days_since_rain": 100
            * float((rows["days_since_rain"] - rows["wetness"]).abs().mean()),
            "gain_low": low,
            "gain_high": high,
            "dry_is_right": float(truly[called].mean()) if called.any() else float("nan"),
            "dry_days_caught": float(called[truly].mean()) if truly.any() else float("nan"),
        }
    out["all"]["range_coverage"] = coverage(tested, config.dry_limit, config.seed)
    return out


def gain_range(
    tested: pd.DataFrame, baseline: str, seed: int, repeats: int = 1000
) -> tuple[float, float]:
    """95% range of the error saved against a baseline, in points.

    Whole sites are resampled, because days at one site are near copies of each other.
    """
    saved = (tested[baseline] - tested["wetness"]).abs() - (
        tested["predicted"] - tested["wetness"]
    ).abs()
    by_site = saved.groupby(tested["site"]).agg(["sum", "count"]).to_numpy()
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(by_site), (repeats, len(by_site)))
    sums = by_site[picks].sum(axis=1)
    low, high = np.quantile(100 * sums[:, 0] / sums[:, 1], [0.025, 0.975])
    return float(low), float(high)


def open_locked_test(candidate: str, record: Path) -> None:
    """The locked test may be opened once per candidate. Each opening is written down first."""
    opened: dict[str, str] = json.loads(record.read_text()) if record.exists() else {}
    if candidate in opened:
        raise RuntimeError(f"{candidate} already used the locked test on {opened[candidate]}")
    opened[candidate] = datetime.now(UTC).isoformat(timespec="seconds")
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps(opened, indent=2))
