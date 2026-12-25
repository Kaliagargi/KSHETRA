"""Crops, their names, and values that need a source and an approval."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from kshetra.domain.types import Crop, CropMatch, CropValue, SourcePage, SowingPeriod

ALIKE = 0.35  # how alike two names must be before asking "did you mean"

CROPS = """
SELECT c.id, c.name,
       max(v.version) FILTER (WHERE v.approved_at IS NOT NULL) AS approved,
       max(v.version) AS latest
FROM crops c LEFT JOIN crop_values v ON v.crop_id = c.id
{where} GROUP BY c.id ORDER BY c.name LIMIT 300"""
PERIOD = """
SELECT crop_id, state, first_month, first_day, last_month, last_day, source_url,
       approved_at IS NOT NULL AS approved
FROM crop_periods WHERE crop_id = :c"""


def _period(row: Any) -> SowingPeriod:
    return SowingPeriod(
        crop_id=row.crop_id,
        state=row.state,
        first=(row.first_month, row.first_day),
        last=(row.last_month, row.last_day),
        source_url=row.source_url,
        approved=row.approved,
    )


class SqlCrops:
    def __init__(self, connection: Connection) -> None:
        self._db = connection

    def match(self, name: str) -> CropMatch:
        exact = """SELECT c.id, c.name FROM crop_names n JOIN crops c ON c.id = n.crop_id
                   WHERE n.name = :n"""
        if row := self._db.execute(text(exact), {"n": name}).one_or_none():
            return CropMatch(sure=row.id, name=row.name)
        near = """SELECT c.id, c.name, max(similarity(n.name, :n)) AS alike
                  FROM crop_names n JOIN crops c ON c.id = n.crop_id
                  WHERE similarity(n.name, :n) >= :alike
                  GROUP BY c.id ORDER BY alike DESC, c.name LIMIT 3"""
        rows = self._db.execute(text(near), {"n": name, "alike": ALIKE})
        return CropMatch(did_you_mean=tuple((r.id, r.name) for r in rows))

    def add(self, name: str) -> UUID:
        """The crop with this name, made now if it is new."""
        self._db.execute(
            text("INSERT INTO crops (name) VALUES (:n) ON CONFLICT DO NOTHING"), {"n": name}
        )
        crop_id: UUID = self._db.execute(
            text("SELECT id FROM crops WHERE name = :n"), {"n": name}
        ).scalar_one()
        link = "INSERT INTO crop_names (name, crop_id) VALUES (:n, :c) ON CONFLICT DO NOTHING"
        self._db.execute(text(link), {"n": name, "c": crop_id})
        return crop_id

    def get(self, crop_id: UUID) -> Crop | None:
        """With the newest values, approved or not."""
        sql = CROPS.format(where="WHERE c.id = :c")
        row = self._db.execute(text(sql), {"c": crop_id}).one_or_none()
        if row is None:
            return None
        values = """SELECT key, number, source_url FROM crop_values
                    WHERE crop_id = :c AND version = :v ORDER BY key"""
        found = self._db.execute(text(values), {"c": crop_id, "v": row.latest})
        return Crop(row.id, row.name, row.approved, row.latest, tuple(CropValue(*v) for v in found))

    def list_all(self) -> list[Crop]:
        rows = self._db.execute(text(CROPS.format(where="")))
        return [Crop(r.id, r.name, r.approved, r.latest) for r in rows]

    def approved_values(self, crop_id: UUID) -> dict[str, float] | None:
        sql = """SELECT key, number FROM crop_values WHERE crop_id = :c AND version = (
                     SELECT max(version) FROM crop_values
                     WHERE crop_id = :c AND approved_at IS NOT NULL)"""
        found = {r.key: r.number for r in self._db.execute(text(sql), {"c": crop_id})}
        return found or None

    def propose(self, crop_id: UUID, values: Sequence[CropValue], user_id: UUID) -> int:
        """Saves a new version. Older versions stay as they were."""
        lock = "SELECT pg_advisory_xact_lock(hashtextextended(CAST(:c AS text), 0))"
        self._db.execute(text(lock), {"c": str(crop_id)})
        newest = "SELECT coalesce(max(version), 0) + 1 FROM crop_values WHERE crop_id = :c"
        version = int(self._db.execute(text(newest), {"c": crop_id}).scalar_one())
        sql = """INSERT INTO crop_values
                     (crop_id, version, key, number, source_url, proposed_by)
                 VALUES (:c, :v, :k, :n, :s, :u)"""
        rows = [
            {"c": crop_id, "v": version, "k": x.key, "n": x.number, "s": x.source_url, "u": user_id}
            for x in values
        ]
        self._db.execute(text(sql), rows)
        return version

    def approve(self, crop_id: UUID, version: int, user_id: UUID) -> bool:
        sql = """UPDATE crop_values SET approved_by = :u, approved_at = now()
                 WHERE crop_id = :c AND version = :v AND approved_at IS NULL"""
        values = {"u": user_id, "c": crop_id, "v": version}
        return self._db.execute(text(sql), values).rowcount > 0

    def save_sources(self, crop_id: UUID, pages: Sequence[SourcePage]) -> None:
        sql = """INSERT INTO crop_sources (crop_id, url, title, text)
                 VALUES (:c, :url, :title, :text)
                 ON CONFLICT (crop_id, url) DO UPDATE
                 SET title = excluded.title, text = excluded.text, searched_at = now()"""
        rows = [{"c": crop_id, "url": p.url, "title": p.title, "text": p.text} for p in pages]
        if rows:
            self._db.execute(text(sql), rows)

    def sources(self, crop_id: UUID) -> list[SourcePage]:
        sql = """SELECT title, url, text, searched_at FROM crop_sources
                 WHERE crop_id = :c ORDER BY title LIMIT 50"""
        return [SourcePage(*r) for r in self._db.execute(text(sql), {"c": crop_id})]

    def period(self, crop_id: UUID, state: str) -> SowingPeriod | None:
        sql = f"{PERIOD} AND state = :s AND approved_at IS NOT NULL"
        row = self._db.execute(text(sql), {"c": crop_id, "s": state}).one_or_none()
        return _period(row) if row else None

    def periods(self, crop_id: UUID) -> list[SowingPeriod]:
        rows = self._db.execute(text(f"{PERIOD} ORDER BY state"), {"c": crop_id})
        return [_period(r) for r in rows]

    def propose_period(self, period: SowingPeriod, user_id: UUID) -> None:
        """A changed period loses its approval until an admin looks at it again."""
        sql = """INSERT INTO crop_periods (crop_id, state, first_month, first_day, last_month,
                     last_day, source_url, proposed_by)
                 VALUES (:c, :s, :fm, :fd, :lm, :ld, :url, :u)
                 ON CONFLICT (crop_id, state) DO UPDATE SET
                     first_month = excluded.first_month, first_day = excluded.first_day,
                     last_month = excluded.last_month, last_day = excluded.last_day,
                     source_url = excluded.source_url, proposed_by = excluded.proposed_by,
                     approved_by = NULL, approved_at = NULL"""
        values = {
            "c": period.crop_id,
            "s": period.state,
            "fm": period.first[0],
            "fd": period.first[1],
            "lm": period.last[0],
            "ld": period.last[1],
            "url": period.source_url,
            "u": user_id,
        }
        self._db.execute(text(sql), values)

    def approve_period(self, crop_id: UUID, state: str, user_id: UUID) -> bool:
        sql = """UPDATE crop_periods SET approved_by = :u, approved_at = now()
                 WHERE crop_id = :c AND state = :s"""
        values = {"u": user_id, "c": crop_id, "s": state}
        return self._db.execute(text(sql), values).rowcount == 1
