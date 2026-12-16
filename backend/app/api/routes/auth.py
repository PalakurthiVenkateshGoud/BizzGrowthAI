import hashlib
import hmac
import logging
import secrets
import time
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.connection import SessionLocal, get_db
from app.database.seed import seed_demo_dataset
from app.models import PendingRegistration, User
from app.services.email_delivery import EmailDeliveryError, send_registration_otp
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
logger = logging.getLogger(__name__)
_login_attempts: dict[str, list[float]] = {}
OTP_LIFETIME_MINUTES = 5
OTP_RESEND_COOLDOWN_SECONDS = 60
MAX_OTP_ATTEMPTS = 5
MAX_OTP_RESENDS = 5


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    display_name: str = Field(min_length=1, max_length=160)
    password: str


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str


class RegistrationEmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr


class VerifyRegistrationRequest(RegistrationEmailRequest):
    otp: str = Field(pattern=r"^\d{6}$")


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


def _otp_hash(email: str, otp: str) -> str:
    secret = getattr(settings, "otp_hash_secret", "")
    if not secret:
        raise EmailDeliveryError("Email verification is not configured.")
    return hmac.new(secret.encode("utf-8"), f"{email}:{otp}".encode("utf-8"), hashlib.sha256).hexdigest()


def _new_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _seed_registered_user_demo_data(user_id: int, bind=None) -> None:
    db = SessionLocal(bind=bind) if bind is not None else SessionLocal()
    try:
        seed_demo_dataset(db, user_id)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not seed demo data for newly registered user %s.", user_id)
    finally:
        db.close()


@router.post("/auth/register", status_code=status.HTTP_202_ACCEPTED)
def register(
    payload: RegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, int | str]:
    email = normalize_email(str(payload.email))
    display_name = payload.display_name.strip()
    if not display_name:
        raise HTTPException(status_code=422, detail="Full name is required.")
    if len(payload.password) < 8:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters.")
    if len(payload.password) > 128:
        raise HTTPException(status_code=422, detail="Password must be no more than 128 characters.")
    if db.query(User).filter(func.lower(User.email) == email).first() is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    previous_pending = db.query(PendingRegistration).filter(
        PendingRegistration.email == email
    ).with_for_update().first()
    if previous_pending is not None:
        if previous_pending.expires_at > datetime.utcnow():
            remaining = max(
                0,
                OTP_RESEND_COOLDOWN_SECONDS
                - int((datetime.utcnow() - previous_pending.last_sent_at).total_seconds()),
            )
            response.headers["Cache-Control"] = "no-store"
            return {
                "message": "A verification is already pending for this email.",
                "resend_after_seconds": remaining,
            }
        db.delete(previous_pending)
        db.flush()
    db.query(PendingRegistration).filter(
        PendingRegistration.expires_at <= datetime.utcnow()
    ).delete(synchronize_session=False)
    try:
        password_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        otp = _new_otp()
        pending = PendingRegistration(
            email=email,
            display_name=display_name,
            password_hash=password_hash,
            otp_hash=_otp_hash(email, otp),
            expires_at=datetime.utcnow() + timedelta(minutes=OTP_LIFETIME_MINUTES),
            failed_attempts=0,
            resend_count=0,
            last_sent_at=datetime.utcnow(),
        )
    except EmailDeliveryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        db.add(pending)
        db.commit()
        db.refresh(pending)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A verification is already pending for this email. Request a new code.",
        ) from exc
    try:
        send_registration_otp(email, otp)
    except EmailDeliveryError as exc:
        db.delete(pending)
        db.commit()
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    response.headers["Cache-Control"] = "no-store"
    return {"message": "Verification code sent.", "resend_after_seconds": OTP_RESEND_COOLDOWN_SECONDS}


@router.post("/auth/register/resend")
def resend_registration_otp(
    payload: RegistrationEmailRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, int | str]:
    email = normalize_email(str(payload.email))
    pending = db.query(PendingRegistration).filter(PendingRegistration.email == email).with_for_update().first()
    if pending is None:
        raise HTTPException(status_code=404, detail="No pending registration was found. Start again.")
    now = datetime.utcnow()
    if pending.expires_at <= now:
        db.delete(pending)
        db.commit()
        raise HTTPException(status_code=410, detail="The verification expired. Start registration again.")
    wait_seconds = OTP_RESEND_COOLDOWN_SECONDS - int((now - pending.last_sent_at).total_seconds())
    if wait_seconds > 0:
        raise HTTPException(status_code=429, detail=f"Please wait {wait_seconds} seconds before requesting another code.")
    if pending.resend_count >= MAX_OTP_RESENDS:
        db.delete(pending)
        db.commit()
        raise HTTPException(status_code=429, detail="Resend limit reached. Start registration again.")
    otp = _new_otp()
    try:
        pending.otp_hash = _otp_hash(email, otp)
    except EmailDeliveryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    pending.expires_at = now + timedelta(minutes=OTP_LIFETIME_MINUTES)
    pending.last_sent_at = now
    pending.resend_count += 1
    db.commit()
    try:
        send_registration_otp(email, otp)
    except EmailDeliveryError as exc:
        db.delete(pending)
        db.commit()
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    response.headers["Cache-Control"] = "no-store"
    return {"message": "A new verification code was sent.", "resend_after_seconds": OTP_RESEND_COOLDOWN_SECONDS}


@router.post("/auth/register/verify", response_model=AuthResponse)
def verify_registration(
    payload: VerifyRegistrationRequest,
    response: Response,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> AuthResponse:
    email = normalize_email(str(payload.email))
    pending = db.query(PendingRegistration).filter(PendingRegistration.email == email).with_for_update().first()
    if pending is None:
        raise HTTPException(status_code=404, detail="No pending registration was found. Start again.")
    now = datetime.utcnow()
    if pending.expires_at <= now:
        db.delete(pending)
        db.commit()
        raise HTTPException(status_code=410, detail="The verification code expired. Request a new one.")
    if pending.failed_attempts >= MAX_OTP_ATTEMPTS:
        db.delete(pending)
        db.commit()
        raise HTTPException(status_code=429, detail="Verification attempt limit reached. Start registration again.")
    if not hmac.compare_digest(pending.otp_hash, _otp_hash(email, payload.otp)):
        pending.failed_attempts += 1
        exhausted = pending.failed_attempts >= MAX_OTP_ATTEMPTS
        if exhausted:
            db.delete(pending)
        db.commit()
        if exhausted:
            raise HTTPException(status_code=429, detail="Verification attempt limit reached. Start registration again.")
        raise HTTPException(status_code=400, detail="The verification code is incorrect.")

    if db.query(User).filter(func.lower(User.email) == email).first() is not None:
        db.delete(pending)
        db.commit()
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(
        email=pending.email,
        display_name=pending.display_name,
        password_hash=pending.password_hash,
        is_active=True,
    )
    try:
        db.add(user)
        db.flush()
        token = create_session(db, user, commit=False)
        db.delete(pending)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc
    _set_session_cookie(response, token)
    background_tasks.add_task(_seed_registered_user_demo_data, user.id, db.get_bind())
    return AuthResponse(user=AuthUserResponse.model_validate(user))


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
