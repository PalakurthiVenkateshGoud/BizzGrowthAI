from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi import HTTPException, Response
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.routes import auth as auth_routes
from app.core.config import (
    Settings,
    _boolean_setting,
    _configured_cors_origins,
    _parse_cors_origins,
)
from app.database.connection import OWNED_TABLES, Base, get_db, init_db
from app.main import app
from app.models import (
    AuthSession,
    Campaign,
    CampaignImage,
    Conversation,
    Customer,
    FollowUp,
    ImportBatch,
    Lead,
    MLWorkflow,
    Product,
    SocialPost,
    SocialPostImage,
    User,
    PendingRegistration,
)
from app.services.auth import create_session, get_current_user, hash_password
from app.services.email_delivery import EmailDeliveryError, send_registration_otp
from app.database.connection import _migrate_ownership_columns
from app.services.ownership import set_authenticated_user_id

MOCK_OTP_CODES = {}


def register_verified(client, payload):
    raw_client = getattr(client, "raw", client)
    deadline = monotonic() + 15
    while app.state.startup_status == "initializing" and monotonic() < deadline:
        sleep(0.01)
    started = raw_client.post("/api/auth/register", json={"email": payload["email"]})
    if started.status_code != 202:
        return started
    email = str(payload["email"]).strip().lower()
    code = getattr(client, "sent_codes", MOCK_OTP_CODES).get(email)
    verified = raw_client.post("/api/auth/register/verify", json={"email": email, "otp": code})
    if verified.status_code != 200:
        return verified
    return raw_client.post("/api/auth/register/complete", json={
        "display_name": payload["display_name"],
        "password": payload["password"],
    })


@pytest.fixture
def auth_client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'auth.db'}")
    Base.metadata.create_all(engine)

    def override_get_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    sent_codes = MOCK_OTP_CODES
    sent_codes.clear()
    monkeypatch.setattr(
        auth_routes,
        "send_registration_otp",
        lambda email, otp: sent_codes.__setitem__(email, otp),
    )
    monkeypatch.setattr(auth_routes, "seed_demo_dataset", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(auth_routes, "settings", type("AuthTestSettings", (), {
        "session_cookie_secure": False,
        "otp_hash_secret": "auth-test-otp-secret",
        "brevo_api_key": "auth-test-email-key",
    })())
    with TestClient(app) as client:
        deadline = monotonic() + 15
        while app.state.startup_status == "initializing" and monotonic() < deadline:
            sleep(0.01)
        assert app.state.startup_status == "ready"
        class AuthTestClient:
            def __init__(self):
                self.raw = client
                self.sent_codes = sent_codes

            def __getattr__(self, name):
                return getattr(client, name)

            def post(self, url, *args, **kwargs):
                if url != "/api/auth/register":
                    return client.post(url, *args, **kwargs)
                return register_verified(client, kwargs.get("json") or {})

        yield AuthTestClient(), engine
    app.dependency_overrides.pop(get_db, None)


def test_register_login_me_and_logout(auth_client):
    client, engine = auth_client
    registered = client.post("/api/auth/register", json={
        "email": "Owner@Example.com",
        "display_name": "Owner",
        "password": "secure8!",
    })
    assert registered.status_code == 200
    body = registered.json()
    assert body["user"]["email"] == "owner@example.com"
    assert "session_token" not in body

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "owner@example.com"

    logged_out = client.post("/api/auth/logout")
    assert logged_out.status_code == 204

    assert client.get("/api/auth/me").status_code == 401

    login = client.post("/api/auth/login", json={
        "email": "owner@example.com",
        "password": "secure8!",
    })
    assert login.status_code == 200
    assert login.json()["user"]["email"] == "owner@example.com"

    with TestClient(app) as restarted_browser:
        deadline = monotonic() + 15
        while app.state.startup_status == "initializing" and monotonic() < deadline:
            sleep(0.01)
        assert app.state.startup_status == "ready"
        restarted_browser.cookies.update(client.cookies)
        assert restarted_browser.get("/api/auth/me").status_code == 200

    with Session(engine) as db:
        user = db.query(User).one()
        assert user.password_hash.startswith("pbkdf2_sha256$")
        assert db.query(AuthSession).count() >= 2
        session = db.query(AuthSession).order_by(AuthSession.id.desc()).first()
        assert session is not None
        session.expires_at = datetime.utcnow() - timedelta(seconds=1)
        db.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_registration_sends_otp_without_creating_a_user_until_verified(auth_client):
    client, engine = auth_client
    payload = {"email": "Verify.Owner@Example.com"}
    started = client.raw.post("/api/auth/register", json=payload)
    assert started.status_code == 202
    assert "bizzgrowth_session=" not in started.headers.get("set-cookie", "")
    assert "otp" not in started.json()
    code = client.sent_codes["verify.owner@example.com"]
    assert len(code) == 6 and code.isdigit()
    with Session(engine) as db:
        assert db.query(User).count() == 0
        pending = db.query(PendingRegistration).one()
        assert pending.email == "verify.owner@example.com"
        assert pending.otp_hash != code
        assert pending.failed_attempts == 0
        assert pending.resend_count == 0

    verified = client.raw.post("/api/auth/register/verify", json={
        "email": "VERIFY.OWNER@example.com",
        "otp": code,
    })
    assert verified.status_code == 200
    assert "user" not in verified.json()
    assert "HttpOnly" in verified.headers["set-cookie"]
    assert "bizzgrowth_registration=" in verified.headers["set-cookie"]
    with Session(engine) as db:
        pending = db.query(PendingRegistration).one()
        assert pending.display_name == ""
        assert pending.password_hash == ""
    completed = client.raw.post("/api/auth/register/complete", json={
        "display_name": "Verify Owner",
        "password": "secure8!",
    })
    assert completed.status_code == 200
    assert completed.json()["user"]["email"] == "verify.owner@example.com"
    assert "bizzgrowth_session=" in completed.headers["set-cookie"]
    with Session(engine) as db:
        assert db.query(User).count() == 1
        assert db.query(PendingRegistration).count() == 0
        assert db.query(AuthSession).count() == 1


def test_attacker_started_registration_cannot_choose_victims_password(auth_client):
    attacker, engine = auth_client
    email = "victim-owned@example.com"
    attacker_password = "attacker-chosen-password"
    victim_password = "victim-chosen-password"

    started = attacker.raw.post("/api/auth/register", json={
        "email": email,
        "display_name": "Attacker Chosen Name",
        "password": attacker_password,
    })
    assert started.status_code == 202
    assert attacker_password not in started.text
    with Session(engine) as db:
        pending = db.query(PendingRegistration).one()
        assert pending.display_name == ""
        assert pending.password_hash == ""
        assert db.query(User).count() == 0

    with TestClient(app) as victim:
        deadline = monotonic() + 15
        while app.state.startup_status == "initializing" and monotonic() < deadline:
            sleep(0.01)
        code = attacker.sent_codes[email]
        verified = victim.post("/api/auth/register/verify", json={"email": email, "otp": code})
        assert verified.status_code == 200
        assert "bizzgrowth_registration=" in verified.headers["set-cookie"]
        assert victim.post("/api/auth/register/complete", json={
            "display_name": "Victim Owner",
            "password": victim_password,
        }).status_code == 200

    assert attacker.raw.post("/api/auth/register/complete", json={
        "display_name": "Attacker",
        "password": attacker_password,
    }).status_code == 401
    assert attacker.raw.post("/api/auth/login", json={
        "email": email,
        "password": attacker_password,
    }).status_code == 401
    assert attacker.raw.post("/api/auth/login", json={
        "email": email,
        "password": victim_password,
    }).status_code == 200
    with Session(engine) as db:
        user = db.query(User).filter(User.email == email).one()
        assert user.display_name == "Victim Owner"
        assert db.query(User).count() == 1
        assert db.query(AuthSession).count() == 2


def test_registration_completion_proof_is_one_time(auth_client):
    client, engine = auth_client
    email = "single-completion@example.com"
    assert client.raw.post("/api/auth/register", json={"email": email}).status_code == 202
    verified = client.raw.post("/api/auth/register/verify", json={
        "email": email,
        "otp": client.sent_codes[email],
    })
    assert verified.status_code == 200
    payload = {"display_name": "Single Owner", "password": "single-owner-password"}
    assert client.raw.post("/api/auth/register/complete", json=payload).status_code == 200
    assert client.raw.post("/api/auth/register/complete", json=payload).status_code == 401
    with Session(engine) as db:
        assert db.query(User).filter(User.email == email).count() == 1
        assert db.query(AuthSession).count() == 1


def _pending_for_direct_verification(tmp_path, monkeypatch, email):
    engine = create_engine(f"sqlite:///{tmp_path / 'otp-verification.db'}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(auth_routes, "settings", type("AuthTestSettings", (), {
        "session_cookie_secure": False,
        "otp_hash_secret": "auth-test-otp-secret",
        "brevo_api_key": "auth-test-email-key",
        "api_prefix": "/api",
    })())
    otp = "123456"
    with Session(engine) as db:
        db.add(PendingRegistration(
            email=email,
            display_name="",
            password_hash="",
            otp_hash=auth_routes._otp_hash(email, otp),
            expires_at=datetime.utcnow() + timedelta(minutes=5),
            failed_attempts=0,
            resend_count=0,
            last_sent_at=datetime.utcnow(),
        ))
        db.commit()
    return engine, otp


