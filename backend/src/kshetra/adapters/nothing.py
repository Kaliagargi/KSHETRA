"""Used when a service has no key yet. The app works without it and says what is missing."""

from __future__ import annotations

from datetime import date

from shapely.geometry import Polygon
from soil_model.patches import CellGrid
from soil_model.types import SceneValues

from kshetra.domain.types import SourcePage


class NoImages:
    def find(self, boundary: Polygon, first: date, last: date) -> list[tuple[str, date, str]]:
        return []

    def fetch(
        self, satellite: str, day: date, direction: str, grid: CellGrid
    ) -> SceneValues | None:
        return None


class NoSearch:
    def search(self, query: str) -> list[SourcePage]:
        return []
