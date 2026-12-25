"""Fields and what belongs to them."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any
from uuid import UUID

import shapely
from shapely.geometry import Polygon
from soil_model.types import SoilLayer
from sqlalchemy import Connection, text

from kshetra.domain.types import (
    Field,
    FieldSummary,
    IrrigationRecord,
    Season,
    SowingSource,
)

# A crop is ready for advice when one version of its values was approved.
FIELD = """
SELECT f.id, f.owner_id, f.name, ST_AsBinary(f.boundary) AS shape, f.area_ha, f.state, f.version,
       s.id AS season_id, s.crop_id, c.name AS crop_name, s.sowing_earliest, s.sowing_latest,
       s.sowing_source,
       EXISTS (SELECT FROM crop_values v
               WHERE v.crop_id = s.crop_id AND v.approved_at IS NOT NULL) AS crop_ready,
       EXISTS (SELECT FROM field_shares x WHERE x.field_id = f.id) AS shared
FROM fields f
LEFT JOIN crop_seasons s ON s.field_id = f.id AND s.ended_at IS NULL
LEFT JOIN crops c ON c.id = s.crop_id
WHERE f.id = :id"""
SUMMARY = """
SELECT f.id, f.name, f.area_ha, c.name AS crop_name, p.label, p.run_date
FROM fields f
LEFT JOIN crop_seasons s ON s.field_id = f.id AND s.ended_at IS NULL
LEFT JOIN crops c ON c.id = s.crop_id
LEFT JOIN LATERAL (
    SELECT label, run_date FROM predictions
    WHERE field_id = f.id AND boundary_version = f.version
    ORDER BY created_at DESC LIMIT 1
) p ON true
WHERE {where}
ORDER BY f.name, f.id LIMIT :limit OFFSET :offset"""


def _summary(row: Any) -> FieldSummary:
    return FieldSummary(row.id, row.name, row.area_ha, row.crop_name, row.label, row.run_date)


class SqlFields:
    def __init__(self, connection: Connection) -> None:
        self._db = connection

    def add(
        self, owner_id: UUID, name: str, boundary: Polygon, area_ha: float, state: str | None
    ) -> UUID:
        sql = """INSERT INTO fields (owner_id, name, boundary, area_ha, state)
                 VALUES (:owner, :name, ST_GeomFromWKB(:shape, 4326), :area, :state)
                 RETURNING id"""
        values = {
            "owner": owner_id,
            "name": name,
            "shape": shapely.to_wkb(boundary),
            "area": area_ha,
            "state": state,
        }
        field_id: UUID = self._db.execute(text(sql), values).scalar_one()
        return field_id

    def get(self, field_id: UUID) -> Field | None:
        row = self._db.execute(text(FIELD), {"id": field_id}).one_or_none()
        if row is None:
            return None
        season = None
        if row.season_id is not None:
            season = Season(
                id=row.season_id,
                crop_id=row.crop_id,
                crop_name=row.crop_name,
                sowing_earliest=row.sowing_earliest,
                sowing_latest=row.sowing_latest,
                sowing_source=SowingSource(row.sowing_source),
                crop_ready=row.crop_ready,
            )
        shape = shapely.from_wkb(bytes(row.shape))
        assert isinstance(shape, Polygon)
        return Field(
            id=row.id,
            owner_id=row.owner_id,
            name=row.name,
            boundary=shape,
            area_ha=row.area_ha,
            state=row.state,
            version=row.version,
            season=season,
            shared=row.shared,
        )

    def list_all(self, owner_id: UUID, limit: int, offset: int) -> list[FieldSummary]:
        sql = SUMMARY.format(where="f.owner_id = :owner")
        rows = self._db.execute(text(sql), {"owner": owner_id, "limit": limit, "offset": offset})
        return [_summary(r) for r in rows]

    def list_shared(self, limit: int, offset: int) -> list[FieldSummary]:
        sql = SUMMARY.format(where="app_shared(f.id)")
        rows = self._db.execute(text(sql), {"limit": limit, "offset": offset})
        return [_summary(r) for r in rows]

    def change(
        self,
        field_id: UUID,
        version: int,
        name: str | None,
        boundary: Polygon | None,
        area_ha: float | None,
    ) -> bool:
        """False when someone else changed the field first. A new shape gets a new version."""
        sql = """UPDATE fields SET
                     name = coalesce(:name, name),
                     boundary = coalesce(ST_GeomFromWKB(CAST(:shape AS bytea), 4326), boundary),
                     area_ha = coalesce(CAST(:area AS double precision), area_ha),
                     version = version + CASE WHEN CAST(:shape AS bytea) IS NULL THEN 0 ELSE 1 END
                 WHERE id = :id AND version = :version"""
        values = {
            "id": field_id,
            "version": version,
            "name": name,
            "shape": shapely.to_wkb(boundary) if boundary is not None else None,
            "area": area_ha,
        }
        return self._db.execute(text(sql), values).rowcount == 1

    def remove(self, field_id: UUID) -> None:
        self._db.execute(text("DELETE FROM fields WHERE id = :id"), {"id": field_id})

    def start_season(
        self, field_id: UUID, crop_id: UUID, earliest: date | None, latest: date | None
    ) -> None:
        end = "UPDATE crop_seasons SET ended_at = now() WHERE field_id = :f AND ended_at IS NULL"
        self._db.execute(text(end), {"f": field_id})
        sql = """INSERT INTO crop_seasons
                     (field_id, crop_id, sowing_earliest, sowing_latest, sowing_source)
                 VALUES (:f, :c, :e, :l, :s)"""
        source = SowingSource.FARMER if earliest else SowingSource.UNKNOWN
        self._db.execute(
            text(sql),
            {"f": field_id, "c": crop_id, "e": earliest, "l": latest, "s": source.value},
        )

    def set_sowing(
        self, field_id: UUID, earliest: date, latest: date, source: SowingSource
    ) -> None:
        """An estimate never replaces a date the farmer gave."""
        sql = """UPDATE crop_seasons
                 SET sowing_earliest = :e, sowing_latest = :l, sowing_source = :s
                 WHERE field_id = :f AND ended_at IS NULL
                   AND (CAST(:s AS text) = 'farmer' OR sowing_source <> 'farmer')"""
        self._db.execute(text(sql), {"f": field_id, "e": earliest, "l": latest, "s": source.value})

    def share(self, field_id: UUID, org_id: UUID, user_id: UUID, wording: str) -> None:
        add = "INSERT INTO field_shares VALUES (:f, :o) ON CONFLICT DO NOTHING"
        if self._db.execute(text(add), {"f": field_id, "o": org_id}).rowcount == 0:
            return
        sql = "INSERT INTO consents (user_id, field_id, wording) VALUES (:u, :f, :w)"
        self._db.execute(text(sql), {"u": user_id, "f": field_id, "w": wording})

    def stop_sharing(self, field_id: UUID, org_id: UUID, user_id: UUID) -> None:
        sql = "DELETE FROM field_shares WHERE field_id = :f AND org_id = :o"
        self._db.execute(text(sql), {"f": field_id, "o": org_id})
        end = """UPDATE consents SET ended_at = now()
                 WHERE user_id = :u AND field_id = :f AND ended_at IS NULL"""
        self._db.execute(text(end), {"u": user_id, "f": field_id})

    def add_irrigation(
        self, field_id: UUID, day: date, amount_mm: float | None, method: str | None
    ) -> IrrigationRecord:
        sql = """INSERT INTO irrigations (field_id, day, amount_mm, method)
                 VALUES (:f, :d, :a, :m) RETURNING id"""
        values = {"f": field_id, "d": day, "a": amount_mm, "m": method}
        new_id = self._db.execute(text(sql), values).scalar_one()
        return IrrigationRecord(new_id, day, amount_mm, method)

    def irrigations(self, field_id: UUID, since: date | None = None) -> Sequence[IrrigationRecord]:
        sql = """SELECT id, day, amount_mm, method FROM irrigations
                 WHERE field_id = :f AND day >= coalesce(CAST(:since AS date), '-infinity')
                 ORDER BY day DESC, created_at DESC LIMIT 400"""
        rows = self._db.execute(text(sql), {"f": field_id, "since": since})
        return [IrrigationRecord(r.id, r.day, r.amount_mm, r.method) for r in rows]

    def soil(self, field_id: UUID) -> Sequence[SoilLayer]:
        sql = """SELECT top_cm, bottom_cm, field_capacity, wilting_point, source
                 FROM field_soils WHERE field_id = :f ORDER BY top_cm"""
        return [SoilLayer(*r) for r in self._db.execute(text(sql), {"f": field_id})]

    def active_ids(self) -> Sequence[UUID]:
        sql = """SELECT f.id FROM fields f JOIN users u ON u.id = f.owner_id
                 WHERE u.disabled_at IS NULL ORDER BY f.id"""
        return list(self._db.execute(text(sql)).scalars())

    def with_crop(self, crop_id: UUID) -> Sequence[UUID]:
        sql = "SELECT field_id FROM crop_seasons WHERE crop_id = :c AND ended_at IS NULL"
        return list(self._db.execute(text(sql), {"c": crop_id}).scalars())
