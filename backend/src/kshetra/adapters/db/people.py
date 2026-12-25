"""Users, organisations and login sessions."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from kshetra.domain.errors import NameTaken
from kshetra.domain.types import LoginState, Role, User

COLUMNS = "id, username, display_name, role, language, confirm_estimates, disabled_at"
IDLE = "interval '12 hours'"
LONGEST = "interval '30 days'"
STATE_LIFE = "interval '10 minutes'"


def _user(row: Any) -> User:
    return User(
        id=row.id,
        username=row.username,
        display_name=row.display_name,
        role=Role(row.role),
        language=row.language,
        confirm_estimates=row.confirm_estimates,
        disabled=row.disabled_at is not None,
    )


class SqlUsers:
    def __init__(self, connection: Connection, centre_name: str) -> None:
        self._db = connection
        self._centre_name = centre_name

    def by_login(self, login_id: str) -> User | None:
        sql = f"SELECT {COLUMNS} FROM users WHERE login_id = :id"
        row = self._db.execute(text(sql), {"id": login_id}).one_or_none()
        return _user(row) if row else None

    def get(self, user_id: UUID) -> User | None:
        sql = f"SELECT {COLUMNS} FROM users WHERE id = :id"
        row = self._db.execute(text(sql), {"id": user_id}).one_or_none()
        return _user(row) if row else None

    def list_all(self) -> list[User]:
        rows = self._db.execute(text(f"SELECT {COLUMNS} FROM users ORDER BY username LIMIT 200"))
        return [_user(r) for r in rows]

    def add(self, login_id: str, user: User, phone: bytes | None) -> None:
        sql = """INSERT INTO users (id, login_id, username, display_name, role, language,
                     phone_encrypted)
                 VALUES (:id, :login, :username, :display, :role, :language, :phone)"""
        try:
            self._db.execute(
                text(sql),
                {
                    "id": user.id,
                    "login": login_id,
                    "username": user.username,
                    "display": user.display_name,
                    "role": user.role.value,
                    "language": user.language,
                    "phone": phone,
                },
            )
        except IntegrityError as error:
            raise NameTaken from error

    def login_id(self, user_id: UUID) -> str | None:
        sql = "SELECT login_id FROM users WHERE id = :id"
        return self._db.execute(text(sql), {"id": user_id}).scalar()

    def phone(self, user_id: UUID) -> bytes | None:
        sql = "SELECT phone_encrypted FROM users WHERE id = :id"
        value = self._db.execute(text(sql), {"id": user_id}).scalar()
        return bytes(value) if value is not None else None

    def set_settings(self, user_id: UUID, language: str, confirm_estimates: bool) -> None:
        sql = "UPDATE users SET language = :l, confirm_estimates = :c WHERE id = :id"
        self._db.execute(text(sql), {"id": user_id, "l": language, "c": confirm_estimates})

    def disable(self, user_id: UUID) -> None:
        sql = "UPDATE users SET disabled_at = coalesce(disabled_at, now()) WHERE id = :id"
        self._db.execute(text(sql), {"id": user_id})

    def count_admins(self) -> int:
        """Locks the admin rows, so two admins cannot be disabled at the same moment."""
        sql = "SELECT id FROM users WHERE role = 'admin' AND disabled_at IS NULL FOR UPDATE"
        return len(self._db.execute(text(sql)).all())

    def remove(self, user_id: UUID) -> None:
        self._db.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})

    def centre_id(self) -> UUID:
        """The pilot has one centre. It is made the first time it is needed."""
        add = "INSERT INTO organisations (name) VALUES (:n) ON CONFLICT DO NOTHING"
        self._db.execute(text(add), {"n": self._centre_name})
        find = "SELECT id FROM organisations WHERE name = :n"
        found: UUID = self._db.execute(text(find), {"n": self._centre_name}).scalar_one()
        return found

    def join_centre(self, user_id: UUID) -> None:
        sql = "INSERT INTO memberships VALUES (:u, :o) ON CONFLICT DO NOTHING"
        self._db.execute(text(sql), {"u": user_id, "o": self.centre_id()})


class SqlSessions:
    def __init__(self, connection: Connection) -> None:
        self._db = connection

    def add(self, id_hash: bytes, user_id: UUID) -> None:
        sql = "INSERT INTO sessions (id_hash, user_id) VALUES (:h, :u)"
        self._db.execute(text(sql), {"h": id_hash, "u": user_id})

    def use(self, id_hash: bytes) -> UUID | None:
        """The session's user while it is valid. The last use is written at most hourly."""
        sql = f"""SELECT user_id, last_used_at < now() - interval '1 hour' AS old FROM sessions
                  WHERE id_hash = :h AND last_used_at > now() - {IDLE}
                    AND created_at > now() - {LONGEST}"""
        row = self._db.execute(text(sql), {"h": id_hash}).one_or_none()
        if row is None:
            return None
        if row.old:
            update = "UPDATE sessions SET last_used_at = now() WHERE id_hash = :h"
            self._db.execute(text(update), {"h": id_hash})
        user_id: UUID = row.user_id
        return user_id

    def end(self, id_hash: bytes) -> None:
        self._db.execute(text("DELETE FROM sessions WHERE id_hash = :h"), {"h": id_hash})

    def end_all(self, user_id: UUID) -> None:
        self._db.execute(text("DELETE FROM sessions WHERE user_id = :u"), {"u": user_id})

    def save_state(self, state_hash: bytes, state: LoginState) -> None:
        sql = """INSERT INTO login_states (state_hash, nonce, verifier, return_path)
                 VALUES (:h, :n, :v, :p)"""
        self._db.execute(
            text(sql),
            {"h": state_hash, "n": state.nonce, "v": state.verifier, "p": state.return_path},
        )

    def take_state(self, state_hash: bytes) -> LoginState | None:
        """Works once: the row is deleted as it is read."""
        sql = f"""DELETE FROM login_states WHERE state_hash = :h
                  RETURNING nonce, verifier, return_path,
                      created_at > now() - {STATE_LIFE} AS fresh"""
        row = self._db.execute(text(sql), {"h": state_hash}).one_or_none()
        return LoginState(row.nonce, row.verifier, row.return_path) if row and row.fresh else None
