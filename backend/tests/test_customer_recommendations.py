from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.routes import analytics as analytics_routes
from app.database.connection import Base, get_db
from app.main import app
from app.models import Customer
from app.services import groq
from app.services.groq import (
    GeneratedText,
    GroqResponseError,
    GroqTimeoutError,
    GroqUnavailableError,
)
from conftest import owned_test_session


@pytest.fixture
def recommendation_client(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'customer-recommendations.db'}")
    Base.metadata.create_all(engine)

    def override_get_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, engine
    app.dependency_overrides.pop(get_db, None)


def add_customer(engine, *, demo=False):
    with owned_test_session(engine) as db:
        db.add(Customer(
            name="Demo Customer" if demo else "Real Customer",
            email="demo-customer@example.com" if demo else "real-customer@example.com",
            segment="Engaged",
            lifetime_value=1200,
            sentiment="Positive",
            is_demo=demo,
            created_at=datetime(2026, 1, 2, 9, 0),
        ))
        db.commit()


def test_valid_source_backed_context_generates_mocked_recommendation(
    recommendation_client,
    monkeypatch,
):
    client, engine = recommendation_client
    add_customer(engine)

    async def generate(*, prompt, context):
        assert prompt
        assert context["customer"]["scope"]["status"] == "ready"
        assert context["availability"]["stored_segment_distribution"]["status"] == "available"
        assert context["availability"]["repeat_purchase"]["status"] == "unavailable"
        return GeneratedText(
            "Use the stored segment label to suggest a cautious review of customer outreach.",
            "openai/gpt-oss-20b",
        )

    monkeypatch.setattr(analytics_routes, "generate_customer_recommendations", generate)
    response = client.post(
        "/api/analytics/customers/recommendations",
        json={"prompt": "Suggest a cautious next step."},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "generated"
    assert body["recommendation"]
    assert body["model"] == "openai/gpt-oss-20b"
    assert "stored lifetime_value" in " ".join(body["limitations"]).lower()


def test_empty_customer_dataset_returns_insufficient_without_generation(recommendation_client, monkeypatch):
    client, _engine = recommendation_client
    called = False

    async def generate(**_kwargs):
        nonlocal called
        called = True
        return GeneratedText("Should not be returned.", "test-model")

    monkeypatch.setattr(analytics_routes, "generate_customer_recommendations", generate)
    response = client.post("/api/analytics/customers/recommendations", json={})

    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_data"
    assert response.json()["recommendation"] is None
    assert (
        "No eligible customers in the active dataset are available."
        in response.json()["limitations"]
    )
    assert called is False


def test_demo_customer_is_excluded_before_generation(recommendation_client, monkeypatch):
    client, engine = recommendation_client
    add_customer(engine, demo=True)
    called = False

    async def generate(**_kwargs):
        nonlocal called
        called = True
        return GeneratedText("Should not be returned.", "test-model")

    monkeypatch.setattr(analytics_routes, "generate_customer_recommendations", generate)
    response = client.post("/api/analytics/customers/recommendations", json={})

    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_data"
    assert called is False


def test_unavailable_and_insufficient_metrics_are_not_used_as_evidence(recommendation_client, monkeypatch):
    client, engine = recommendation_client
    add_customer(engine)
    captured_context = {}

    async def generate(*, prompt, context):
        captured_context.update(context)
        return GeneratedText(
            "Review the stored segment metadata and state that purchase and churn evidence is unavailable.",
            "test-model",
        )

    monkeypatch.setattr(analytics_routes, "generate_customer_recommendations", generate)
    response = client.post("/api/analytics/customers/recommendations", json={
        "prompt": "Give a cautious recommendation.",
    })

    assert response.status_code == 200
    availability = captured_context["availability"]
    assert availability["repeat_purchase"]["status"] == "unavailable"
    assert availability["retention"]["status"] == "unavailable"
    assert availability["churn"]["status"] == "unavailable"
    assert availability["verified_lifetime_value"]["status"] == "unavailable"
    assert "realized revenue" in captured_context["customer"]["stored_lifetime_value"]["caveat"]


@pytest.mark.parametrize(
    ("exception", "status_code"),
    [
        (GroqUnavailableError("Groq unavailable"), 503),
        (GroqTimeoutError("Groq timeout"), 504),
        (GroqResponseError("Groq response error"), 502),
    ],
)
def test_groq_provider_failures_are_reported(
    recommendation_client,
    monkeypatch,
    exception,
    status_code,
):
    client, engine = recommendation_client
    add_customer(engine)

    async def generate(**_kwargs):
        raise exception

    monkeypatch.setattr(analytics_routes, "generate_customer_recommendations", generate)
    response = client.post("/api/analytics/customers/recommendations", json={})

    assert response.status_code == status_code


def test_mocked_groq_rejects_unsupported_purchase_and_churn_claims(monkeypatch):
    async def generate(_messages, *_args, **_kwargs):
        return GeneratedText(
            "This customer has purchased recently and is at risk of churn.",
            "test-model",
        )

    monkeypatch.setattr(groq, "_generate_chat_completion", generate)

    with pytest.raises(GroqResponseError, match="unsupported customer"):
        import asyncio
        asyncio.run(groq.generate_customer_recommendations(
            prompt="Recommend a next step.",
            context={"customer": {"scope": {"status": "ready", "total": 1}}},
        ))


def test_customer_recommendation_retries_unsupported_claim_once(monkeypatch):
    responses = iter([
        GeneratedText(
            "This customer has purchased recently and is at risk of churn.",
            "test-model",
        ),
        GeneratedText(
            "Review the stored segment label; purchase and churn evidence is unavailable.",
            "test-model",
        ),
    ])
    calls = 0

    async def generate(_messages, *_args, **_kwargs):
        nonlocal calls
        calls += 1
        return next(responses)

    monkeypatch.setattr(groq, "_generate_chat_completion", generate)

    import asyncio
    result = asyncio.run(groq.generate_customer_recommendations(
        prompt="Recommend a next step.",
        context={"customer": {"scope": {"status": "ready", "total": 1}}},
    ))

    assert str(result) == (
        "Review the stored segment label; purchase and churn evidence is unavailable."
    )
    assert result.model == "test-model"
    assert calls == 2


def test_recommendation_context_is_bounded_and_excludes_customer_identity(monkeypatch):
    captured_messages = {}

    async def generate(messages, *_args, **_kwargs):
        captured_messages["messages"] = messages
        return GeneratedText(
            "Use stored segment metadata only and state that behavior evidence is unavailable.",
            "test-model",
        )

    monkeypatch.setattr(groq, "_generate_chat_completion", generate)

    context = {
        "customer": {
            "scope": {"status": "ready", "total": 1},
            "segment_distribution": [{"value": "Engaged", "count": 1}],
        },
        "availability": {
            "repeat_purchase": {"status": "unavailable"},
            "stored_lifetime_value": {
                "caveat": "Not evidence of realized revenue or sales.",
            },
        },
    }

    import asyncio
    asyncio.run(groq.generate_customer_recommendations(
        prompt="Give a cautious recommendation.",
        context=context,
    ))

    serialized = repr(captured_messages["messages"])
    assert "Private Customer" not in serialized
    assert "private@example.com" not in serialized
    assert "9876543210" not in serialized
    assert "unavailable" in serialized


def test_recommendation_context_over_limit_is_rejected(monkeypatch):
    called = False

    async def generate(*_args, **_kwargs):
        nonlocal called
        called = True
        return GeneratedText("Should not be generated.", "test-model")

    monkeypatch.setattr(groq, "_generate_chat_completion", generate)

    with pytest.raises(GroqResponseError, match="too large"):
        import asyncio
        asyncio.run(groq.generate_customer_recommendations(
            prompt="Recommend.",
            context={"padding": "x" * 12_001},
        ))

    assert called is False
