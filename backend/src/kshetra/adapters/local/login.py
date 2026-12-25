"""A small login service in one file, so the app runs without AWS."""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from pathlib import Path
from urllib.parse import urlencode

from kshetra.domain.errors import NameTaken, NotLoggedIn
from kshetra.domain.types import LoginResult, LoginState

CODE_LIFE_S = 60


def _scrypt(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


class LocalLogin:
    def __init__(self, folder: Path, base_url: str) -> None:
        self._file = folder / "logins.json"
        self._base_url = base_url
        self._codes: dict[str, tuple[str, float]] = {}

    def _read(self) -> dict[str, dict[str, str]]:
        if not self._file.exists():
            return {}
        users: dict[str, dict[str, str]] = json.loads(self._file.read_text())
        return users

    def _write(self, users: dict[str, dict[str, str]]) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._file.write_text(json.dumps(users, indent=1))
        self._file.chmod(0o600)

    def login_url(self, state: str, nonce: str, challenge: str) -> str:
        return f"{self._base_url}/api/v1/auth/local?{urlencode({'state': state})}"

    def check_password(self, username: str, password: str) -> str | None:
        """A code that works once, or None."""
        user = self._read().get(username, {"salt": "00", "hash": ""})
        same = secrets.compare_digest(_scrypt(password, bytes.fromhex(user["salt"])), user["hash"])
        if not same or user.get("disabled"):
            return None
        code = secrets.token_urlsafe(24)
        self._codes[code] = (username, time.monotonic() + CODE_LIFE_S)
        return code

    def exchange(self, code: str, state: LoginState) -> LoginResult:
        username, expires = self._codes.pop(code, ("", 0.0))
        if time.monotonic() > expires:
            raise NotLoggedIn
        return LoginResult(f"local:{username}", username)

    def logout_url(self) -> str:
        return self._base_url

    def create(self, username: str, password: str) -> str:
        users = self._read()
        if username in users:
            raise NameTaken
        self._set(users, username, password)
        return f"local:{username}"

    def _set(self, users: dict[str, dict[str, str]], username: str, password: str) -> None:
        salt = secrets.token_bytes(16)
        users[username] = {"salt": salt.hex(), "hash": _scrypt(password, salt)}
        self._write(users)

    def reset(self, login_id: str, password: str) -> None:
        self._set(self._read(), login_id.removeprefix("local:"), password)

    def disable(self, login_id: str) -> None:
        users = self._read()
        users[login_id.removeprefix("local:")]["disabled"] = "yes"
        self._write(users)

    def delete(self, login_id: str) -> None:
        users = self._read()
        users.pop(login_id.removeprefix("local:"), None)
        self._write(users)
