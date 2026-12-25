"""Weather, images, predictions and soil samples."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict
from datetime import date, datetime
from typing import Any
from uuid import UUID

import shapely
from soil_model.types import (
    Advice,
    DepthEstimate,
    Label,
    Method,
    Patch,
    PatchLabel,
    Reason,
    SceneValues,
    WeatherDay,
)
from sqlalchemy import Connection, text

from kshetra.domain.types import Comparison, NewSample, Prediction

DEPTHS_CM = (5, 10, 20, 50, 100)


class SqlResults:
    def __init__(self, connection: Connection) -> None:
        self._db = connection

    def save(self, prediction: Prediction) -> UUID:
        """All parts in one transaction. The same inputs on the same day are saved once."""
        p, a = prediction, prediction.advice
        self._db.execute(
            text("INSERT INTO model_versions VALUES (:v, :s) ON CONFLICT DO NOTHING"),
            {"v": p.model_version, "s": p.model_status},
        )
        sql = """INSERT INTO predictions (field_id, boundary_version, run_date, model_version,
                     input_hash, weather_day, weather_source, image_day, test_data, label,
                     first_day, last_day, chances, reasons)
                 VALUES (:field, :version, :run, :model, :hash, :weather, :source, :image, :test,
                     :label, :first, :last, CAST(:chances AS jsonb), CAST(:reasons AS jsonb))
                 ON CONFLICT (field_id, run_date, input_hash) DO NOTHING RETURNING id"""
        values = {
            "field": p.field_id,
            "version": p.boundary_version,
            "run": p.run_date,
            "model": p.model_version,
            "hash": p.input_hash,
            "weather": p.weather_day,
            "source": p.weather_source,
            "image": p.image_day,
            "test": p.test_data,
            "label": a.label.value,
            "first": a.first_day,
            "last": a.last_day,
            "chances": json.dumps(a.chances),
            "reasons": json.dumps([{"code": r.code, "values": r.values} for r in a.reasons]),
        }
        new_id: UUID | None = self._db.execute(text(sql), values).scalar()
        if new_id is None:
            find = """SELECT id FROM predictions
                      WHERE field_id = :field AND run_date = :run AND input_hash = :hash"""
            old: UUID = self._db.execute(text(find), values).scalar_one()
            return old
        depths = """INSERT INTO prediction_depths VALUES
                        (:p, :depth, :estimate, :low, :high, :chance, :method)"""
        self._db.execute(
            text(depths),
            [
                {
                    "p": new_id,
                    "depth": d.depth_cm,
                    "estimate": d.estimate,
                    "low": d.low,
                    "high": d.high,
                    "chance": d.dry_chance,
                    "method": d.method.value,
                }
                for d in p.depths
            ],
        )
        if p.patches:
            patches = """INSERT INTO prediction_patches VALUES
                             (:p, :n, ST_GeomFromWKB(:shape, 4326), :area, :difference, :label)"""
            self._db.execute(
                text(patches),
                [
                    {
                        "p": new_id,
                        "n": n,
                        "shape": shapely.to_wkb(x.shape),
                        "area": x.area_ha,
                        "difference": x.difference,
                        "label": x.label.value,
                    }
                    for n, x in enumerate(p.patches)
                ],
            )
        return new_id

    def latest(self, field_id: UUID) -> Prediction | None:
        """The newest result for the field's present boundary."""
        sql = """SELECT p.*, m.status AS model_status FROM predictions p
                 JOIN fields f ON f.id = p.field_id AND f.version = p.boundary_version
                 JOIN model_versions m ON m.version = p.model_version
                 WHERE p.field_id = :f ORDER BY p.created_at DESC LIMIT 1"""
        row = self._db.execute(text(sql), {"f": field_id}).one_or_none()
        return self._read(row) if row else None

    def _read(self, row: Any) -> Prediction:
        depths = """SELECT depth_cm, estimate, low, high, dry_chance, method
                    FROM prediction_depths WHERE prediction_id = :p ORDER BY depth_cm"""
        patches = """SELECT ST_AsBinary(shape) AS shape, area_ha, difference, label
                     FROM prediction_patches WHERE prediction_id = :p ORDER BY number"""
        return Prediction(
            id=row.id,
            field_id=row.field_id,
            boundary_version=row.boundary_version,
            run_date=row.run_date,
            model_version=row.model_version,
            model_status=row.model_status,
            input_hash=row.input_hash,
            weather_day=row.weather_day,
            weather_source=row.weather_source,
            image_day=row.image_day,
            test_data=row.test_data,
            created_at=row.created_at,
            advice=Advice(
                label=Label(row.label),
                first_day=row.first_day,
                last_day=row.last_day,
                chances=tuple(row.chances),
                reasons=tuple(Reason(r["code"], r["values"]) for r in row.reasons),
            ),
            depths=tuple(
                DepthEstimate(d.depth_cm, d.estimate, d.low, d.high, d.dry_chance, Method(d.method))
                for d in self._db.execute(text(depths), {"p": row.id})
            ),
            patches=tuple(
                Patch(
                    shapely.from_wkb(bytes(x.shape)), x.area_ha, x.difference, PatchLabel(x.label)
                )
                for x in self._db.execute(text(patches), {"p": row.id})
            ),
        )

    def has_run(self, field_id: UUID, run_date: date) -> bool:
        sql = "SELECT EXISTS (SELECT FROM predictions WHERE field_id = :f AND run_date = :d)"
        return bool(self._db.execute(text(sql), {"f": field_id, "d": run_date}).scalar())

    def add_sample(self, sample: NewSample, user_id: UUID) -> UUID:
        """Linked to the newest real prediction that was saved before the sample was taken."""
        find = """SELECT id FROM predictions
                  WHERE field_id = :f AND created_at < :t AND NOT test_data
                  ORDER BY created_at DESC LIMIT 1"""
        before = self._db.execute(text(find), {"f": sample.field_id, "t": sample.taken_at}).scalar()
        sql = """INSERT INTO soil_samples (field_id, user_id, prediction_id, place, top_cm,
                     bottom_cm, taken_at, moisture_pct, by_weight, bulk_density, method)
                 VALUES (:f, :u, :p, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), :top, :bottom,
                     :taken, :moisture, :weight, :density, :method) RETURNING id"""
        values = {
            "f": sample.field_id,
            "u": user_id,
            "p": before,
            "lon": sample.lon,
            "lat": sample.lat,
            "top": sample.top_cm,
            "bottom": sample.bottom_cm,
            "taken": sample.taken_at,
            "moisture": sample.moisture_pct,
            "weight": sample.by_weight,
            "density": sample.bulk_density,
            "method": sample.method,
        }
        new_id: UUID = self._db.execute(text(sql), values).scalar_one()
        return new_id

    def comparisons(self) -> list[Comparison]:
        """Each sample beside what was predicted earlier for the nearest depth."""
        sql = """SELECT f.name, s.taken_at, d.depth_cm, d.estimate, d.low, d.high,
                        s.moisture_pct, s.by_weight, s.bulk_density
                 FROM soil_samples s
                 JOIN fields f ON f.id = s.field_id
                 JOIN LATERAL (
                     SELECT * FROM prediction_depths WHERE prediction_id = s.prediction_id
                     ORDER BY abs(depth_cm - (s.top_cm + s.bottom_cm) / 2), depth_cm LIMIT 1
                 ) d ON true
                 ORDER BY s.taken_at DESC LIMIT 1000"""
        return [Comparison(*r) for r in self._db.execute(text(sql))]

    def weather(self, cell: str, first: date, source: str) -> list[WeatherDay]:
        sql = """SELECT day, rain_mm, tmin_c, tmax_c, humidity_pct, wind_ms, solar_mj, source
                 FROM weather_days WHERE cell = :c AND source = :s AND day >= :d ORDER BY day"""
        rows = self._db.execute(text(sql), {"c": cell, "s": source, "d": first})
        return [WeatherDay(*r) for r in rows]

    def recent_weather(self, cell: str, source: str) -> tuple[datetime, list[WeatherDay]] | None:
        sql = "SELECT fetched_at, days FROM weather_recent WHERE cell = :c AND source = :s"
        row = self._db.execute(text(sql), {"c": cell, "s": source}).one_or_none()
        if row is None:
            return None
        days = [WeatherDay(**(d | {"day": date.fromisoformat(d["day"])})) for d in row.days]
        return row.fetched_at, days

    def save_recent_weather(
        self, cell: str, source: str, at: datetime, days: Sequence[WeatherDay]
    ) -> None:
        sql = """INSERT INTO weather_recent VALUES (:c, :s, :at, CAST(:days AS jsonb))
                 ON CONFLICT (cell, source) DO UPDATE SET
                     fetched_at = excluded.fetched_at, days = excluded.days"""
        found = json.dumps([asdict(d) for d in days], default=str)
        self._db.execute(text(sql), {"c": cell, "s": source, "at": at, "days": found})

    def save_weather(self, cell: str, days: Sequence[WeatherDay]) -> None:
        sql = """INSERT INTO weather_days (cell, source, day, rain_mm, tmin_c, tmax_c,
                     humidity_pct, wind_ms, solar_mj)
                 VALUES (:c, :source, :day, :rain, :tmin, :tmax, :humidity, :wind, :solar)
                 ON CONFLICT (cell, source, day) DO UPDATE SET
                     rain_mm = excluded.rain_mm, tmin_c = excluded.tmin_c,
                     tmax_c = excluded.tmax_c, humidity_pct = excluded.humidity_pct,
                     wind_ms = excluded.wind_ms, solar_mj = excluded.solar_mj"""
        rows = [
            {
                "c": cell,
                "source": d.source,
                "day": d.day,
                "rain": d.rain_mm,
                "tmin": d.tmin_c,
                "tmax": d.tmax_c,
                "humidity": d.humidity_pct,
                "wind": d.wind_ms,
                "solar": d.solar_mj,
            }
            for d in days
        ]
        if rows:
            self._db.execute(text(sql), rows)

    def scene_keys(self, field_id: UUID, version: int, since: date) -> dict[tuple[str, date], str]:
        sql = """SELECT satellite, day, file_key FROM scenes
                 WHERE field_id = :f AND boundary_version = :v AND day >= :d"""
        rows = self._db.execute(text(sql), {"f": field_id, "v": version, "d": since})
        return {(r.satellite, r.day): r.file_key for r in rows}

    def save_scene(
        self, field_id: UUID, version: int, scene: SceneValues, key: str, clear: float
    ) -> None:
        sql = """INSERT INTO scenes VALUES (:f, :v, :s, :dir, :d, :k, :c)
                 ON CONFLICT DO NOTHING"""
        values = {
            "f": field_id,
            "v": version,
            "s": scene.satellite,
            "dir": scene.direction or "",
            "d": scene.day,
            "k": key,
            "c": clear,
        }
        self._db.execute(text(sql), values)