@pytest.mark.parametrize("otp_expired", [False, True])
def test_resend_does_not_invalidate_active_verified_registration_proof(
    tmp_path,
    monkeypatch,
    otp_expired,
):
    email = f"verified-resend-{str(otp_expired).lower()}@example.com"
    engine, _otp = _pending_for_direct_verification(tmp_path, monkeypatch, email)
    now = datetime.utcnow()
    proof_hash = "a" * 64
    with Session(engine) as db:
        pending = db.query(PendingRegistration).filter_by(email=email).one()
        pending.otp_hash = ""
        pending.expires_at = now - timedelta(seconds=1) if otp_expired else now + timedelta(minutes=1)
        pending.verified_at = now - timedelta(minutes=1)
        pending.verification_token_hash = proof_hash
        pending.verification_expires_at = now + timedelta(minutes=2)
        db.commit()

    with Session(engine) as db:
        with pytest.raises(HTTPException) as result:
            auth_routes.resend_registration_otp(
                auth_routes.RegistrationEmailRequest(email=email),
                Response(),
                db,
            )
        assert result.value.status_code == 409

    with Session(engine) as db:
        pending = db.query(PendingRegistration).filter_by(email=email).one()
        assert pending.verified_at is not None
        assert pending.verification_token_hash == proof_hash
        assert pending.verification_expires_at > datetime.utcnow()
        assert pending.otp_hash == ""


def test_resend_still_sends_new_code_for_unverified_registration(tmp_path, monkeypatch):
    email = "unverified-resend@example.com"
    engine, original_otp = _pending_for_direct_verification(tmp_path, monkeypatch, email)
    sent_codes = []
    monkeypatch.setattr(
        auth_routes,
        "send_registration_otp",
        lambda target_email, otp: sent_codes.append((target_email, otp)),
    )
    monkeypatch.setattr(auth_routes, "_new_otp", lambda: "654321")
    with Session(engine) as db:
        pending = db.query(PendingRegistration).filter_by(email=email).one()
        pending.last_sent_at = datetime.utcnow() - timedelta(
            seconds=auth_routes.OTP_RESEND_COOLDOWN_SECONDS + 1
        )
        db.commit()

    response = Response()
    with Session(engine) as db:
        result = auth_routes.resend_registration_otp(
            auth_routes.RegistrationEmailRequest(email=email),
            response,
            db,
        )
    assert result["resend_after_seconds"] == auth_routes.OTP_RESEND_COOLDOWN_SECONDS
    assert response.headers["cache-control"] == "no-store"
    assert len(sent_codes) == 1 and sent_codes[0][0] == email
    resent_otp = sent_codes[0][1]
    assert resent_otp != original_otp
    with Session(engine) as db:
        pending = db.query(PendingRegistration).filter_by(email=email).one()
        assert pending.verified_at is None
        assert pending.otp_hash == auth_routes._otp_hash(email, resent_otp)
        assert pending.resend_count == 1
        assert pending.last_sent_at > datetime.utcnow() - timedelta(seconds=5)
        assert pending.expires_at > datetime.utcnow()


def test_registration_otp_cannot_be_replayed_after_verification(tmp_path, monkeypatch):
    email = "otp-replay@example.com"
    engine, otp = _pending_for_direct_verification(tmp_path, monkeypatch, email)

    with Session(engine) as db:
        first_response = Response()
        first = auth_routes.verify_registration(
            auth_routes.VerifyRegistrationRequest(email=email, otp=otp),
            first_response,
            db,
        )
        assert first["message"] == "Email verified. Complete registration."
        assert auth_routes.REGISTRATION_COOKIE_NAME in first_response.headers["set-cookie"]

    with Session(engine) as db:
        with pytest.raises(HTTPException) as replay:
            auth_routes.verify_registration(
                auth_routes.VerifyRegistrationRequest(email=email, otp=otp),
                Response(),
                db,
            )
        assert replay.value.status_code == 409

    with Session(engine) as db:
        pending = db.query(PendingRegistration).filter_by(email=email).one()
        assert pending.verification_token_hash is not None
        assert pending.otp_hash == ""


