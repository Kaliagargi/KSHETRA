from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request

from kshetra.api.schemas import JobOut, PasswordOut, SourceStatus, SystemOut, UserIn, UserOut
from kshetra.api.security import allow, deps
from kshetra.domain.types import Role, User
from kshetra.services import accounts, predictions

router = APIRouter(prefix="/admin", tags=["admin"])
ADMIN = allow(Role.ADMIN)


@router.get("/users")
def list_users(request: Request, user: User = ADMIN) -> list[UserOut]:
    return [UserOut.of(u) for u in accounts.list_users(deps(request), user)]


@router.post("/users", status_code=201)
def create_user(request: Request, body: UserIn, user: User = ADMIN) -> PasswordOut:
    new, password = accounts.create_user(
        deps(request),
        user,
        body.username,
        body.display_name,
        Role(body.role),
        body.language,
        body.phone,
    )
    return PasswordOut(username=new.username, first_password=password)


@router.post("/users/{user_id}/disable", status_code=204)
def disable_user(request: Request, user_id: UUID, user: User = ADMIN) -> None:
    accounts.disable_user(deps(request), user, user_id)


@router.post("/users/{user_id}/reset")
def reset_password(request: Request, user_id: UUID, user: User = ADMIN) -> PasswordOut:
    return PasswordOut(first_password=accounts.reset_password(deps(request), user, user_id))


@router.get("/system")
def system(request: Request, user: User = ADMIN) -> SystemOut:
    jobs, sources = predictions.recent_jobs(deps(request), user)
    return SystemOut(
        jobs=[JobOut.of(j) for j in jobs],
        sources=[SourceStatus.model_validate(s) for s in sources],
    )
