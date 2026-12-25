"""Spread the field's estimate over 20 m cells, then join cells into patches.

No measurement inside an Indian field has checked this step yet. It says which parts are
probably drier than the rest of the field. It does not measure how dry they are.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from pyproj import Transformer
from shapely import transform, unary_union
from shapely.geometry import box
from shapely.geometry.base import BaseGeometry

from soil_model.types import Patch, PatchLabel, SceneValues

CELL_M = 20
MIN_CLEAR_CELLS = 10
MIN_PATCH_CELLS = 4
LIMIT_POINTS = 15.0  # most a cell may differ from the field; a cautious guess, not measured
POINTS_PER_SPREAD = 5.0  # points for one typical within-field difference; also a guess
LABEL_POINTS = 5.0
WETNESS_BANDS = {"sentinel-2": "ndmi", "sentinel-1": "vv_db"}


@dataclass(frozen=True, slots=True)
class CellGrid:
    """A grid in metres (UTM). Row 0 is the northern edge, as in satellite images."""

    epsg: int
    west: float
    north: float
    rows: int
    cols: int
    inside: NDArray[np.bool_]
    boundary: BaseGeometry  # in the grid's metres
    size_m: int = CELL_M

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        """West, south, east, north in metres."""
        return (
            self.west,
            self.north - self.rows * self.size_m,
            self.west + self.cols * self.size_m,
            self.north,
        )

    def cell(self, row: int, col: int) -> BaseGeometry:
        left, top = self.west + col * self.size_m, self.north - row * self.size_m
        return box(left, top - self.size_m, left + self.size_m, top)


def project(shape: BaseGeometry, source: int, target: int) -> BaseGeometry:
    """Move a shape between coordinate systems given by EPSG number, x before y."""
    convert = Transformer.from_crs(source, target, always_xy=True).transform
    return transform(shape, convert, interleaved=False)


def utm_epsg(lon: float, lat: float) -> int:
    return (32600 if lat >= 0 else 32700) + int((lon + 180) // 6) + 1


def make_cells(boundary: BaseGeometry, size_m: int = CELL_M) -> CellGrid:
    """Cells with at least half their area inside a longitude-latitude boundary."""
    epsg = utm_epsg(boundary.centroid.x, boundary.centroid.y)
    flat = project(boundary, 4326, epsg)
    west0, south0, east0, north0 = flat.bounds
    west, north = math.floor(west0 / size_m) * size_m, math.ceil(north0 / size_m) * size_m
    cols = math.ceil((east0 - west) / size_m)
    rows = math.ceil((north - south0) / size_m)
    grid = CellGrid(epsg, west, north, rows, cols, np.zeros((rows, cols), dtype=bool), flat, size_m)
    for r in range(rows):
        for c in range(cols):
            share = grid.cell(r, c).intersection(flat).area / size_m**2
            grid.inside[r, c] = share >= 0.5
    return grid


def cell_difference(grid: CellGrid, scenes: Sequence[SceneValues]) -> NDArray[np.float64] | None:
    """How wet each cell looks against the field's middle value, in typical-difference units.

    Each image is compared only with itself, so date and viewing direction cancel out.
    Returns None when no image has enough clear cells. A cell without data counts as average.
    """
    scores = []
    for scene in scenes:
        band = scene.bands[WETNESS_BANDS[scene.satellite]]
        if band.shape != grid.inside.shape:
            raise ValueError("image and grid have different shapes")
        values = np.where(grid.inside, band, np.nan)
        clear = values[~np.isnan(values)]
        if len(clear) < MIN_CLEAR_CELLS:
            continue
        middle = float(np.median(clear))
        spread = 1.4826 * float(np.median(np.abs(clear - middle)))
        if spread < 1e-6:
            continue
        scores.append(np.clip((values - middle) / spread, -3, 3))
    if not scores:
        return None
    stack = np.stack(scores)
    known = ~np.isnan(stack)
    total = np.where(known, stack, 0).sum(axis=0)
    average: NDArray[np.float64] = total / np.maximum(known.sum(axis=0), 1)
    return average


def adjust_cells(
    grid: CellGrid, differences: NDArray[np.float64], limit: float = LIMIT_POINTS
) -> NDArray[np.float64]:
    """Points to add to the field estimate for each cell; NaN outside the field.

    Cells are kept within `limit`, and the average over the field stays zero.
    """
    points = np.where(grid.inside, differences * POINTS_PER_SPREAD, np.nan)
    inside = points[grid.inside]
    # Shift until the clipped values average zero. The clipped mean only grows with the shift.
    low, high = -2 * limit - abs(inside).max(), 2 * limit + abs(inside).max()
    for _ in range(60):
        shift = (low + high) / 2
        if np.clip(inside + shift, -limit, limit).mean() > 0:
            high = shift
        else:
            low = shift
    points[grid.inside] = np.clip(inside + (low + high) / 2, -limit, limit)
    return points


def join_patches(
    grid: CellGrid, points: NDArray[np.float64], min_cells: int = MIN_PATCH_CELLS
) -> list[Patch]:
    """Neighbouring cells of one class become one patch. Small patches are left out."""
    labels = np.full(points.shape, "", dtype=object)
    with np.errstate(invalid="ignore"):
        labels[points <= -LABEL_POINTS] = PatchLabel.DRIER
        labels[points >= LABEL_POINTS] = PatchLabel.WETTER
        labels[np.abs(points) < LABEL_POINTS] = PatchLabel.SIMILAR
    labels[~grid.inside] = ""
    out = []
    for cells in _groups(labels):
        if len(cells) < min_cells:
            continue
        shape = unary_union([grid.cell(r, c) for r, c in cells]).intersection(grid.boundary)
        out.append(
            Patch(
                shape=project(shape, grid.epsg, 4326),
                area_ha=round(shape.area / 10_000, 3),
                difference=round(float(np.mean([points[r, c] for r, c in cells])), 1),
                label=PatchLabel(labels[cells[0]]),
            )
        )
    return sorted(out, key=lambda p: p.difference)


def _groups(labels: NDArray[np.object_]) -> list[list[tuple[int, int]]]:
    """Cells that share an edge and a label."""
    seen = labels == ""
    groups = []
    for start in zip(*np.nonzero(~seen), strict=True):
        if seen[start]:
            continue
        seen[start] = True
        todo, group = [(int(start[0]), int(start[1]))], []
        while todo:
            r, c = todo.pop()
            group.append((r, c))
            for n in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                ok = 0 <= n[0] < labels.shape[0] and 0 <= n[1] < labels.shape[1]
                if ok and not seen[n] and labels[n] == labels[r, c]:
                    seen[n] = True
                    todo.append(n)
        groups.append(group)
    return groups
