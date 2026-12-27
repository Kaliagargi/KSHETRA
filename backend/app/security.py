import hashlib
import hmac
import secrets
from datetime import timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import Attempt, SessionToken, User, now

ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # no 0/O or 1/I/L, so codes can be read aloud


def fail(status: int, code: str, /, **extra):
    raise HTTPException(status, detail={"code": code, **extra})


def random_code(length: int) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def normalise_code(code: str) -> str:
    return "".join(c for c in code.upper() if c.isalnum())


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return salt.hex() + ":" + hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26).hex()


def check_password(password: str, stored: str | None) -> bool:
    # Hash even when there is no such account, so the answer takes the same time.
    salt, _, want = (stored or "00" * 16 + ":x").partition(":")
    got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=2**26).hex()
    return hmac.compare_digest(got, want)


def limit(db: Session, key: str, most: int, minutes: int):
    """Allow `most` attempts for a key in a time window."""
    since = now() - timedelta(minutes=minutes)
    db.execute(delete(Attempt).where(Attempt.at < now() - timedelta(days=1)))
    used = db.scalar(select(func.count()).select_from(Attempt).where(Attempt.key == key, Attempt.at > since))
    if used >= most:
        db.commit()
        fail(429, "too_many_attempts")
    db.add(Attempt(key=key))
    db.commit()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def start_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    life = timedelta(days=settings.session_days) if user.role == "grower" else timedelta(
        hours=settings.staff_session_hours)
    db.execute(delete(SessionToken).where(SessionToken.expires_at < now()))
    db.add(SessionToken(token_hash=digest(token), user_id=user.id, expires_at=now() + life))
    return token


def bearer(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return token if scheme.lower() == "bearer" else ""


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    row = db.get(SessionToken, digest(bearer(request)))
    user = db.get(User, row.user_id) if row and row.expires_at > now() else None
    if not user or not user.is_active:
        fail(401, "sign_in_needed")
    return user


def need(*roles: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            fail(403, "not_allowed")
        return user
    return check
