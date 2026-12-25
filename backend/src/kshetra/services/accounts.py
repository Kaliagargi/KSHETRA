"""Login, sessions and user accounts."""

from __future__ import annotations

import base64
import hashlib
import logging
import re
import secrets
from typing import Any
from uuid import UUID, uuid4

from kshetra.domain.errors import LastAdmin, NotFound, NotLoggedIn
from kshetra.domain.types import LoginStart, LoginState, Role, User
from kshetra.ports import Deps
from kshetra.services.common import record, require

log = logging.getLogger(__name__)
SAFE_PATH = re.compile(r"/(?![/\\])[\w\-./?=&]*")


def _hash(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def start_login(deps: Deps, return_path: str) -> LoginStart:
    """The login page's address. The state goes into a short cookie as well."""
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    path = return_path if SAFE_PATH.fullmatch(return_path) else "/fields"
    with deps.db.begin() as work:
        work.sessions.save_state(_hash(state), LoginState(nonce, verifier, path))
    challenge = base64.urlsafe_b64encode(_hash(verifier)).rstrip(b"=").decode()
    return LoginStart(deps.login.login_url(state, nonce, challenge), state)


def finish_login(deps: Deps, state: str, cookie_state: str | None, code: str) -> tuple[str, str]:
    """(new session ID, where to go). The session ID is returned once and stored as a hash."""
    if cookie_state is None or not secrets.compare_digest(state.encode(), cookie_state.encode()):
        raise NotLoggedIn
    with deps.db.begin() as work:
        saved = work.sessions.take_state(_hash(state))
    if saved is None:
        raise NotLoggedIn
    who = deps.login.exchange(code, saved)
    session_id = secrets.token_urlsafe(32)
    with deps.db.begin() as work:
        user = work.users.by_login(who.login_id)
        if user is None or user.disabled:
            raise NotLoggedIn
        work.sessions.add(_hash(session_id), user.id)
        record(work, user, "login")
    return session_id, saved.return_path


def load_session(deps: Deps, session_id: str | None) -> User:
    if not session_id:
        raise NotLoggedIn
    with deps.db.begin() as work:
        user_id = work.sessions.use(_hash(session_id))
        user = work.users.get(user_id) if user_id else None
    if user is None or user.disabled:
        raise NotLoggedIn
    return user


def end_session(deps: Deps, user: User, session_id: str) -> str:
    """Ends the session and gives the address that also logs out of the login service."""
    with deps.db.begin() as work:
        work.sessions.end(_hash(session_id))
        record(work, user, "logout")
    return deps.login.logout_url()


def update_settings(
    deps: Deps, user: User, language: str | None, confirm_estimates: bool | None
) -> User:
    with deps.db.begin(user) as work:
        work.users.set_settings(
            user.id,
            language if language is not None else user.language,
            confirm_estimates if confirm_estimates is not None else user.confirm_estimates,
        )
        changed = work.users.get(user.id)
    if changed is None:
        raise NotLoggedIn
    return changed


def new_password() -> str:
    """A first password that is easy to read out and meets the login service's rules."""
    letters = "abcdefghjkmnpqrstuvwxyz"
    words = ["".join(secrets.choice(letters) for _ in range(4)) for _ in range(3)]
    return f"{words[0].capitalize()}-{words[1]}-{words[2]}-{secrets.randbelow(900) + 100}"


def add_user(
    deps: Deps,
    by: User | None,
    username: str,
    display_name: str,
    role: Role,
    language: str,
    phone: str | None,
) -> tuple[User, str]:
    """The new user and a first password, shown once. `by` is empty only for the first admin."""
    user = User(uuid4(), username, display_name, role, language, confirm_estimates=True)
    password = new_password()
    login_id = deps.login.create(username, password)
    try:
        encrypted = deps.cipher.encrypt(user.id, phone) if phone else None
        with deps.db.begin(by) as work:
            work.users.add(login_id, user, encrypted)
            if role is Role.CENTRE:
                work.users.join_centre(user.id)
            record(work, by, "user.create", user.id, role=role.value)
    except Exception:
        deps.login.delete(login_id)  # no login may exist without an account
        raise
    return user, password


def create_user(
    deps: Deps,
    admin: User,
    username: str,
    display_name: str,
    role: Role,
    language: str,
    phone: str | None,
) -> tuple[User, str]:
    require(admin, "user.manage")
    return add_user(deps, admin, username, display_name, role, language, phone)


def list_users(deps: Deps, admin: User) -> list[User]:
    require(admin, "user.manage")
    with deps.db.begin(admin) as work:
        return work.users.list_all()


def disable_user(deps: Deps, admin: User, user_id: UUID) -> None:
    """Takes effect at once: all sessions end in the same transaction."""
    require(admin, "user.manage")
    with deps.db.begin(admin) as work:
        user = work.users.get(user_id)
        if user is None:
            raise NotFound
        if user.role is Role.ADMIN and work.users.count_admins() <= 1:
            raise LastAdmin
        login_id = work.users.login_id(user_id)
        work.users.disable(user_id)
        work.sessions.end_all(user_id)
        record(work, admin, "user.disable", user_id)
    if login_id:
        deps.login.disable(login_id)


def reset_password(deps: Deps, admin: User, user_id: UUID) -> str:
    require(admin, "user.manage")
    with deps.db.begin(admin) as work:
        login_id = work.users.login_id(user_id)
        if login_id is None:
            raise NotFound
        work.sessions.end_all(user_id)
        record(work, admin, "user.reset", user_id)
    password = new_password()
    deps.login.reset(login_id, password)
    return password


def export_user_data(deps: Deps, user: User) -> dict[str, Any]:
    """Everything stored about the user, in a form a person can read."""
    with deps.db.begin(user) as work:
        phone = work.users.phone(user.id)
        fields = []
        for summary in work.fields.list_all(user.id, 1000, 0):
            field = work.fields.get(summary.id)
            if field is None:
                continue
            latest = work.results.latest(field.id)
            season = field.season
            fields.append(
                {
                    "name": field.name,
                    "state": field.state,
                    "area_ha": field.area_ha,
                    "boundary": field.boundary.__geo_interface__,
                    "shared_with_centre": field.shared,
                    "crop": season.crop_name if season else None,
                    "sowing_earliest": season.sowing_earliest if season else None,
                    "sowing_latest": season.sowing_latest if season else None,
                    "sowing_source": season.sowing_source.value if season else None,
                    "irrigations": [
                        {"day": i.day, "amount_mm": i.amount_mm, "method": i.method}
                        for i in work.fields.irrigations(field.id)
                    ],
                    "latest_label": latest.advice.label.value if latest else None,
                }
            )
        record(work, user, "user.export")
    return {
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role.value,
        "language": user.language,
        "confirm_estimates": user.confirm_estimates,
        "phone": deps.cipher.decrypt(user.id, phone) if phone else None,
        "fields": fields,
    }


def delete_user(deps: Deps, user: User) -> None:
    """Removes the person, their fields and results. Backups expire after 7 days."""
    with deps.db.begin(user) as work:
        if user.role is Role.ADMIN and work.users.count_admins() <= 1:
            raise LastAdmin
        login_id = work.users.login_id(user.id)
        field_ids = [f.id for f in work.fields.list_all(user.id, 1000, 0)]
        record(work, user, "user.delete", user.id)
        work.users.remove(user.id)
    for field_id in field_ids:
        deps.files.delete(f"fields/{field_id}/")
    if login_id:
        deps.login.delete(login_id)
