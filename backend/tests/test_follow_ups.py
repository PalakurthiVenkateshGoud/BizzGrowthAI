import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import follow_ups as follow_up_routes
from app.main import app
from app.models import Lead
from app.services import groq
from app.services.groq import (
    GroqTimeoutError,
    GroqUnavailableError,
)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def groq_settings(monkeypatch):
    monkeypatch.setattr(groq, "settings", SimpleNamespace(
        groq_api_key="test-groq-key",
        groq_model="openai/gpt-oss-20b",
        groq_timeout_seconds=45,
    ))


def create_lead(client: TestClient) -> int:
    email = f"follow-up-{uuid4()}@example.com"
    response = client.post("/api/leads", json={
        "name": "Priya Reddy",
        "email": email,
        "source": "Referral",
        "status": "interested",
        "engagement_score": 82,
    })
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_groq_status_routes_keep_legacy_response_fields(client, monkeypatch):
    async def status():
        return {
            "provider": "groq",
            "available": True,
            "model": "openai/gpt-oss-20b",
            "primary_model": "openai/gpt-oss-20b",
            "fallback_model": "",
            "primary_available": True,
            "fallback_available": False,
            "message": "Groq is ready with model openai/gpt-oss-20b.",
        }

    monkeypatch.setattr(follow_up_routes, "groq_status", status)
    for path in (
        "/api/follow-ups/groq/status",
        "/api/follow-ups/ollama/status",
    ):
        response = client.get(path)
        assert response.status_code == 200
        assert response.json()["provider"] == "groq"
        assert response.json()["model"] == "openai/gpt-oss-20b"
        assert response.json()["fallback_available"] is False


def test_follow_up_crud_and_utc_date_status_handling(client):
    lead_id = create_lead(client)
    future_due = datetime.now(timezone.utc) + timedelta(days=2)
    past_due = datetime.now(timezone.utc) - timedelta(days=1)
    record_id = None
    try:
        created = client.post("/api/follow-ups", json={
            "lead_id": lead_id,
            "due_at": future_due.isoformat(),
            "status": "pending",
            "priority": "medium",
            "channel": "email",
            "is_demo": False,
        })
        assert created.status_code == 201, created.text
        record = created.json()
        record_id = record["id"]
        assert record["status"] == "pending"
        assert record["priority"] == "medium"
        assert record["ai_generated"] is False
        assert datetime.fromisoformat(record["due_at"]).utcoffset() == timedelta(0)

        filtered = client.get("/api/follow-ups", params={
            "status": "pending",
            "demo": False,
            "due_after": datetime.now(timezone.utc).isoformat(),
        })
        assert filtered.status_code == 200
        assert any(item["id"] == record_id for item in filtered.json())

        analytics_follow_ups = client.get("/api/analytics/follow-ups", params={
            "status": "pending",
        })
        assert analytics_follow_ups.status_code == 200, analytics_follow_ups.text
        assert any(
            item["id"] == record_id and item["priority"] == "medium"
            for item in analytics_follow_ups.json()["priority_items"]
        )

        completed = client.patch(f"/api/follow-ups/{record_id}", json={
            "status": "completed",
            "due_at": past_due.isoformat(),
        })
        assert completed.status_code == 200
        assert completed.json()["status"] == "completed"

        overdue = client.patch(f"/api/follow-ups/{record_id}", json={"status": "pending"})
        assert overdue.status_code == 200
        assert overdue.json()["status"] == "overdue"

        rescheduled = client.patch(f"/api/follow-ups/{record_id}", json={
            "due_at": future_due.isoformat(),
        })
        assert rescheduled.status_code == 200
        assert rescheduled.json()["status"] == "pending"

        assert client.patch(f"/api/follow-ups/{record_id}", json={"status": "invalid"}).status_code == 422
        assert client.post("/api/follow-ups", json={
            "lead_id": 99999999,
            "due_at": future_due.isoformat(),
        }).status_code == 422

        assert client.delete(f"/api/follow-ups/{record_id}").status_code == 204
        record_id = None
        assert client.get("/api/follow-ups/99999999").status_code == 404
    finally:
        if record_id is not None:
            client.delete(f"/api/follow-ups/{record_id}")
        client.delete(f"/api/leads/{lead_id}")


