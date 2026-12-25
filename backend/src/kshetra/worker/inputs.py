"""Collects what one prediction needs: field, weather, images and the sowing date."""

from __future__ import annotations

import io
import logging
from collections.abc import Sequence
from datetime import date, timedelta
from functools import partial
from uuid import UUID

import numpy as np
from soil_model.patches import CellGrid, make_cells
from soil_model.sowing import estimate_sowing
from soil_model.types import Irrigation, SceneValues, WeatherDay

from kshetra.domain.errors import NotFound, NoWeather, SourceDown
from kshetra.domain.seasons import latest_period
from kshetra.domain.types import Field, SowingSource
from kshetra.ports import Clock, Database, FileStore, SatelliteSource, WeatherSource
from kshetra.worker.estimate import Inputs
from kshetra.worker.sources import call_source

HISTORY_DAYS = 400  # the model needs a full year; the rest is spare
FINAL_AFTER_DAYS = 8  # older days no longer change at the weather service
IMAGE_DAYS = 20
MAX_IMAGES = 4
MIN_CLEAR = 0.7
SOWING_IMAGES = 10
SOWING_GAP_DAYS = 8
log = logging.getLogger(__name__)


class InputLoader:
    def __init__(
        self,
        db: Database,
        files: FileStore,
        clock: Clock,
        weather: WeatherSource,
        satellite: SatelliteSource,
    ) -> None:
        self._db = db
        self._files = files
        self._clock = clock
        self._weather = weather
        self._satellite = satellite

    def load_field(self, field_id: UUID) -> Field:
        with self._db.begin() as work:
            field = work.fields.get(field_id)
        if field is None:
            raise NotFound
        return field

    def collect(self, field: Field, weather: Sequence[WeatherDay]) -> Inputs:
        today = self._clock.today_india()
        scenes = self.get_images(field, today - timedelta(days=IMAGE_DAYS), today, MAX_IMAGES)
        sowing = self.get_sowing(field, today)
        with self._db.begin() as work:
            given = work.fields.irrigations(field.id, today - timedelta(days=HISTORY_DAYS))
            soil = work.fields.soil(field.id)
            values = work.crops.approved_values(field.season.crop_id) if field.season else None
        return Inputs(
            field=field,
            today=today,
            weather=tuple(weather),
            observed_until=today - timedelta(days=1),
            irrigations=tuple(
                Irrigation(i.day, i.amount_mm) for i in sorted(given, key=lambda i: i.day)
            ),
            soil=tuple(soil),
            crop_values=values,
            sowing=sowing,
            scenes=tuple(scenes),
            test_data=self._weather.is_test_data,
        )

    def get_weather(self, field: Field) -> list[WeatherDay]:
        """Every day from over a year ago until seven days from now.

        Old days are stored and shared by fields in the same 0.1 degree square, about 11 km.
        """
        today = self._clock.today_india()
        lat, lon = round(field.boundary.centroid.y, 1), round(field.boundary.centroid.x, 1)
        cell, name = f"{lat:.1f},{lon:.1f}", self._weather.name
        first, final = today - timedelta(HISTORY_DAYS), today - timedelta(FINAL_AFTER_DAYS)
        with self._db.begin() as work:
            stored = {w.day: w for w in work.results.weather(cell, first, name)}
        missing = [d for d in _days(first, final) if d not in stored]
        if missing:
            start, end = missing[0], missing[-1]
            fetched = call_source(
                self._db, name, lambda: self._weather.history(lat, lon, start, end)
            )
            complete = [w for w in fetched if w.rain_mm is not None and w.tmax_c is not None]
            with self._db.begin() as work:
                work.results.save_weather(cell, complete)
            stored |= {w.day: w for w in complete}
        recent = call_source(self._db, name, lambda: self._weather.recent_and_forecast(lat, lon))
        all_days = {w.day: w for w in recent} | stored
        wanted = _days(first, today + timedelta(days=7))
        if any(d not in all_days or all_days[d].rain_mm is None for d in wanted):
            raise NoWeather
        return [all_days[d] for d in wanted]

    def get_images(self, field: Field, first: date, last: date, limit: int) -> list[SceneValues]:
        """The newest clear images. Without any, the field still gets a result, only no patches."""
        grid = make_cells(field.boundary)
        try:
            found = call_source(
                self._db, "copernicus", lambda: self._satellite.find(field.boundary, first, last)
            )
            return self._read_images(field, grid, found, limit)
        except SourceDown:
            log.warning("no_images", extra={"field_id": str(field.id)})
            return []

    def _read_images(
        self, field: Field, grid: CellGrid, found: Sequence[tuple[str, date, str]], limit: int
    ) -> list[SceneValues]:
        if not found:
            return []
        with self._db.begin() as work:
            oldest = min(day for _, day, _ in found)
            keys = work.results.scene_keys(field.id, field.version, oldest)
        out: list[SceneValues] = []
        for satellite, day, direction in found:
            if len(out) == limit:
                break
            if key := keys.get((satellite, day)):
                scene: SceneValues | None = _unpack(self._files.read(key), satellite, day)
            else:
                scene = call_source(
                    self._db,
                    "copernicus",
                    partial(self._satellite.fetch, satellite, day, direction, grid),
                )
                if scene is not None:
                    self._store(field, scene, clear_share(scene, grid))
            if scene is not None and clear_share(scene, grid) >= MIN_CLEAR:
                out.append(scene)
        return out

    def _store(self, field: Field, scene: SceneValues, clear: float) -> None:
        key = f"fields/{field.id}/v{field.version}/{scene.satellite}-{scene.day}.npz"
        self._files.write(key, _pack(scene))
        with self._db.begin() as work:
            work.results.save_scene(field.id, field.version, scene, key, clear)

    def get_sowing(self, field: Field, today: date) -> tuple[date, date] | None:
        """The farmer's date, an earlier estimate, or a new estimate from green-up in images."""
        season = field.season
        if season is None:
            return None
        if season.sowing_earliest and season.sowing_latest:
            return season.sowing_earliest, season.sowing_latest
        if field.state is None:
            return None
        with self._db.begin() as work:
            usual = work.crops.period(season.crop_id, field.state)
        period = latest_period(usual, today) if usual else None
        if period is None:
            return None
        points = self._greenness(field, period[0], today)
        guess = estimate_sowing(period, points)
        if guess is not None:
            with self._db.begin() as work:
                work.fields.set_sowing(field.id, *guess, SowingSource.ESTIMATE)
        return guess

    def _greenness(self, field: Field, first: date, last: date) -> list[tuple[date, float]]:
        grid = make_cells(field.boundary)
        try:
            found = call_source(
                self._db, "copernicus", lambda: self._satellite.find(field.boundary, first, last)
            )
            spaced: list[tuple[str, date, str]] = []
            for item in sorted((f for f in found if f[0] == "sentinel-2"), key=lambda f: f[1]):
                if not spaced or (item[1] - spaced[-1][1]).days >= SOWING_GAP_DAYS:
                    spaced.append(item)
            scenes = self._read_images(field, grid, spaced[-SOWING_IMAGES:], SOWING_IMAGES)
        except SourceDown:
            return []
        return [(s.day, float(np.nanmedian(s.bands["ndvi"][grid.inside]))) for s in scenes]


def clear_share(scene: SceneValues, grid: CellGrid) -> float:
    """The share of the field's cells that have a value."""
    band = next(iter(scene.bands.values()))
    return float((~np.isnan(band[grid.inside])).mean()) if grid.inside.any() else 0.0


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def _pack(scene: SceneValues) -> bytes:
    out = io.BytesIO()
    np.savez_compressed(out, allow_pickle=False, **scene.bands)
    return out.getvalue()


def _unpack(data: bytes, satellite: str, day: date) -> SceneValues:
    with np.load(io.BytesIO(data), allow_pickle=False) as arrays:
        return SceneValues(day, satellite, None, {k: arrays[k] for k in arrays.files})
