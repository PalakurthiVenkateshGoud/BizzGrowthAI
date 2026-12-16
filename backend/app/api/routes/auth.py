import hashlib
import hmac
import logging
import secrets
import time
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import and_, func, or_, update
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
REGISTRATION_PROOF_LIFETIME_SECONDS = 5 * 60
REGISTRATION_COOKIE_NAME = "bizzgrowth_registration"


class RegisterRequest(BaseModel):
    # Older clients may still send credentials here; ignore them rather than
    # persisting or echoing values supplied before email ownership is proven.
    model_config = ConfigDict(extra="ignore")

    email: EmailStr


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str


class RegistrationEmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr


class VerifyRegistrationRequest(RegistrationEmailRequest):
    otp: str = Field(pattern=r"^\d{6}$")


class CompleteRegistrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=160)
    password: str

    @field_validator("display_name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Full name is required.")
        return cleaned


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


def _registration_cookie_path() -> str:
    api_prefix = getattr(settings, "api_prefix", "/api")
    return f"{api_prefix.rstrip('/')}/auth/register"


def _set_registration_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        REGISTRATION_COOKIE_NAME,
        token,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="none",
        path=_registration_cookie_path(),
        max_age=REGISTRATION_PROOF_LIFETIME_SECONDS,
    )
    response.headers["Cache-Control"] = "no-store"


def _clear_registration_cookie(response: Response) -> None:
    response.delete_cookie(
        REGISTRATION_COOKIE_NAME,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="none",
        path=_registration_cookie_path(),
    )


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
    if db.query(User).filter(func.lower(User.email) == email).first() is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    previous_pending = db.query(PendingRegistration).filter(
        PendingRegistration.email == email
    ).with_for_update().first()
    if previous_pending is not None:
        pending_expiry = (
            previous_pending.verification_expires_at
            if previous_pending.verified_at is not None
            else previous_pending.expires_at
        )
        if pending_expiry is not None and pending_expiry > datetime.utcnow():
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
    cleanup_now = datetime.utcnow()
    db.query(PendingRegistration).filter(or_(
        and_(
            PendingRegistration.verified_at.is_(None),
            PendingRegistration.expires_at <= cleanup_now,
        ),
        and_(
            PendingRegistration.verified_at.is_not(None),
            PendingRegistration.verification_expires_at <= cleanup_now,
        ),
    )).delete(synchronize_session=False)
    try:
        otp = _new_otp()
        pending = PendingRegistration(
            email=email,
            # Existing columns remain for compatibility; credentials are populated
            # only after the email address has been verified.
            display_name="",
            password_hash="",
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
    if pending.verified_at is not None:
        if (
            pending.verification_expires_at is None
            or pending.verification_expires_at > now
        ):
            raise HTTPException(
                status_code=409,
                detail="Email already verified. Complete registration in the verifying browser.",
            )
        db.delete(pending)
        db.commit()
        raise HTTPException(
            status_code=410,
            detail="Registration verification expired. Start registration again.",
        )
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


@router.post("/auth/register/verify")
def verify_registration(
    payload: VerifyRegistrationRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    email = normalize_email(str(payload.email))
    pending = db.query(PendingRegistration).filter(PendingRegistration.email == email).with_for_update().first()
    if pending is None:
        raise HTTPException(status_code=404, detail="No pending registration was found. Start again.")
    now = datetime.utcnow()
    if pending.verified_at is not None:
        raise HTTPException(
            status_code=409,
            detail="Email already verified. Complete registration in the verifying browser.",
        )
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
    proof_token = secrets.token_urlsafe(32)
    proof_hash = hashlib.sha256(proof_token.encode("utf-8")).hexdigest()
    proof_expires_at = now + timedelta(seconds=REGISTRATION_PROOF_LIFETIME_SECONDS)
    # Consume the OTP and create its proof in one conditional write. The row
    # lock serializes this on databases that support it; the predicates also
    # make concurrent verification single-winner on SQLite and other engines.
    consumed = db.execute(
        update(PendingRegistration)
        .where(
            PendingRegistration.id == pending.id,
            PendingRegistration.otp_hash == pending.otp_hash,
            PendingRegistration.verified_at.is_(None),
            PendingRegistration.expires_at > now,
            PendingRegistration.failed_attempts < MAX_OTP_ATTEMPTS,
        )
        .values(
            otp_hash="",
            verified_at=now,
            verification_token_hash=proof_hash,
            verification_expires_at=proof_expires_at,
            # Discard credentials held by rows created by the legacy flow.
            display_name="",
            password_hash="",
        )
        .execution_options(synchronize_session=False)
    )
    if consumed.rowcount != 1:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Email verification was already completed. Continue in the verifying browser.",
        )
    db.commit()
    _set_registration_cookie(response, proof_token)
    return {"message": "Email verified. Complete registration."}


@router.post("/auth/register/complete", response_model=AuthResponse)
def complete_registration(
    payload: CompleteRegistrationRequest,
    response: Response,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthResponse:
    if len(payload.password) < 8:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters.")
    if len(payload.password) > 128:
        raise HTTPException(status_code=422, detail="Password must be no more than 128 characters.")
    proof_token = request.cookies.get(REGISTRATION_COOKIE_NAME)
    if not proof_token:
        raise HTTPException(status_code=401, detail="Verify your email before completing registration.")
    proof_hash = hashlib.sha256(proof_token.encode("utf-8")).hexdigest()
    pending = db.query(PendingRegistration).filter(
        PendingRegistration.verification_token_hash == proof_hash,
    ).with_for_update().first()
    now = datetime.utcnow()
    if (
        pending is None
        or pending.verified_at is None
        or pending.verification_expires_at is None
        or pending.verification_expires_at <= now
    ):
        _clear_registration_cookie(response)
        raise HTTPException(status_code=410, detail="Email verification expired. Start registration again.")
    email = pending.email
    if db.query(User).filter(func.lower(User.email) == email).first() is not None:
        db.delete(pending)
        db.commit()
        _clear_registration_cookie(response)
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    try:
        password_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    user = User(
        email=email,
        display_name=payload.display_name,
        password_hash=password_hash,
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
        _clear_registration_cookie(response)
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc
    _clear_registration_cookie(response)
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