def test_follow_up_draft_uses_linked_lead_and_persists_only_success(client, monkeypatch):
    lead_id = create_lead(client)
    due_at = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    created = client.post("/api/follow-ups", json={
        "lead_id": lead_id,
        "due_at": due_at,
        "channel": "whatsapp",
        "message": "Existing saved copy",
    })
    assert created.status_code == 201, created.text
    record_id = created.json()["id"]
    calls = []

    async def generate(lead, channel, goal):
        calls.append((lead.name, lead.source, lead.status, lead.engagement_score, channel, goal))
        return "Hello Priya, thanks for your referral. Would a short call help?"

    monkeypatch.setattr(follow_up_routes, "generate_follow_up_draft", generate)
    try:
        response = client.post(
            f"/api/follow-ups/{record_id}/draft",
            json={"goal": "Offer a short call"},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert response.headers["X-Groq-Model"] == follow_up_routes.settings.groq_model
        assert response.headers["X-Ollama-Model"] == follow_up_routes.settings.groq_model
        assert calls == [("Priya Reddy", "Referral", "interested", 82, "whatsapp", "Offer a short call")]
        assert body["message"].startswith("Hello Priya")
        assert body["ai_generated"] is True

        async def unavailable(*_args):
            raise GroqUnavailableError("Groq API is not reachable.")

        monkeypatch.setattr(follow_up_routes, "generate_follow_up_draft", unavailable)
        unavailable_response = client.post(f"/api/follow-ups/{record_id}/draft", json={})
        assert unavailable_response.status_code == 503
        assert "not reachable" in unavailable_response.json()["detail"]
        assert client.get(f"/api/follow-ups/{record_id}").json()["message"] == body["message"]

        async def timeout(*_args):
            raise GroqTimeoutError("Groq generation timed out.")

        monkeypatch.setattr(follow_up_routes, "generate_follow_up_draft", timeout)
        timeout_response = client.post(f"/api/follow-ups/{record_id}/draft", json={})
        assert timeout_response.status_code == 504
        assert "timed out" in timeout_response.json()["detail"]
        assert client.get(f"/api/follow-ups/{record_id}").json()["message"] == body["message"]

        assert client.post(
            f"/api/follow-ups/{record_id}/draft",
            json={"goal": "   "},
        ).status_code == 422
    finally:
        client.delete(f"/api/follow-ups/{record_id}")
        client.delete(f"/api/leads/{lead_id}")


@pytest.mark.parametrize(
    ("channel", "generated_message", "expected_emojis", "channel_guidance"),
    [
        (
            "email",
            "Hello Priya, thanks for your referral. Would you like to discuss the weekend yoga classes on a short call? 🤝",
            ["🤝"],
            "1-2 subtle, professional emojis for email",
        ),
        (
            "whatsapp",
            "Hi Priya 👋 Thanks for your referral! Would you like to chat about the weekend yoga classes? 🙂",
            ["👋", "🙂"],
            "2-3 friendly, relevant emojis for WhatsApp",
        ),
    ],
)
def test_groq_generation_payload_contains_lead_context_and_channel_emoji_guidance(
    monkeypatch,
    channel,
    generated_message,
    expected_emojis,
    channel_guidance,
):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {
                "content": generated_message,
            }}]}

    class FakeAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, path, json):
            captured["path"] = path
            captured["payload"] = json
            return FakeResponse()

    monkeypatch.setattr(groq.httpx, "AsyncClient", lambda **_kwargs: FakeAsyncClient())
    lead = Lead(
        name="Priya Reddy",
        email="private@example.com",
        source="Referral",
        status="interested",
        engagement_score=82,
        classification="Hot",
    )
    goal = "Follow up on her interest in weekend yoga classes and offer a short call"
    result = asyncio.run(groq.generate_follow_up_draft(lead, channel, goal))

    system_prompt = captured["payload"]["messages"][0]["content"]
    prompt = captured["payload"]["messages"][1]["content"]
    assert captured["path"] == "/chat/completions"
    assert captured["payload"]["stream"] is False
    assert "1-3 relevant emojis naturally when appropriate" in system_prompt
    assert channel_guidance in system_prompt
    assert "Never include internal engagement scores" in system_prompt
    assert "reveal Hot, Warm, or Cold lead classifications" in system_prompt
    assert "Never assume the customer has decided to purchase or proceed" in system_prompt
    assert "actual details and interests explicitly provided" in system_prompt
    assert "natural, professional, and conversational" in system_prompt
    assert f"Channel: {channel}" in prompt
    assert "Priya Reddy" in prompt
    assert "Referral" in prompt
    assert "interested" in prompt
    assert "82/100" not in prompt
    assert "Hot" not in prompt
    assert goal in prompt
    assert all(emoji in result for emoji in expected_emojis)
    assert len(expected_emojis) <= 3
    assert result == generated_message


@pytest.mark.parametrize(
    ("failure", "expected_error"),
    [
        (httpx.ConnectError("connection refused"), GroqUnavailableError),
        (httpx.ReadTimeout("request timed out"), GroqTimeoutError),
    ],
)
def test_groq_generation_reports_connection_and_timeout_failures(
    monkeypatch,
    failure,
    expected_error,
):
    class FakeAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            raise failure

    monkeypatch.setattr(groq.httpx, "AsyncClient", lambda **_kwargs: FakeAsyncClient())
    lead = Lead(
        name="Priya Reddy",
        email="private@example.com",
        source="Referral",
        status="interested",
        engagement_score=82,
    )
    with pytest.raises(expected_error):
        asyncio.run(groq.generate_follow_up_draft(lead, "email", "Check in"))
