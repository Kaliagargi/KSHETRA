from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response

from kshetra.api.schemas import DeleteMe, Me, SettingsIn
from kshetra.api.security import allow, cookie_name, deps, make_csrf, session_id, settings
from kshetra.domain.errors import NotFound
from kshetra.domain.types import Role, User
from kshetra.services import accounts

router = APIRouter(prefix="/me", tags=["me"])
ANYONE = allow(Role.FARMER, Role.CENTRE, Role.ADMIN)


def _me(request: Request, user: User) -> Me:
    secret = settings(request).csrf_secret.get_secret_value()
    return Me(
        username=user.username,
        display_name=user.display_name,
        role=user.role.value,
        language="hi" if user.language == "hi" else "en",
        confirm_estimates=user.confirm_estimates,
        csrf_token=make_csrf(secret, session_id(request)),
    )


@router.get("")
def get_me(request: Request, user: User = ANYONE) -> Me:
    return _me(request, user)


@router.patch("/settings")
def change_settings(request: Request, body: SettingsIn, user: User = ANYONE) -> Me:
    changed = accounts.update_settings(deps(request), user, body.language, body.confirm_estimates)
    return _me(request, changed)


@router.get("/export")
def export(request: Request, response: Response, user: User = ANYONE) -> dict[str, Any]:
    response.headers["Content-Disposition"] = 'attachment; filename="kshetra-my-data.json"'
    return accounts.export_user_data(deps(request), user)


@router.delete("", status_code=204)
def delete_me(request: Request, response: Response, body: DeleteMe, user: User = ANYONE) -> None:
    """The username must be typed again, because this cannot be undone."""
    if body.username != user.username:
        raise NotFound
    accounts.delete_user(deps(request), user)
    secure = not settings(request).is_local
    response.delete_cookie(cookie_name(settings(request)), path="/", secure=secure, httponly=True)
