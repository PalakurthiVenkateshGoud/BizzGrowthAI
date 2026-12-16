import logging
import time

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.database.connection import get_db
from app.models import User
from app.database.seed import seed_demo_dataset
from app.services.auth import (
    SESSION_LIFETIME_HOURS,
    create_session,
    get_current_user,
    hash_password,
    normalize_email,
    revoke_session,
    verify_password,
)

router = APIRouter()
_login_attempts: dict[str, list[float]] = {}
logger = logging.getLogger(__name__)


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    display_name: str = Field(min_length=1, max_length=160)
    password: str


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str


class AuthUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    display_name: str
    is_active: bool


class AuthResponse(BaseModel):
    user: AuthUserResponse


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        "bizzgrowth_session",
        token,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="none",
        path="/",
        max_age=SESSION_LIFETIME_HOURS * 60 * 60,
    )
    response.headers["Cache-Control"] = "no-store"


def _check_login_rate_limit(email: str) -> None:
    now = time.monotonic()
    attempts = [timestamp for timestamp in _login_attempts.get(email, []) if now - timestamp < 300]
    if len(attempts) >= 5:
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again later.")
    attempts.append(now)
    _login_attempts[email] = attempts


def _seed_registered_user_demo_data(user_id: int, bind: Engine) -> None:
    db = sessionmaker(bind=bind, autoflush=False, autocommit=False)()
    try:
        seed_demo_dataset(db, user_id)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not seed demo data for newly registered user %s.", user_id)
    finally:
        db.close()


@router.post("/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    response: Response,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> AuthResponse:
    email = normalize_email(str(payload.email))
    display_name = payload.display_name.strip()
    if not display_name:
        raise HTTPException(status_code=422, detail="Full name is required.")
    if len(payload.password) < 8:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters.")
    if len(payload.password) > 128:
        raise HTTPException(status_code=422, detail="Password must be no more than 128 characters.")
    if db.query(User).filter(User.email == email).first() is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    try:
        password_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    user = User(
        email=email,
        display_name=display_name,
        password_hash=password_hash,
        is_active=True,
    )
    try:
        db.add(user)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists.",
        ) from exc
    db.refresh(user)
    token = create_session(db, user)
    _set_session_cookie(response, token)
    auth_response = AuthResponse(user=AuthUserResponse.model_validate(user))
    background_tasks.add_task(_seed_registered_user_demo_data, user.id, db.get_bind())
    return auth_response


@router.post("/auth/login", response_model=AuthResponse)
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)) -> AuthResponse:
    if not payload.password or len(payload.password) > 128:
        raise HTTPException(status_code=422, detail="Enter a valid password.")
    email = normalize_email(str(payload.email))
    _check_login_rate_limit(email)
    user = db.query(User).filter(User.email == email).first()
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = create_session(db, user)
    _set_session_cookie(response, token)
    return AuthResponse(user=AuthUserResponse.model_validate(user))


@router.get("/auth/me", response_model=AuthUserResponse)
def me(
    response: Response,
    user: User = Depends(get_current_user),
) -> AuthUserResponse:
    response.headers["Cache-Control"] = "no-store"
    return AuthUserResponse.model_validate(user)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    request: Request,
    db: Session = Depends(get_db),
) -> None:
    token = request.cookies.get("bizzgrowth_session")
    if token:
        revoke_session(db, token)
    response.delete_cookie(
        "bizzgrowth_session",
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="none",
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