def test_concurrent_registration_otp_verification_has_single_winner(tmp_path, monkeypatch):
    email = "otp-concurrent@example.com"
    engine, otp = _pending_for_direct_verification(tmp_path, monkeypatch, email)

    # Force both requests past the OTP lookup/comparison before either may
    # consume the code, reproducing the race even on SQLite (where FOR UPDATE
    # is not implemented).
    both_read_code = Barrier(2)
    original_otp_hash = auth_routes._otp_hash

    def synchronized_otp_hash(normalized_email, supplied_otp):
        result = original_otp_hash(normalized_email, supplied_otp)
        both_read_code.wait(timeout=5)
        return result

    monkeypatch.setattr(auth_routes, "_otp_hash", synchronized_otp_hash)

    def verify_once():
        with Session(engine) as db:
            try:
                auth_routes.verify_registration(
                    auth_routes.VerifyRegistrationRequest(email=email, otp=otp),
                    Response(),
                    db,
                )
                return 200
            except HTTPException as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(lambda _index: verify_once(), range(2)))

    assert statuses.count(200) == 1
    assert sorted(statuses) == [200, 409]
    with Session(engine) as db:
        pending = db.query(PendingRegistration).filter_by(email=email).one()
        assert pending.otp_hash == ""
        assert pending.verified_at is not None
        assert pending.verification_token_hash is not None


def test_existing_account_hash_and_login_session_remain_compatible(auth_client):
    client, engine = auth_client
    password = "legacy-account-password"
    with Session(engine) as db:
        user = User(
            email="legacy-account@example.com",
            display_name="Legacy Account",
            password_hash=hash_password(password),
            is_active=True,
        )
        db.add(user)
        db.flush()
        user_id = user.id
        legacy_token = create_session(db, user)

    client.cookies.set("bizzgrowth_session", legacy_token)
    current_user = client.get("/api/auth/me")
    assert current_user.status_code == 200
    assert current_user.json()["email"] == "legacy-account@example.com"

    client.cookies.delete("bizzgrowth_session")
    login = client.post("/api/auth/login", json={
        "email": "legacy-account@example.com",
        "password": password,
    })
    assert login.status_code == 200
    with Session(engine) as db:
        assert db.query(User).filter(User.email == "legacy-account@example.com").count() == 1
        assert db.query(AuthSession).filter(AuthSession.user_id == user_id).count() == 2


def test_pending_registration_schema_migration_preserves_legacy_row():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[table for table in Base.metadata.sorted_tables if table.name != "pending_registrations"],
    )
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE pending_registrations ("
            "id INTEGER PRIMARY KEY, email VARCHAR(255) NOT NULL UNIQUE, "
            "display_name VARCHAR(160) NOT NULL, password_hash VARCHAR(255) NOT NULL, "
            "otp_hash VARCHAR(64) NOT NULL, expires_at DATETIME NOT NULL, "
            "failed_attempts INTEGER NOT NULL DEFAULT 0, resend_count INTEGER NOT NULL DEFAULT 0, "
            "last_sent_at DATETIME NOT NULL, verified_at TIMESTAMP, created_at DATETIME NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO pending_registrations "
            "(id,email,display_name,password_hash,otp_hash,expires_at,last_sent_at,created_at) "
            "VALUES (1,'legacy-pending@example.com','','','legacy-otp-hash',"
            "'2030-01-01','2029-12-31','2029-12-31')"
        )

    init_db(engine)
    # Re-running after a partially upgraded schema must be safe and preserve
    # the legacy pending registration.
    init_db(engine)
    columns = {
        column["name"]: column
        for column in inspect(engine).get_columns("pending_registrations")
    }
    assert {"verified_at", "verification_token_hash", "verification_expires_at"} <= columns.keys()
    assert all(
        columns[name]["nullable"]
        for name in ("verified_at", "verification_token_hash", "verification_expires_at")
    )
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT email, otp_hash, verification_token_hash "
            "FROM pending_registrations WHERE id=1"
        )).one()
    assert row == ("legacy-pending@example.com", "legacy-otp-hash", None)
    indexes = inspect(engine).get_indexes("pending_registrations")
    assert any(
        index["name"] == "ix_pending_registrations_verification_token_hash"
        and index.get("unique")
        for index in indexes
    )
    insert_sql = text(
        "INSERT INTO pending_registrations "
        "(email,display_name,password_hash,otp_hash,expires_at,last_sent_at,verified_at,"
        "verification_token_hash,verification_expires_at,created_at) "
        "VALUES (:email,'','','x','2030-01-01','2029-12-31',CURRENT_TIMESTAMP,"
        ":token,'2030-01-01','2029-12-31')"
    )
    with engine.begin() as connection:
        connection.execute(insert_sql, {"email": "one@example.com", "token": "a" * 64})
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(insert_sql, {"email": "two@example.com", "token": "a" * 64})


def test_concurrent_startup_serializes_pending_registration_migration(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'concurrent-migration.db'}",
        connect_args={"timeout": 10},
    )
    Base.metadata.create_all(
        engine,
        tables=[table for table in Base.metadata.sorted_tables if table.name != "pending_registrations"],
    )
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE pending_registrations ("
            "id INTEGER PRIMARY KEY, email VARCHAR(255) NOT NULL UNIQUE, "
            "display_name VARCHAR(160) NOT NULL, password_hash VARCHAR(255) NOT NULL, "
            "otp_hash VARCHAR(64) NOT NULL, expires_at DATETIME NOT NULL, "
            "failed_attempts INTEGER NOT NULL DEFAULT 0, resend_count INTEGER NOT NULL DEFAULT 0, "
            "last_sent_at DATETIME NOT NULL, created_at DATETIME NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO pending_registrations "
            "(id,email,display_name,password_hash,otp_hash,expires_at,last_sent_at,created_at) "
            "VALUES (1,'concurrent-legacy@example.com','','','legacy-otp-hash',"
            "'2030-01-01','2029-12-31','2029-12-31')"
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        list(executor.map(lambda _index: init_db(engine), range(2)))

    columns = {column["name"] for column in inspect(engine).get_columns("pending_registrations")}
    assert {"verified_at", "verification_token_hash", "verification_expires_at"} <= columns
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT email, otp_hash, verification_token_hash "
            "FROM pending_registrations WHERE id=1"
        )).one()
    assert row == ("concurrent-legacy@example.com", "legacy-otp-hash", None)
    indexes = inspect(engine).get_indexes("pending_registrations")
    assert any(
        index["name"] == "ix_pending_registrations_verification_token_hash"
        and index.get("unique")
        for index in indexes
    )


def test_otp_rejects_wrong_code_and_expires_pending_registration(auth_client):
    client, engine = auth_client
    payload = {"email": "otp-expiry@example.com"}
    assert client.raw.post("/api/auth/register", json=payload).status_code == 202
    wrong = client.raw.post("/api/auth/register/verify", json={
        "email": payload["email"],
        "otp": "000000" if client.sent_codes[payload["email"]] != "000000" else "000001",
    })
    assert wrong.status_code == 400
    with Session(engine) as db:
        pending = db.query(PendingRegistration).one()
        assert pending.failed_attempts == 1
        pending.expires_at = datetime.utcnow() - timedelta(seconds=1)
        db.commit()
    expired = client.raw.post("/api/auth/register/verify", json={
        "email": payload["email"],
        "otp": client.sent_codes[payload["email"]],
    })
    assert expired.status_code == 410
    with Session(engine) as db:
        assert db.query(PendingRegistration).count() == 0
        assert db.query(User).count() == 0


