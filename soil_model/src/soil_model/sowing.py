"""Estimate when a field was sown from how its greenness rose."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta

EMERGENCE_DAYS = (5, 20)  # days from sowing until a satellite sees green; not checked locally
RISE = 0.10


def estimate_sowing(
    period: tuple[date, date], greenness: Sequence[tuple[date, float]]
) -> tuple[date, date] | None:
    """Earliest and latest likely sowing day, never outside the usual period.

    `greenness` is the field's middle NDVI on clear days. Returns None when no clear start of
    greening is seen, or when it does not fit the usual period.
    """
    points = sorted(greenness)
    if len(points) < 3:
        return None
    lowest = min(range(len(points)), key=lambda i: points[i][1])
    base = points[lowest][1]
    for i in range(lowest + 1, len(points)):
        stays = i + 1 == len(points) or points[i + 1][1] >= base + RISE
        if points[i][1] >= base + RISE and stays:
            earliest = points[i - 1][0] - timedelta(days=EMERGENCE_DAYS[1])
            latest = points[i][0] - timedelta(days=EMERGENCE_DAYS[0])
            first, last = max(earliest, period[0]), min(latest, period[1])
            return (first, last) if first <= last else None
    return None
