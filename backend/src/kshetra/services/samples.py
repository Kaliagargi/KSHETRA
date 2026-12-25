"""Soil samples taken by the research centre, and how predictions compare with them."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

import numpy as np
from shapely.geometry import Point

from kshetra.domain.errors import NotFound, SampleInvalid
from kshetra.domain.types import Comparison, NewSample, User
from kshetra.ports import Deps
from kshetra.services.common import record, require

MIN_PAIRS = 10
EDGE_DEGREES = 0.0002  # about 20 m, for phone position errors


@dataclass(frozen=True, slots=True)
class DepthResult:
    """`agreement` is a rank correlation: 1 means the wettest sample was predicted wettest.

    A sample is water content and a prediction is relative wetness, so the two numbers
    cannot be subtracted. Whether they rise and fall together can be measured.
    """

    depth_cm: int
    pairs: int
    agreement: float | None


def add_sample(deps: Deps, user: User, sample: NewSample) -> UUID:
    require(user, "sample.add")
    if sample.taken_at > deps.clock.now():
        raise SampleInvalid("taken_at")
    with deps.db.begin(user) as work:
        field = work.fields.get(sample.field_id)
        if field is None or not field.shared:
            raise NotFound
        if field.boundary.distance(Point(sample.lon, sample.lat)) > EDGE_DEGREES:
            raise SampleInvalid("place")
        sample_id = work.results.add_sample(sample, user.id)
        record(work, user, "sample.add", sample_id)
    return sample_id


def compare_samples(deps: Deps, user: User) -> tuple[list[Comparison], list[DepthResult]]:
    """All pairs, and one number per depth once there are at least 10 pairs."""
    require(user, "sample.compare")
    with deps.db.begin(user) as work:
        pairs = work.results.comparisons()
    by_depth: dict[int, list[tuple[float, float]]] = defaultdict(list)
    for p in pairs:
        if (water := volume_pct(p)) is not None:
            by_depth[p.depth_cm].append((p.predicted, water))
    return pairs, [
        DepthResult(depth, len(rows), rank_agreement(rows))
        for depth, rows in sorted(by_depth.items())
    ]


def volume_pct(pair: Comparison) -> float | None:
    """Water by volume. By weight it needs the soil's density; without it, no guess is made."""
    if not pair.by_weight:
        return pair.moisture_pct
    return pair.moisture_pct * pair.bulk_density if pair.bulk_density else None


def rank_agreement(rows: list[tuple[float, float]]) -> float | None:
    if len(rows) < MIN_PAIRS:
        return None
    a, b = (_ranks(np.array(column)) for column in zip(*rows, strict=True))
    if a.std() == 0 or b.std() == 0:
        return None
    return round(float(np.corrcoef(a, b)[0, 1]), 2)


def _ranks(values: np.ndarray) -> np.ndarray:
    """Equal values share the average of their ranks."""
    below = (values[:, None] > values[None, :]).sum(axis=1)
    equal = (values[:, None] == values[None, :]).sum(axis=1)
    ranks: np.ndarray = below + (equal - 1) / 2
    return ranks