def test_otp_resend_cooldown_and_resend_success(auth_client):
    client, engine = auth_client
    email = "resend@example.com"
    assert client.raw.post("/api/auth/register", json={"email": email}).status_code == 202
    early = client.raw.post("/api/auth/register/resend", json={"email": email})
    assert early.status_code == 429
    with Session(engine) as db:
        pending = db.query(PendingRegistration).one()
        pending.last_sent_at = datetime.utcnow() - timedelta(seconds=61)
        db.commit()
    resent = client.raw.post("/api/auth/register/resend", json={"email": email})
    assert resent.status_code == 200
    assert client.sent_codes[email] != ""
    with Session(engine) as db:
        assert db.query(PendingRegistration).one().resend_count == 1


def test_otp_resend_limit_removes_pending_registration(auth_client):
    client, engine = auth_client
    email = "resend-limit@example.com"
    assert client.raw.post("/api/auth/register", json={"email": email}).status_code == 202
    with Session(engine) as db:
        pending = db.query(PendingRegistration).one()
        pending.resend_count = auth_routes.MAX_OTP_RESENDS
        pending.last_sent_at = datetime.utcnow() - timedelta(seconds=61)
        db.commit()
    response = client.raw.post("/api/auth/register/resend", json={"email": email})
    assert response.status_code == 429
    with Session(engine) as db:
        assert db.query(PendingRegistration).count() == 0


def test_missing_email_configuration_leaves_no_pending_registration(auth_client, monkeypatch):
    client, engine = auth_client
    import app.services.email_delivery as email_delivery
    monkeypatch.setattr(email_delivery, "settings", type("MissingEmailSettings", (), {
        "brevo_api_key": "",
        "email_from": "",
        "email_from_name": "",
    })())
    monkeypatch.setattr(auth_routes, "send_registration_otp", email_delivery.send_registration_otp)
    response = client.raw.post("/api/auth/register", json={"email": "missing-email-config@example.com"})
    assert response.status_code == 503
    assert response.json()["detail"] == "Email verification is not configured."
    with Session(engine) as db:
        assert db.query(User).count() == 0
        assert db.query(PendingRegistration).count() == 0


def test_otp_attempt_limit_removes_pending_registration(auth_client):
    client, engine = auth_client
    email = "attempt-limit@example.com"
    client.raw.post("/api/auth/register", json={"email": email})
    wrong_code = "000000" if client.sent_codes[email] != "000000" else "000001"
    for attempt in range(5):
        response = client.raw.post("/api/auth/register/verify", json={"email": email, "otp": wrong_code})
        assert response.status_code == (429 if attempt == 4 else 400)
    with Session(engine) as db:
        assert db.query(PendingRegistration).count() == 0
        assert db.query(User).count() == 0


def test_registration_rejects_case_insensitive_duplicate(auth_client):
    client, _engine = auth_client
    payload = {
        "email": "Case.Duplicate@example.com",
        "display_name": "Case Owner",
        "password": "secure8!",
    }
    assert client.post("/api/auth/register", json=payload).status_code == 200
    duplicate = client.raw.post("/api/auth/register", json={"email": "case.duplicate@EXAMPLE.com"})
    assert duplicate.status_code == 409


def test_email_delivery_failure_leaves_no_user_or_pending_registration(auth_client, monkeypatch):
    client, engine = auth_client

    def fail_delivery(_email, _otp):
        raise EmailDeliveryError("Could not send the verification email. Please try again.")

    monkeypatch.setattr(auth_routes, "send_registration_otp", fail_delivery)
    response = client.raw.post("/api/auth/register", json={"email": "delivery-failure@example.com"})
    assert response.status_code == 503
    assert "otp" not in response.text.lower()
    with Session(engine) as db:
        assert db.query(User).count() == 0
        assert db.query(PendingRegistration).count() == 0


def test_brevo_request_is_mockable_and_uses_backend_api_key(monkeypatch):
    calls = []

    class MockResponse:
        def raise_for_status(self):
            return None

    import app.services.email_delivery as email_delivery
    monkeypatch.setattr(email_delivery, "settings", type("EmailSettings", (), {
        "brevo_api_key": "server-only-test-key",
        "email_from": "verified@example.com",
        "email_from_name": "BizzGrowth Test",
    })())
    monkeypatch.setattr(email_delivery.httpx, "post", lambda *args, **kwargs: (calls.append((args, kwargs)) or MockResponse()))

    send_registration_otp("recipient@example.com", "123456")

    assert calls[0][0][0] == email_delivery.BREVO_EMAIL_URL
    assert calls[0][1]["headers"]["api-key"] == "server-only-test-key"
    assert "123456" in calls[0][1]["json"]["textContent"]

def test_login_rejects_invalid_credentials_and_duplicate_registration(auth_client):
    client, _engine = auth_client
    payload = {
        "email": "owner@example.com",
        "display_name": "Owner",
        "password": "long-secure-password",
    }
    assert client.post("/api/auth/register", json=payload).status_code == 200
    assert client.post("/api/auth/register", json=payload).status_code == 409
    invalid = client.post("/api/auth/login", json={
        "email": "owner@example.com",
        "password": "wrong-password",
    })
    assert invalid.status_code == 401


def test_registration_rejects_short_password_without_echoing_it(auth_client):
    client, engine = auth_client
    password = "short7!"
    response = client.post("/api/auth/register", json={
        "email": "short-password@example.com",
        "display_name": "Short Password",
        "password": password,
    })

    assert response.status_code == 422
    assert response.json()["detail"]
    assert password not in response.text
    with Session(engine) as db:
        assert db.query(User).filter(
            User.email == "short-password@example.com",
        ).count() == 0


def test_logout_clears_an_invalid_session_cookie(auth_client):
    client, _engine = auth_client
    client.cookies.set("bizzgrowth_session", "invalid-session-token")

    response = client.post("/api/auth/logout")

    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert client.get("/api/auth/me").status_code == 401


def test_business_routes_reject_missing_and_invalid_sessions(auth_client):
    client, _engine = auth_client
    with_auth_override = app.dependency_overrides.pop(get_current_user, None)
    try:
        protected_routes = (
            "/api/leads",
            "/api/analytics",
            "/api/datasets",
            "/api/campaigns",
            "/api/follow-ups",
            "/api/social-posts",
            "/api/assistant/conversations",
            "/api/ml/workflows",
            "/api/seed/status",
            "/api/follow-ups/groq/status",
            "/api/customers",
            "/api/conversations",
        )
        for route in protected_routes:
            assert client.get(route).status_code == 401, route
            client.cookies.set("bizzgrowth_session", "invalid-session-token")
            assert client.get(route).status_code == 401, route
            client.cookies.delete("bizzgrowth_session")
    finally:
        if with_auth_override is not None:
            app.dependency_overrides[get_current_user] = with_auth_override


