import asyncio
from threading import Event

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.core.config import settings
from app import main


def test_lifespan_does_not_wait_for_schema_or_demo_initialization(monkeypatch):
    schema_started = Event()
    release_schema = Event()
    seeding_started = Event()
    release_seeding = Event()

    def wait_for_schema():
        schema_started.set()
        if not release_schema.wait(timeout=5):
            raise TimeoutError("Test did not release schema initialization.")

    def wait_for_seeding():
        seeding_started.set()
        if not release_seeding.wait(timeout=5):
            raise TimeoutError("Test did not release background seeding.")

    monkeypatch.setattr(main, "init_db", wait_for_schema)
    monkeypatch.setattr(main, "_initialize_application", wait_for_seeding)

    async def verify_lifespan():
        test_app = FastAPI()
        context = main.lifespan(test_app)
        await asyncio.wait_for(context.__aenter__(), timeout=1)
        assert test_app.state.startup_status == "initializing"
        assert await asyncio.to_thread(schema_started.wait, 1)
        release_schema.set()
        assert await asyncio.to_thread(seeding_started.wait, 1)
        assert test_app.state.startup_status == "ready"
        release_seeding.set()
        await asyncio.wait_for(test_app.state.startup_task, timeout=1)
        assert test_app.state.startup_status == "ready"
        await context.__aexit__(None, None, None)

    asyncio.run(verify_lifespan())


def test_requests_receive_retryable_status_while_database_initializes(monkeypatch):
    initialization_started = Event()
    release_initialization = Event()
    initialization_finished = Event()

    def wait_for_initialization():
        initialization_started.set()
        if not release_initialization.wait(timeout=5):
            raise TimeoutError("Test did not release database initialization.")
        initialization_finished.set()

    monkeypatch.setattr(main, "init_db", wait_for_initialization)
    monkeypatch.setattr(main, "_initialize_application", lambda: None)

    with TestClient(main.app) as client:
        assert initialization_started.wait(timeout=1)
        response = client.get(
            "/api/auth/me",
            headers={"Origin": "https://bizz-growth-ai-beta.vercel.app"},
        )
        assert response.status_code == 503
        assert response.headers["retry-after"] == "2"
        assert response.headers["access-control-allow-origin"] == (
            "https://bizz-growth-ai-beta.vercel.app"
        )
        release_initialization.set()
        assert initialization_finished.wait(timeout=1)


def test_database_session_closes_after_successful_initialization(monkeypatch):
    class FakeQuery:
        def order_by(self, *_args):
            return self

        def all(self):
            return []

    class FakeSession:
        closed = False

        def query(self, *_args):
            return FakeQuery()

        def commit(self):
            pass

        def rollback(self):
            raise AssertionError("Successful initialization should not roll back.")

        def close(self):
            self.closed = True

    session = FakeSession()
    monkeypatch.setattr(main, "SessionLocal", lambda: session)
    monkeypatch.setattr(main, "seed_database", lambda _db: None)
    monkeypatch.setattr(
        main.lead_scoring_model,
        "train",
        lambda _db: {"model_ready": False},
    )

    main._initialize_application()

    assert session.closed


def test_database_session_closes_after_initialization_failure(monkeypatch):
    class FakeSession:
        closed = False
        rolled_back = False

        def rollback(self):
            self.rolled_back = True

        def close(self):
            self.closed = True

    session = FakeSession()
    monkeypatch.setattr(main, "SessionLocal", lambda: session)

    def fail_seed(_db):
        raise RuntimeError("seed failed")

    monkeypatch.setattr(main, "seed_database", fail_seed)
    try:
        main._initialize_application()
    except RuntimeError as error:
        assert str(error) == "seed failed"
    else:
        raise AssertionError("Initialization failure should propagate to the worker.")

    assert session.rolled_back
    assert session.closed


def test_initialization_failure_does_not_prevent_lifespan_startup(monkeypatch):
    def fail_schema_initialization():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(main, "init_db", fail_schema_initialization)

    async def verify_lifespan():
        test_app = FastAPI()
        context = main.lifespan(test_app)
        await asyncio.wait_for(context.__aenter__(), timeout=1)
        await asyncio.wait_for(test_app.state.startup_task, timeout=1)
        assert test_app.state.startup_status == "failed"
        await context.__aexit__(None, None, None)

    asyncio.run(verify_lifespan())


def test_vercel_preview_cors_is_credentialed_and_project_scoped():
    test_app = FastAPI()
    test_app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET"],
        allow_headers=["content-type"],
    )

    with TestClient(test_app) as client:
        trusted_origins = (
            "https://bizz-growth-ai-beta.vercel.app",
            "https://bizz-growth-83oiwt10e-bizz-growth-ai.vercel.app",
        )
        for origin in trusted_origins:
            response = client.options(
                "/api/auth/me",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "content-type",
                },
            )
            assert response.status_code == 200
            assert response.headers["access-control-allow-origin"] == origin
            assert response.headers["access-control-allow-credentials"] == "true"

        unrelated_origin = "https://another-project.vercel.app"
        rejected = client.options(
            "/api/auth/me",
            headers={
                "Origin": unrelated_origin,
                "Access-Control-Request-Method": "GET",
            },
        )
        assert "access-control-allow-origin" not in rejected.headers
