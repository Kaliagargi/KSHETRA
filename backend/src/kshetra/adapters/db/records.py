"""Audit lines, daily limits, repeated requests and the state of outside services."""

from __future__ import annotations

import json
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from kshetra.domain.types import Entry


class SqlRecords:
    def __init__(self, connection: Connection) -> None:
        self._db = connection

    def audit(self, user_id: UUID | None, entry: Entry, request_id: str | None) -> None:
        sql = """INSERT INTO audit_log (user_id, action, object_id, detail, request_id)
                 VALUES (:u, :a, :o, CAST(:d AS jsonb), :r)"""
        values = {
            "u": user_id,
            "a": entry.action,
            "o": entry.object_id,
            "d": json.dumps(entry.detail, default=str),
            "r": request_id,
        }
        self._db.execute(text(sql), values)

    def use_quota(self, user_id: UUID, name: str, day: date, limit: int) -> bool:
        """Counts one use. False when the day's limit is already reached."""
        sql = """INSERT INTO usage_counts AS c VALUES (:u, :n, :d, 1)
                 ON CONFLICT (user_id, name, day) DO UPDATE SET count = c.count + 1
                 WHERE c.count < :limit RETURNING count"""
        values = {"u": user_id, "n": name, "d": day, "limit": limit}
        return self._db.execute(text(sql), values).scalar() is not None

    def claim_key(self, user_id: UUID, key: str, input_hash: str) -> tuple[bool, str, Any]:
        """(is new, hash of the first input, saved answer). A second caller waits here."""
        old = """DELETE FROM idempotency_keys
                 WHERE user_id = :u AND key = :k AND created_at < now() - interval '24 hours'"""
        values = {"u": user_id, "k": key, "h": input_hash}
        self._db.execute(text(old), values)
        add = """INSERT INTO idempotency_keys (user_id, key, input_hash) VALUES (:u, :k, :h)
                 ON CONFLICT DO NOTHING"""
        if self._db.execute(text(add), values).rowcount == 1:
            return True, input_hash, None
        find = "SELECT input_hash, answer FROM idempotency_keys WHERE user_id = :u AND key = :k"
        row = self._db.execute(text(find), values).one()
        return False, row.input_hash, row.answer

    def answer_key(self, user_id: UUID, key: str, answer: Any) -> None:
        sql = """UPDATE idempotency_keys SET answer = CAST(:a AS jsonb)
                 WHERE user_id = :u AND key = :k"""
        self._db.execute(text(sql), {"u": user_id, "k": key, "a": json.dumps(answer)})

    def source_paused(self, name: str) -> bool:
        sql = "SELECT paused_until > now() FROM source_status WHERE name = :n"
        return bool(self._db.execute(text(sql), {"n": name}).scalar())

    def source_failed(self, name: str, limit: int, pause_s: int) -> None:
        """Counts a failure; after `limit` in a row the source rests for `pause_s`."""
        sql = """INSERT INTO source_status AS s (name, failures) VALUES (:n, 1)
                 ON CONFLICT (name) DO UPDATE SET
                     failures = CASE WHEN s.failures + 1 >= :limit THEN 0 ELSE s.failures + 1 END,
                     paused_until = CASE WHEN s.failures + 1 >= :limit
                         THEN now() + make_interval(secs => :pause) ELSE s.paused_until END"""
        self._db.execute(text(sql), {"n": name, "limit": limit, "pause": pause_s})

    def source_worked(self, name: str) -> None:
        sql = """INSERT INTO source_status (name, last_success_at) VALUES (:n, now())
                 ON CONFLICT (name) DO UPDATE
                 SET failures = 0, paused_until = NULL, last_success_at = now()"""
        self._db.execute(text(sql), {"n": name})

    def sources(self) -> list[dict[str, Any]]:
        sql = "SELECT name, failures, paused_until, last_success_at FROM source_status ORDER BY 1"
        return [dict(r._mapping) for r in self._db.execute(text(sql))]

    def clean_up(self) -> None:
        for sql in (
            "DELETE FROM sessions WHERE last_used_at < now() - interval '12 hours'"
            " OR created_at < now() - interval '30 days'",
            "DELETE FROM login_states WHERE created_at < now() - interval '1 hour'",
            "DELETE FROM idempotency_keys WHERE created_at < now() - interval '24 hours'",
            "DELETE FROM usage_counts WHERE day < current_date - 30",
            "DELETE FROM weather_days WHERE day < current_date - 400",
            "DELETE FROM weather_recent WHERE fetched_at < now() - interval '7 days'",
        ):
            self._db.execute(text(sql))
