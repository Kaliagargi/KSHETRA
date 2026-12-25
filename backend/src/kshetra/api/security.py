"""Who is asking, what they may open, and protection against forged requests."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, Request

from kshetra.config import Settings
from kshetra.domain.errors import CsrfFailed, NotFound, NotLoggedIn
from kshetra.domain.types import Role, User
from kshetra.ports import Deps
from kshetra.services.accounts import load_session

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
ORIGIN_HEADER = "x-origin-secret"
CSRF_HEADER = "x-csrf-token"


def deps(request: Request) -> Deps:
    found: Deps = request.app.state.deps
    return found


def settings(request: Request) -> Settings:
    found: Settings = request.app.state.settings
    return found


def cookie_name(s: Settings) -> str:
    """The __Host- prefix makes browsers refuse the cookie from any other address."""
    return "kshetra" if s.is_local else "__Host-kshetra"


def make_csrf(secret: str, session_id: str) -> str:
    return hmac.new(secret.encode(), session_id.encode(), hashlib.sha256).hexdigest()


def check_csrf(secret: str, session_id: str, token: str | None) -> None:
    if token is None or not hmac.compare_digest(
        make_csrf(secret, session_id).encode(), token.encode()
    ):
        raise CsrfFailed


def session_id(request: Request) -> str:
    value = request.cookies.get(cookie_name(settings(request)))
    if not value:
        raise NotLoggedIn
    return value


def current_user(request: Request) -> User:
    """The logged-in user. Every change must also carry the page's own token."""
    value = session_id(request)
    user = load_session(deps(request), value)
    if request.method not in SAFE_METHODS:
        secret = settings(request).csrf_secret.get_secret_value()
        check_csrf(secret, value, request.headers.get(CSRF_HEADER))
    return user


def allow(*roles: Role) -> Any:
    """For a route: `user: User = allow(Role.ADMIN)`. A test checks that every route has one."""

    def check(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role not in roles:
            raise NotFound
        return user

    check.allowed_roles = frozenset(roles)  # type: ignore[attr-defined]
    return Depends(check)


def check_origin(s: Settings) -> Callable[[Request], bool]:
    """Online, only CloudFront knows the secret, so nobody can go around it.

    During a change of the secret, the old one is accepted as well.
    """
    secrets = [x.get_secret_value().encode() for x in (s.origin_secret, s.old_origin_secret) if x]

    def ok(request: Request) -> bool:
        if s.is_local or request.url.path == "/health":
            return True
        given = request.headers.get(ORIGIN_HEADER, "").encode()
        return any([hmac.compare_digest(given, x) for x in secrets])

    return ok


SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
}