def test_seed_status_is_private_and_http_seed_mutation_is_unavailable(auth_client):
    client, engine = auth_client
    assert client.get("/api/seed/status").status_code == 401
    assert client.post("/api/seed").status_code == 404

    registered = client.post("/api/auth/register", json={
        "email": "seed-owner@example.com",
        "display_name": "Seed Owner",
        "password": "seed-owner-secure-password",
    })
    assert registered.status_code == 200
    with Session(engine) as db:
        owner = db.query(User).filter(User.email == "seed-owner@example.com").one()
        other_owner = User(
            email="other-seed-owner@example.com",
            password_hash="",
            display_name="Other Seed Owner",
            is_active=True,
        )
        db.add(other_owner)
        db.flush()
        db.add_all([
            Lead(
                name="Owned demo lead",
                email="owned.demo@example.com",
                source="Website",
                status="new",
                is_demo=True,
                owner_id=owner.id,
            ),
            Lead(
                name="Other user's demo lead",
                email="other.demo@example.com",
                source="Website",
                status="new",
                is_demo=True,
                owner_id=other_owner.id,
            ),
            Lead(
                name="Unassigned demo lead",
                email="unassigned.demo@example.com",
                source="Website",
                status="new",
                is_demo=True,
            ),
        ])
        db.commit()

    status_response = client.get("/api/seed/status")
    assert status_response.status_code == 200
    assert status_response.json()["counts"]["leads"] == 1


def test_provider_generation_endpoints_require_auth_before_provider_calls(
    auth_client,
    monkeypatch,
):
    client, _engine = auth_client
    provider_calls = []

    async def forbidden_provider_call(*_args, **_kwargs):
        provider_calls.append(True)
        raise AssertionError("Provider called without an authenticated request.")

    from app.api.routes import (
        analytics,
        assistant,
        campaigns,
        follow_ups,
        social_posts,
    )

    monkeypatch.setattr(campaigns, "generate_marketing_campaign", forbidden_provider_call)
    monkeypatch.setattr(campaigns, "generate_campaign_image", forbidden_provider_call)
    monkeypatch.setattr(assistant, "generate_marketing_content", forbidden_provider_call)
    monkeypatch.setattr(follow_ups, "generate_follow_up_draft", forbidden_provider_call)
    monkeypatch.setattr(social_posts, "generate_campaign_image", forbidden_provider_call)
    monkeypatch.setattr(analytics, "generate_customer_recommendations", forbidden_provider_call)

    requests = (
        ("/api/campaigns/generate", {
            "campaign_name": "Spring launch",
            "business_or_product": "Fresh produce box",
            "objective": "Awareness",
            "target_audience": "Local families",
            "occasion": "Spring",
            "platform": "Instagram",
        }),
        ("/api/assistant/generate", {
            "prompt": "Write a social caption.",
            "task": "social_caption",
        }),
        ("/api/follow-ups/1/draft", {}),
        ("/api/campaigns/1/images", {}),
        ("/api/social-posts/1/images", {}),
        ("/api/analytics/customers/recommendations", {}),
        ("/api/ml/workflows/leads/train", None),
    )
    for path, payload in requests:
        response = client.post(path, json=payload) if payload is not None else client.post(path)
        assert response.status_code == 401, path
    assert provider_calls == []


def test_business_records_are_isolated_between_authenticated_users(auth_client):
    client, engine = auth_client
    registered = client.post("/api/auth/register", json={
        "email": "owner-a@example.com",
        "display_name": "Owner A",
        "password": "owner-a-secure-password",
    })
    assert registered.status_code == 200
    lead = client.post("/api/leads", json={
        "name": "Private Lead",
        "email": "private.lead@example.com",
        "source": "Website",
        "status": "new",
    })
    assert lead.status_code == 201
    with Session(engine) as db:
        db.add(Lead(
            name="Unassigned Legacy Lead",
            email="unassigned.legacy@example.com",
            source="Website",
            status="new",
        ))
        db.commit()

    with TestClient(app) as owner_b_client:
        owner_b_register = register_verified(owner_b_client, {
            "email": "owner-b@example.com",
            "display_name": "Owner B",
            "password": "owner-b-secure-password",
        })
        assert owner_b_register.status_code == 200
        assert owner_b_client.get("/api/leads").json() == []
        assert owner_b_client.get(f"/api/leads/{lead.json()['id']}").status_code == 404
        assert owner_b_client.patch(
            f"/api/leads/{lead.json()['id']}",
            json={"status": "converted"},
        ).status_code == 404
        assert owner_b_client.delete(
            f"/api/leads/{lead.json()['id']}"
        ).status_code == 404

    assert client.get(f"/api/leads/{lead.json()['id']}").status_code == 200
    assert [item["id"] for item in client.get("/api/leads").json()] == [
        lead.json()["id"]
    ]
    with Session(engine) as db:
        record = db.get(Lead, lead.json()["id"])
        owner = db.query(User).filter(User.email == "owner-a@example.com").one()
        assert record is not None
        assert record.owner_id == owner.id
        legacy = db.query(Lead).filter(
            Lead.email == "unassigned.legacy@example.com"
        ).one()
        assert legacy.owner_id is None


def test_lead_scoring_models_are_isolated_between_users(auth_client):
    client, engine = auth_client
    owner_a_response = client.post("/api/auth/register", json={
        "email": "model-owner-a@example.com",
        "display_name": "Model Owner A",
        "password": "model-owner-a-secure-password",
    })
    assert owner_a_response.status_code == 200
    with Session(engine) as db:
        owner = db.query(User).filter(User.email == "model-owner-a@example.com").one()
        db.add_all([
            Lead(
                name=f"Owner A training lead {index}",
                email=f"owner-a-training-{index}@example.com",
                source="Website" if index % 2 == 0 else "Referral",
                status="converted" if index < 4 else "lost",
                engagement_score=80 if index < 4 else 20,
                owner_id=owner.id,
            )
            for index in range(8)
        ])
        db.commit()

    trained = client.post("/api/leads/model/train")
    assert trained.status_code == 200
    assert trained.json()["model_ready"] is True

    with TestClient(app) as owner_b_client:
        owner_b_response = register_verified(owner_b_client, {
            "email": "model-owner-b@example.com",
            "display_name": "Model Owner B",
            "password": "model-owner-b-secure-password",
        })
        assert owner_b_response.status_code == 200
        assert owner_b_client.get("/api/leads/model/status").json()["model_ready"] is False
        assert owner_b_client.post("/api/leads/score").status_code == 409


