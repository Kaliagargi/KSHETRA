"""Login and logout. The website only follows these addresses; it never sees a password."""

from __future__ import annotations

import html
from typing import Annotated, Any
from urllib.parse import parse_qsl, urlencode

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from kshetra.api.schemas import LogoutOut
from kshetra.api.security import allow, cookie_name, deps, session_id, settings
from kshetra.domain.errors import NotFound, NotLoggedIn
from kshetra.domain.types import Role, User
from kshetra.services import accounts

router = APIRouter(prefix="/auth", tags=["auth"])
STATE_COOKIE = "kshetra-login"
ANYONE = allow(Role.FARMER, Role.CENTRE, Role.ADMIN)


def _cookie(request: Request) -> dict[str, Any]:
    secure = not settings(request).is_local
    return {"httponly": True, "secure": secure, "samesite": "lax", "path": "/"}


@router.get("/login", status_code=303)
def login(request: Request, next: str = "/fields") -> RedirectResponse:
    start = accounts.start_login(deps(request), next)
    answer = RedirectResponse(start.url, status_code=303)
    answer.set_cookie(STATE_COOKIE, start.state, max_age=600, **_cookie(request))
    return answer


@router.get("/callback", status_code=303)
def callback(
    request: Request, state: str = "", code: str = "", error: str = ""
) -> RedirectResponse:
    base = settings(request).app_base_url
    try:
        if error or not state or not code:
            raise NotLoggedIn
        cookie = request.cookies.get(STATE_COOKIE)
        new_id, path = accounts.finish_login(deps(request), state, cookie, code)
    except NotLoggedIn:
        answer = RedirectResponse(f"{base}/login?failed=1", status_code=303)
    else:
        answer = RedirectResponse(base + path, status_code=303)
        options = _cookie(request)
        answer.set_cookie(cookie_name(settings(request)), new_id, max_age=30 * 24 * 3600, **options)
    answer.delete_cookie(STATE_COOKIE, **_cookie(request))
    return answer


@router.post("/logout")
def logout(request: Request, response: Response, user: User = ANYONE) -> LogoutOut:
    url = accounts.end_session(deps(request), user, session_id(request))
    response.delete_cookie(cookie_name(settings(request)), **_cookie(request))
    response.headers["Clear-Site-Data"] = '"cache", "storage"'
    return LogoutOut(url=url)


# The two routes below exist only on a developer's machine. ----------------------------------
local_router = APIRouter(prefix="/auth/local", include_in_schema=False)
FORM = """<!doctype html><meta name=viewport content="width=device-width">
<title>Local login</title>
<style>body{{font:16px system-ui;max-width:20rem;margin:4rem auto;padding:0 1rem}}
label,input,button{{display:block;width:100%;box-sizing:border-box;margin:.4rem 0;font:inherit}}
input,button{{padding:.6rem}}</style>
<h1>Local login</h1><p>{message}</p>
<form method=post><input type=hidden name=state value="{state}">
<label>Username<input name=username autocomplete=username required></label>
<label>Password<input name=password type=password required></label>
<button>Log in</button></form>"""
PAGE_POLICY = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"}


@local_router.get("")
def local_form(state: str) -> HTMLResponse:
    page = FORM.format(state=html.escape(state), message="For development only.")
    return HTMLResponse(page, headers=PAGE_POLICY)


async def _form(request: Request) -> dict[str, str]:
    return dict(parse_qsl((await request.body()).decode()))


@local_router.post("")
def local_check(request: Request, form: Annotated[dict[str, str], Depends(_form)]) -> Response:
    from kshetra.adapters.local.login import LocalLogin

    provider, state = deps(request).login, form.get("state", "")
    if not isinstance(provider, LocalLogin):
        raise NotFound
    code = provider.check_password(form.get("username", ""), form.get("password", ""))
    if code is None:
        page = FORM.format(state=html.escape(state), message="Wrong username or password.")
        return HTMLResponse(page, status_code=401, headers=PAGE_POLICY)
    query = urlencode({"state": state, "code": code})
    base = settings(request).app_base_url
    return RedirectResponse(f"{base}/api/v1/auth/callback?{query}", status_code=303)
