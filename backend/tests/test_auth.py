import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.connection import Base, get_db
from app.main import app
from app.models import AuthSession, User


@pytest.fixture
def auth_client(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'auth.db'}")
    Base.metadata.create_all(engine)

    def override_get_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, engine
    app.dependency_overrides.pop(get_db, None)


def test_register_login_me_and_logout(auth_client):
    client, engine = auth_client
    registered = client.post("/api/auth/register", json={
        "email": "Owner@Example.com",
        "display_name": "Owner",
        "password": "long-secure-password",
    })
    assert registered.status_code == 201
    body = registered.json()
    assert body["user"]["email"] == "owner@example.com"
    token = body["session_token"]
    assert token

    me = client.get(
        "/api/auth/me",
        headers={"X-Session-Token": token},
    )
    assert me.status_code == 200
    assert me.json()["email"] == "owner@example.com"

    logged_out = client.post(
        "/api/auth/logout",
        headers={"X-Session-Token": token},
    )
    assert logged_out.status_code == 204

    expired_me = client.get(
        "/api/auth/me",
        headers={"X-Session-Token": token},
    )
    assert expired_me.status_code == 401

    login = client.post("/api/auth/login", json={
        "email": "owner@example.com",
        "password": "long-secure-password",
    })
    assert login.status_code == 200
    assert login.json()["user"]["email"] == "owner@example.com"

    with Session(engine) as db:
        user = db.query(User).one()
        assert user.password_hash.startswith("pbkdf2_sha256$")
        assert db.query(AuthSession).count() >= 2


def test_login_rejects_invalid_credentials_and_duplicate_registration(auth_client):
    client, _engine = auth_client
    payload = {
        "email": "owner@example.com",
        "display_name": "Owner",
        "password": "long-secure-password",
    }
    assert client.post("/api/auth/register", json=payload).status_code == 201
    assert client.post("/api/auth/register", json=payload).status_code == 409
    invalid = client.post("/api/auth/login", json={
        "email": "owner@example.com",
        "password": "wrong-password",
    })
    assert invalid.status_code == 401