def test_cross_user_crud_isolation_for_business_resource_families(auth_client):
    client, _engine = auth_client
    owner_a_response = client.post("/api/auth/register", json={
        "email": "resources-a@example.com",
        "display_name": "Owner A",
        "password": "resources-a-secure-password",
    })
    assert owner_a_response.status_code == 200

    resources = (
        ("/customers", "POST", {
            "name": "Private Customer", "email": "private-customer@example.com",
            "segment": "New", "lifetime_value": 0, "sentiment": "Neutral",
        }, "PATCH", {"segment": "VIP"}),
        ("/products", "POST", {
            "name": "Private Product", "category": "Software",
            "description": "Owned product record", "price": 25,
            "in_stock": True,
        }, "PATCH", {"price": 30}),
        ("/campaigns", "POST", {
            "name": "Private Campaign", "objective": "Awareness",
            "platform": "Email", "status": "draft", "budget": 0,
        }, "PATCH", {"status": "active"}),
        ("/follow-ups", "POST", {
            "due_at": "2030-01-15T10:30:00", "status": "pending",
            "channel": "email", "message": "Private follow-up",
        }, "PATCH", {"message": "Updated"}),
        ("/social-posts", "POST", {
            "platform": "Instagram", "caption": "Private post", "status": "draft",
        }, "PUT", {"caption": "Updated private post"}),
        ("/conversations", "POST", {
            "title": "Private conversation", "role": "user", "content": "Private",
        }, "PATCH", {"content": "Updated"}),
        ("/settings", "POST", {
            "key": "private-owner-setting", "value": "owner-a",
        }, "PATCH", {"value": "changed"}),
    )
    created_records = []
    for path, create_method, payload, update_method, update_payload in resources:
        created = client.request(
            create_method,
            f"/api{path}",
            json=payload,
        )
        assert created.status_code == 201, (path, created.text)
        created_records.append((path, created.json()["id"], update_method, update_payload))

    campaign_id = next(
        record_id for path, record_id, _method, _payload in created_records
        if path == "/campaigns"
    )
    post_id = next(
        record_id for path, record_id, _method, _payload in created_records
        if path == "/social-posts"
    )

    with TestClient(app) as owner_b_client:
        owner_b_response = register_verified(owner_b_client, {
            "email": "resources-b@example.com",
            "display_name": "Owner B",
            "password": "resources-b-secure-password",
        })
        assert owner_b_response.status_code == 200
        for path, record_id, update_method, update_payload in created_records:
            assert owner_b_client.get(f"/api{path}").json() == []
            assert owner_b_client.get(f"/api{path}/{record_id}").status_code == 404
            assert owner_b_client.request(
                update_method,
                f"/api{path}/{record_id}",
                json=update_payload,
            ).status_code == 404
            assert owner_b_client.delete(f"/api{path}/{record_id}").status_code == 404

        assert owner_b_client.get(
            f"/api/campaigns/{campaign_id}/images"
        ).status_code == 404
        assert owner_b_client.get(
            f"/api/social-posts/{post_id}/images"
        ).status_code == 404


def test_campaign_and_social_images_are_private_for_preview_and_mutation(
    auth_client,
    monkeypatch,
):
    client, engine = auth_client
    owner_a_response = client.post("/api/auth/register", json={
        "email": "image-owner-a@example.com",
        "display_name": "Image Owner A",
        "password": "image-owner-a-secure-password",
    })
    assert owner_a_response.status_code == 200
    with Session(engine) as db:
        owner = db.query(User).filter(User.email == "image-owner-a@example.com").one()
        campaign = Campaign(
            name="Private image campaign",
            objective="Awareness",
            platform="Instagram",
            status="draft",
            budget=0,
            owner_id=owner.id,
        )
        post = SocialPost(
            platform="Instagram",
            caption="Private image post",
            status="draft",
            owner_id=owner.id,
        )
        db.add_all([campaign, post])
        db.flush()
        campaign_image = CampaignImage(
            campaign_id=campaign.id,
            storage_key="private-campaign-image.png",
            mime_type="image/png",
            file_size_bytes=8,
            provider="cloudflare",
            model="test-model",
            owner_id=owner.id,
        )
        social_image = SocialPostImage(
            social_post_id=post.id,
            storage_key="private-social-image.png",
            mime_type="image/png",
            file_size_bytes=8,
            provider="cloudflare",
            model="test-model",
            owner_id=owner.id,
        )
        db.add_all([campaign_image, social_image])
        db.commit()
        campaign_id = campaign.id
        campaign_image_id = campaign_image.id
        post_id = post.id
        social_image_id = social_image.id

    provider_calls = []

    async def forbidden_image_generation(*_args, **_kwargs):
        provider_calls.append(True)
        raise AssertionError("Image provider called for another user's resource.")

    from app.api.routes import campaigns, social_posts
    monkeypatch.setattr(campaigns, "generate_campaign_image", forbidden_image_generation)
    monkeypatch.setattr(campaigns, "generate_marketing_campaign", forbidden_image_generation)
    monkeypatch.setattr(social_posts, "generate_campaign_image", forbidden_image_generation)

    with TestClient(app) as owner_b_client:
        owner_b_response = register_verified(owner_b_client, {
            "email": "image-owner-b@example.com",
            "display_name": "Image Owner B",
            "password": "image-owner-b-secure-password",
        })
        assert owner_b_response.status_code == 200
        campaign_image_root = f"/api/campaigns/{campaign_id}/images"
        social_image_root = f"/api/social-posts/{post_id}/images"
        requests = (
            ("GET", f"{campaign_image_root}/{campaign_image_id}"),
            ("GET", f"{campaign_image_root}/{campaign_image_id}/download"),
            ("POST", f"{campaign_image_root}/{campaign_image_id}/regenerate"),
            ("DELETE", f"{campaign_image_root}/{campaign_image_id}"),
            ("POST", f"/api/campaigns/{campaign_id}/regenerate"),
            ("GET", f"{social_image_root}/{social_image_id}"),
            ("POST", f"{social_image_root}/{social_image_id}/select"),
            ("DELETE", f"{social_image_root}/{social_image_id}"),
            ("POST", campaign_image_root),
            ("POST", social_image_root),
        )
        for method, path in requests:
            response = owner_b_client.request(
                method,
                path,
                json={} if method == "POST" else None,
            )
            assert response.status_code == 404, (method, path, response.text)
    assert provider_calls == []


