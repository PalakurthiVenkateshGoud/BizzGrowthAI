import asyncio
from threading import Event

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.core.config import settings
from app import main


def test_existing_user_demo_seeding_runs_after_startup(monkeypatch):
    seed_started = Event()
    release_seed = Event()
    seed_finished = Event()

    class FakeSession:
        def close(self):
            pass

    def wait_for_seed_release():
        seed_started.set()
        if not release_seed.wait(timeout=5):
            raise TimeoutError("Test did not release background seeding.")
        seed_finished.set()

    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "SessionLocal", FakeSession)
    monkeypatch.setattr(main, "seed_database", lambda _db: None)
    monkeypatch.setattr(
        main.lead_scoring_model,
        "train",
        lambda _db: {"model_ready": False},
    )
    monkeypatch.setattr(main, "_seed_existing_user_datasets", wait_for_seed_release)

    async def verify_lifespan():
        context = main.lifespan(FastAPI())
        await asyncio.wait_for(context.__aenter__(), timeout=1)
        try:
            assert seed_started.wait(timeout=1)
            assert not seed_finished.is_set()
        finally:
            release_seed.set()
            await asyncio.wait_for(context.__aexit__(None, None, None), timeout=1)
        assert seed_finished.is_set()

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
