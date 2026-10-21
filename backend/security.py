import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, Header, HTTPException, Request, Response
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.models import User, UserSession

hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return hasher.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        return hasher.verify(stored_hash, password)
    except VerifyMismatchError:
        return False


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user: User, response: Response, db: Session) -> str:
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    db.add(UserSession(
        token_hash=token_digest(token), user_id=user.id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.session_days),
        csrf_token=csrf,
    ))
    db.commit()
    response.set_cookie("pitch_session", token, httponly=True, secure=settings.cookie_secure,
                        samesite="lax", max_age=settings.session_days * 86400, path="/")
    response.set_cookie("pitch_csrf", csrf, httponly=False, secure=settings.cookie_secure,
                        samesite="lax", max_age=settings.session_days * 86400, path="/")
    return csrf


def current_session(request: Request, db: Session = Depends(get_db)) -> tuple[User, UserSession]:
    token = request.cookies.get("pitch_session")
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")
    session = db.query(UserSession).filter_by(token_hash=token_digest(token)).first()
    expires_at = session.expires_at.replace(tzinfo=timezone.utc) if session and session.expires_at.tzinfo is None else session.expires_at if session else None
    if not session or expires_at <= datetime.now(timezone.utc):
        if session:
            db.delete(session)
            db.commit()
        raise HTTPException(status_code=401, detail="Session expired")
    user = db.get(User, session.user_id)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user, session


def current_user(session_pair: tuple[User, UserSession] = Depends(current_session)) -> User:
    return session_pair[0]


def require_csrf(
    request: Request,
    session_pair: tuple[User, UserSession] = Depends(current_session),
    csrf_header: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> User:
    user, session = session_pair
    csrf_cookie = request.cookies.get("pitch_csrf")
    if not csrf_header or not csrf_cookie or csrf_header != session.csrf_token or csrf_cookie != session.csrf_token:
        raise HTTPException(status_code=403, detail="Invalid CSRF token")
    return user