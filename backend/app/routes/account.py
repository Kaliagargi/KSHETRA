from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import Contact, SessionToken, User, now
from ..providers import gemini
from ..security import (bearer, check_password, client_ip, current_user, digest, fail, limit, need, normalise_code,
                        random_code, start_session)
from ..vocab import DISTRICTS

router = APIRouter()


class Language(BaseModel):
    language: Literal["gu", "hi", "en"] = "gu"


class Recover(BaseModel):
    code: str = Field(max_length=40)


class Login(BaseModel):
    login: str = Field(max_length=64)
    password: str = Field(max_length=200)


class Phone(BaseModel):
    phone: str = Field(pattern=r"^\+?[0-9]{10,14}$")


def me(user: User) -> dict:
    return {"role": user.role, "code": user.code, "language": user.language, "speciality": user.speciality,
            "is_practice": user.is_practice}


@router.get("/config")
def config():
    """What the phone needs before anyone signs in."""
    return {"consent_version": settings.consent_version, "districts": {k: list(v) for k, v in DISTRICTS.items()},
            "gemini": gemini.ready(), "weather": settings.weather_enabled, "satellite": settings.satellite_enabled}


@router.post("/growers", status_code=201)
def new_grower(body: Language, request: Request, db: Session = Depends(get_db)):
    """No name and no phone number. The recovery code opens the same reports on another phone."""
    limit(db, f"new:{client_ip(request)}", 40, 60)
    recovery = random_code(12)
    user = User(role="grower", code="F-" + random_code(7), language=body.language, recovery_hash=digest(recovery))
    db.add(user)
    db.flush()
    token = start_session(db, user)
    db.commit()
    return {"token": token, "recovery_code": "-".join((recovery[:4], recovery[4:8], recovery[8:])), "user": me(user)}


@router.post("/recover")
def recover(body: Recover, request: Request, db: Session = Depends(get_db)):
    limit(db, f"recover:{client_ip(request)}", 10, 15)
    user = db.scalar(select(User).where(User.recovery_hash == digest(normalise_code(body.code)), User.is_active))
    if not user:
        fail(401, "code_not_recognised")
    token = start_session(db, user)
    db.commit()
    return {"token": token, "user": me(user)}


@router.post("/login")
def login(body: Login, request: Request, db: Session = Depends(get_db)):
    limit(db, f"login-ip:{client_ip(request)}", 30, 15)
    limit(db, f"login:{digest(body.login.lower())}", 10, 15)
    user = db.scalar(select(User).where(User.login == body.login.lower(), User.is_active))
    if not check_password(body.password, user.password_hash if user else None) or not user:
        fail(401, "login_not_recognised")
    token = start_session(db, user)
    db.commit()
    return {"token": token, "user": me(user)}


@router.post("/logout", status_code=204)
def logout(request: Request, db: Session = Depends(get_db)):
    db.execute(delete(SessionToken).where(SessionToken.token_hash == digest(bearer(request))))
    db.commit()


@router.get("/me")
def who(user: User = Depends(current_user)):
    return me(user)


@router.put("/me/language")
def set_language(body: Language, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.language = body.language
    db.commit()
    return me(user)


@router.put("/me/phone", status_code=204)
def set_phone(body: Phone, user: User = Depends(need("grower")), db: Session = Depends(get_db)):
    db.merge(Contact(user_id=user.id, phone=body.phone, updated_at=now()))
    db.commit()


@router.delete("/me/phone", status_code=204)
def remove_phone(user: User = Depends(need("grower")), db: Session = Depends(get_db)):
    db.execute(delete(Contact).where(Contact.user_id == user.id))
    db.commit()