def test_assistant_thread_history_and_generation_are_owner_scoped(
    auth_client,
    monkeypatch,
):
    client, engine = auth_client
    owner_a_response = client.post("/api/auth/register", json={
        "email": "assistant-owner-a@example.com",
        "display_name": "Assistant Owner A",
        "password": "assistant-owner-a-secure-password",
    })
    assert owner_a_response.status_code == 200
    conversation_id = uuid4()
    with Session(engine) as db:
        owner = db.query(User).filter(User.email == "assistant-owner-a@example.com").one()
        db.add_all([
            Conversation(
                title="Private assistant thread",
                role="user",
                content="Private user prompt",
                thread_id=str(conversation_id),
                owner_id=owner.id,
            ),
            Conversation(
                title="Private assistant thread",
                role="assistant",
                content="Private assistant reply",
                thread_id=str(conversation_id),
                is_ai_generated=True,
                owner_id=owner.id,
            ),
        ])
        db.commit()

    provider_calls = []

    async def forbidden_groq_call(*_args, **_kwargs):
        provider_calls.append(True)
        raise AssertionError("Groq called for another user's assistant thread.")

    from app.api.routes import assistant
    monkeypatch.setattr(assistant, "generate_marketing_content", forbidden_groq_call)

    with TestClient(app) as owner_b_client:
        owner_b_response = register_verified(owner_b_client, {
            "email": "assistant-owner-b@example.com",
            "display_name": "Assistant Owner B",
            "password": "assistant-owner-b-secure-password",
        })
        assert owner_b_response.status_code == 200
        assert owner_b_client.get("/api/assistant/conversations").json()["items"] == []
        assert owner_b_client.get(
            f"/api/assistant/conversations/{conversation_id}"
        ).status_code == 404
        assert owner_b_client.post(
            f"/api/assistant/conversations/{conversation_id}/regenerate"
        ).status_code == 404
        assert owner_b_client.post("/api/assistant/generate", json={
            "conversation_id": str(conversation_id),
            "prompt": "Continue this thread.",
            "task": "social_caption",
        }).status_code == 404
    assert provider_calls == []


def test_analytics_and_recommendation_context_only_use_the_authenticated_owner(
    auth_client,
    monkeypatch,
):
    client, engine = auth_client
    owner_a_response = client.post("/api/auth/register", json={
        "email": "analytics-owner-a@example.com",
        "display_name": "Analytics Owner A",
        "password": "analytics-owner-a-secure-password",
    })
    assert owner_a_response.status_code == 200
    with Session(engine) as db:
        owner_a = db.query(User).filter(User.email == "analytics-owner-a@example.com").one()
        owner_b = User(
            email="analytics-owner-b@example.com",
            password_hash="",
            display_name="Analytics Owner B",
            is_active=True,
        )
        db.add(owner_b)
        db.flush()
        for owner, label in ((owner_a, "Owner A"), (owner_b, "Owner B")):
            db.add_all([
                Lead(
                    name=f"{label} lead",
                    email=f"{label.lower().replace(' ', '-')}@example.com",
                    source="Website",
                    status="new",
                    is_demo=False,
                    owner_id=owner.id,
                ),
                Customer(
                    name=f"{label} customer",
                    email=f"{label.lower().replace(' ', '-')}+customer@example.com",
                    segment=label,
                    lifetime_value=100,
                    sentiment="Neutral",
                    is_demo=False,
                    owner_id=owner.id,
                ),
                Product(
                    name=f"{label} product",
                    category="Software",
                    description="Private catalog item",
                    price=10,
                    in_stock=True,
                    is_demo=False,
                    owner_id=owner.id,
                ),
                Campaign(
                    name=f"{label} campaign",
                    objective="Awareness",
                    platform="Email",
                    status="draft",
                    budget=10,
                    is_demo=False,
                    owner_id=owner.id,
                ),
                FollowUp(
                    due_at=datetime(2030, 1, 1),
                    status="pending",
                    channel="email",
                    message=f"{label} private follow-up",
                    is_demo=False,
                    owner_id=owner.id,
                ),
            ])
        db.add(Lead(
            name="Unassigned legacy lead",
            email="unassigned.analytics@example.com",
            source="Website",
            status="new",
            is_demo=False,
        ))
        db.commit()

    snapshot = client.get("/api/analytics")
    assert snapshot.status_code == 200
    for domain in ("leads", "customers", "products", "campaigns", "follow_ups"):
        assert snapshot.json()[domain]["scope"]["total"] == 1

    captured_context = []

    async def recommend(*, prompt, context):
        captured_context.append(context)
        return "Owner-scoped recommendation"

    from app.api.routes import analytics as analytics_routes
    monkeypatch.setattr(analytics_routes, "generate_customer_recommendations", recommend)
    recommendation = client.post(
        "/api/analytics/customers/recommendations",
        json={"prompt": "Suggest a useful action."},
    )
    assert recommendation.status_code == 200
    assert captured_context[0]["customer"]["scope"]["total"] == 1
    assert captured_context[0]["customer"]["segment_distribution"] == [
        {"value": "Owner A", "count": 1}
    ]
    assert "Owner B" not in str(captured_context[0])


def test_import_duplicate_detection_and_idempotency_are_owner_scoped(auth_client):
    client, engine = auth_client
    owner_a_response = client.post("/api/auth/register", json={
        "email": "import-owner-a@example.com",
        "display_name": "Import Owner A",
        "password": "import-owner-a-secure-password",
    })
    assert owner_a_response.status_code == 200
    with Session(engine) as db:
        owner = db.query(User).filter(User.email == "import-owner-a@example.com").one()
        db.add(Lead(
            name="Existing owner A lead",
            email="shared-import@example.com",
            source="Website",
            status="new",
            is_demo=False,
            owner_id=owner.id,
        ))
        db.commit()

    upload = b"name,email,source\nShared Lead,shared-import@example.com,Website"
    headers = {
        "content-type": "text/csv",
        "X-Idempotency-Key": "same-client-key",
    }
    owner_a_preview = client.post(
        "/api/imports/preview?filename=shared.csv&category=leads",
        content=upload,
        headers=headers,
    )
    assert owner_a_preview.status_code == 200
    assert owner_a_preview.json()["duplicate_row_count"] == 1

    with TestClient(app) as owner_b_client:
        owner_b_response = register_verified(owner_b_client, {
            "email": "import-owner-b@example.com",
            "display_name": "Import Owner B",
            "password": "import-owner-b-secure-password",
        })
        assert owner_b_response.status_code == 200
        owner_b_preview = owner_b_client.post(
            "/api/imports/preview?filename=shared.csv&category=leads",
            content=upload,
            headers=headers,
        )
        assert owner_b_preview.status_code == 200, owner_b_preview.text
        assert owner_b_preview.json()["duplicate_row_count"] == 0
        assert owner_b_preview.json()["batch_id"] != owner_a_preview.json()["batch_id"]
        with Session(engine) as db:
            owner_b_batch = db.get(ImportBatch, owner_b_preview.json()["batch_id"])
            assert owner_b_batch is not None
            assert owner_b_batch.owner_id is not None
        confirmed = owner_b_client.post(
            f"/api/imports/{owner_b_preview.json()['batch_id']}/confirm",
            headers={"X-Idempotency-Key": owner_b_preview.json()["idempotency_key"]},
        )
        assert confirmed.status_code == 200, confirmed.text

    retried = client.post(
        "/api/imports/preview?filename=shared.csv&category=leads",
        content=upload,
        headers=headers,
    )
    assert retried.status_code == 200
    assert retried.json()["batch_id"] == owner_a_preview.json()["batch_id"]


