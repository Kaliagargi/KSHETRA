"""Checks on a field boundary drawn by a farmer."""

from __future__ import annotations

from typing import Any

from pyproj import Geod
from shapely.geometry import Polygon

from kshetra.domain.errors import AreaOutOfRange, BoundaryInvalid, BoundaryOutsideIndia

MAX_POINTS = 500
MIN_HA, MAX_HA = 0.05, 100.0
# A box around India. It also covers parts of neighbouring countries, which is accepted: the
# check exists to catch swapped or mistyped coordinates.
INDIA = (68.0, 6.5, 97.5, 37.1)
EARTH = Geod(ellps="WGS84")


def check_boundary(raw: dict[str, Any]) -> tuple[Polygon, float]:
    """The shape and its area in hectares, or an error that says which rule was broken."""
    rings = raw.get("coordinates")
    if raw.get("type") != "Polygon" or not isinstance(rings, list) or len(rings) != 1:
        raise BoundaryInvalid("expected a polygon without holes")
    ring = rings[0]
    if not isinstance(ring, list) or not 4 <= len(ring) <= MAX_POINTS + 1:
        raise BoundaryInvalid(f"expected 3 to {MAX_POINTS} corners")
    try:
        points = [(float(p[0]), float(p[1])) for p in ring]
    except (TypeError, ValueError, IndexError, KeyError) as error:
        raise BoundaryInvalid("corners must be pairs of numbers") from error
    if points[0] != points[-1]:
        raise BoundaryInvalid("the boundary is not closed")
    if not all(INDIA[0] <= x <= INDIA[2] and INDIA[1] <= y <= INDIA[3] for x, y in points):
        raise BoundaryOutsideIndia
    shape = Polygon(points)
    if not shape.is_valid or shape.is_empty:
        raise BoundaryInvalid("lines cross each other")
    area_ha = area_hectares(shape)
    if not MIN_HA <= area_ha <= MAX_HA:
        raise AreaOutOfRange
    return shape, area_ha


def area_hectares(shape: Polygon) -> float:
    """Area on the curved surface of the earth."""
    return round(abs(EARTH.geometry_area_perimeter(shape)[0]) / 10_000, 3)