def test_dataset_import_and_ml_records_are_scoped_to_the_owner(auth_client):
    client, engine = auth_client
    owner_a_response = client.post("/api/auth/register", json={
        "email": "datasets-a@example.com",
        "display_name": "Dataset Owner",
        "password": "datasets-a-secure-password",
    })
    assert owner_a_response.status_code == 200
    preview = client.post(
        "/api/imports/preview?filename=leads.csv&category=leads",
        headers={
            "content-type": "text/csv",
            "X-Idempotency-Key": "private-import-owner-a",
        },
        content=b"name,email,source\nPrivate Import,private-import@example.com,Website",
    )
    assert preview.status_code == 200, preview.text
    confirmed = client.post(
        f"/api/imports/{preview.json()['batch_id']}/confirm",
        headers={"X-Idempotency-Key": "private-import-owner-a"},
    )
    assert confirmed.status_code == 200, confirmed.text
    dataset_id = confirmed.json()["dataset_id"]
    version_id = confirmed.json()["dataset_version_id"]
    with Session(engine) as db:
        owner = db.query(User).filter(User.email == "datasets-a@example.com").one()
        set_authenticated_user_id(db, owner.id)
        db.add(MLWorkflow(
            dataset_version_id=version_id,
            name="private-owner-workflow",
            status="ready",
        ))
        db.commit()

    owner_workflows = client.get("/api/ml/workflows")
    assert owner_workflows.status_code == 200
    assert [item["name"] for item in owner_workflows.json()] == [
        "private-owner-workflow"
    ]
    with TestClient(app) as owner_b_client:
        owner_b_response = register_verified(owner_b_client, {
            "email": "datasets-b@example.com",
            "display_name": "Other Owner",
            "password": "datasets-b-secure-password",
        })
        assert owner_b_response.status_code == 200
        assert owner_b_client.get("/api/datasets").json() == []
        assert owner_b_client.get(f"/api/datasets/{dataset_id}").status_code == 404
        assert owner_b_client.get(
            f"/api/datasets/{dataset_id}/eda"
        ).status_code == 404
        assert owner_b_client.post(
            f"/api/imports/{preview.json()['batch_id']}/confirm"
        ).status_code == 404
        assert owner_b_client.get("/api/ml/workflows").json() == []
        assert owner_b_client.post(
            "/api/ml/workflows/leads/train",
            params={"dataset_version_id": version_id},
        ).status_code == 404


def test_cookie_attributes_are_secure_and_auth_responses_do_not_expose_tokens(
    auth_client,
    monkeypatch,
):
    client, _engine = auth_client
    monkeypatch.setattr(
        auth_routes,
        "settings",
        type("CookieSettings", (), {
            "session_cookie_secure": True,
            "otp_hash_secret": "auth-test-otp-secret",
            "brevo_api_key": "auth-test-email-key",
        })(),
    )
    started = client.raw.post("https://testserver/api/auth/register", json={
        "email": "cookie-owner@example.com",
    })
    assert started.status_code == 202
    verified = client.raw.post("https://testserver/api/auth/register/verify", json={
        "email": "cookie-owner@example.com",
        "otp": client.sent_codes["cookie-owner@example.com"],
    })
    assert verified.status_code == 200
    response = client.raw.post("https://testserver/api/auth/register/complete", json={
        "display_name": "Cookie Owner",
        "password": "cookie-owner-secure-password",
    })

    assert response.status_code == 200
    assert "session_token" not in response.json()
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "SameSite=none" in cookie
    assert "Path=/" in cookie
    assert "Max-Age=86400" in cookie
    assert response.headers["cache-control"] == "no-store"
    assert client.get("https://testserver/api/auth/me").status_code == 200

    logged_out = client.post("https://testserver/api/auth/logout")
    assert logged_out.status_code == 204
    clear_cookie = logged_out.headers["set-cookie"]
    assert "HttpOnly" in clear_cookie
    assert "Secure" in clear_cookie
    assert "SameSite=none" in clear_cookie
    assert "Path=/" in clear_cookie
    assert "Max-Age=0" in clear_cookie
    assert client.get("https://testserver/api/auth/me").status_code == 401


def test_registration_demo_seed_closes_its_session_after_failure(tmp_path, monkeypatch, caplog):
    engine = create_engine(f"sqlite:///{tmp_path / 'seed-failure.db'}")

    def fail_seed(_db, _user_id):
        raise RuntimeError("seed failed")

    monkeypatch.setattr(auth_routes, "seed_demo_dataset", fail_seed)

    auth_routes._seed_registered_user_demo_data(1, engine)

    assert engine.pool.checkedout() == 0
    assert "Could not seed demo data for newly registered user 1." in caplog.text
    engine.dispose()


def test_cookie_secure_setting_defaults_to_deployment_environment(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("SESSION_COOKIE_SECURE", raising=False)
    assert _boolean_setting("SESSION_COOKIE_SECURE", True) is True

    monkeypatch.setenv("ENVIRONMENT", "development")
    assert _boolean_setting("SESSION_COOKIE_SECURE", False) is False

    monkeypatch.setenv("SESSION_COOKIE_SECURE", "invalid")
    with pytest.raises(ValueError, match="SESSION_COOKIE_SECURE must be true or false"):
        _boolean_setting("SESSION_COOKIE_SECURE", True)


def test_production_requires_secure_cookies_and_explicit_cors_origins():
    with pytest.raises(ValueError, match="SESSION_COOKIE_SECURE must be true"):
        Settings(environment="production", session_cookie_secure=False)
    with pytest.raises(ValueError, match="must not contain '\\*'"):
        _parse_cors_origins("https://bizz-growth-ai-beta.vercel.app,*")
    assert "http://localhost:3000" not in _configured_cors_origins("production")


def test_owner_migration_preserves_legacy_rows_without_guessing_ownership(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy-ownership.db'}")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT NOT NULL)"
        ))
        connection.execute(
            text("INSERT INTO users (id, email) VALUES (9, 'legacy-owner@example.com')")
        )
        for table_name in OWNED_TABLES:
            if table_name == "leads":
                connection.execute(text(
                    "CREATE TABLE leads (id INTEGER PRIMARY KEY, email TEXT NOT NULL)"
                ))
            else:
                connection.execute(text(
                    f"CREATE TABLE {table_name} (id INTEGER PRIMARY KEY)"
                ))
        connection.execute(
            text("INSERT INTO leads (id, email) VALUES (7, 'legacy@example.com')")
        )

    _migrate_ownership_columns(engine)

    assert all(
        "owner_id" in {
            column["name"]
            for column in inspect(engine).get_columns(table_name)
        }
        for table_name in OWNED_TABLES
    )
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT id, email, owner_id FROM leads WHERE id = 7")
        ).one()
        user = connection.execute(
            text("SELECT id, email FROM users WHERE id = 9")
        ).one()
    assert row.id == 7
    assert row.email == "legacy@example.com"
    assert row.owner_id is None
    assert user.id == 9
    assert user.email == "legacy-owner@example.com"
