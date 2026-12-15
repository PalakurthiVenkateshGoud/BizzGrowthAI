import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import assistant as assistant_routes
from app.core.config import (
    MAX_ASSISTANT_HISTORY_CHARS,
    MAX_ASSISTANT_HISTORY_MESSAGES,
    MAX_CONVERSATION_CONTENT_LENGTH,
)
from app.main import app
from app.services import groq
from app.services.groq import (
    GroqResponseError,
    GroqTimeoutError,
    GroqUnavailableError,
    _validate_marketing_claims,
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


def assistant_payload(**overrides):
    payload = {
        "prompt": "Write an Instagram caption introducing our new consulting service.",
        "task": "social_caption",
        "platform": "Instagram",
        "tone": "Friendly",
        "business_type": "Business consulting",
        "product": "Growth consultation",
        "product_details": "A 45-minute introductory consultation.",
        "target_audience": "Small business owners",
        "objective": "Encourage owners to ask about a consultation",
    }
    payload.update(overrides)
    return payload


def delete_assistant_conversation(client: TestClient, conversation_id: str) -> None:
    for message in client.get(f"/api/assistant/conversations/{conversation_id}").json():
        response = client.delete(f"/api/conversations/{message['id']}")
        assert response.status_code == 204


def test_assistant_generation_persists_conversation_and_history(client, monkeypatch):
    captured = []

    async def generate(**kwargs):
        captured.append(kwargs)
        return "Small steps can unlock meaningful growth. Let's explore your next move."

    monkeypatch.setattr(assistant_routes, "generate_marketing_content", generate)
    response = client.post("/api/assistant/generate", json=assistant_payload())
    assert response.status_code == 201, response.text
    result = response.json()
    conversation_id = result["conversation_id"]
    assert result["model"]
    assert result["user_message"]["role"] == "user"
    assert result["user_message"]["is_ai_generated"] is False
    assert result["assistant_message"]["role"] == "assistant"
    assert result["assistant_message"]["is_ai_generated"] is True
    assert len(captured) == 1
    generated = captured[0]
    assert generated["task"] == "social_caption"
    assert generated["prompt"] == "Write an Instagram caption introducing our new consulting service."
    assert generated["business_type"] == "Business consulting"
    assert generated["product"] == "Growth consultation"
    assert generated["product_details"].startswith("A 45-minute introductory consultation.\nDataset context:")
    assert '"status":"insufficient_data"' in generated["product_details"]
    assert generated["target_audience"] == "Small business owners"
    assert generated["platform"] == "Instagram"
    assert generated["tone"] == "Friendly"
    assert generated["objective"] == "Encourage owners to ask about a consultation"
    assert generated["conversation_history"] == []

    history = client.get(f"/api/assistant/conversations/{conversation_id}")
    assert history.status_code == 200
    assert [message["role"] for message in history.json()] == ["user", "assistant"]
    assert history.json()[1]["content"] == result["assistant_message"]["content"]
    assert history.json()[0]["generation_metadata"]["business_type"] == "Business consulting"
    for message in history.json():
        created_at = datetime.fromisoformat(message["created_at"])
        assert created_at.tzinfo is not None
        assert created_at.utcoffset() == timezone.utc.utcoffset(created_at)

    listing = client.get("/api/assistant/conversations")
    assert listing.status_code == 200
    thread_page = listing.json()
    thread = next(
        item for item in thread_page["items"]
        if item["conversation_id"] == conversation_id
    )
    assert thread["message_count"] == 2
    assert thread["title"]
    for key in ("created_at", "updated_at"):
        timestamp = datetime.fromisoformat(thread[key])
        assert timestamp.tzinfo is not None
        assert timestamp.utcoffset() == timezone.utc.utcoffset(timestamp)
    edited_message = client.patch(
        f"/api/conversations/{history.json()[1]['id']}",
        json={"content": "Edited content remains supported."},
    )
    assert edited_message.status_code == 200
    edited_timestamp = datetime.fromisoformat(edited_message.json()["created_at"])
    assert edited_timestamp.tzinfo is not None
    assert edited_timestamp.utcoffset() == timezone.utc.utcoffset(edited_timestamp)
    delete_assistant_conversation(client, conversation_id)


def test_assistant_generation_uses_isolated_chronological_conversation_context(
    client,
    monkeypatch,
):
    captured = []

    async def generate(**kwargs):
        captured.append(kwargs)
        return f"Reply for: {kwargs['prompt']}"

    monkeypatch.setattr(assistant_routes, "generate_marketing_content", generate)
    first_a = client.post(
        "/api/assistant/generate",
        json=assistant_payload(prompt="First request in A"),
    )
    first_b = client.post(
        "/api/assistant/generate",
        json=assistant_payload(prompt="Private request in B"),
    )
    conversation_a = first_a.json()["conversation_id"]
    conversation_b = first_b.json()["conversation_id"]
    second_a = client.post(
        "/api/assistant/generate",
        json=assistant_payload(
            conversation_id=conversation_a,
            prompt="Second request in A",
        ),
    )
    final_prompt = "Third request in A"
    final_a = client.post(
        "/api/assistant/generate",
        json=assistant_payload(
            conversation_id=conversation_a,
            prompt=final_prompt,
        ),
    )

    assert first_a.status_code == first_b.status_code == 201
    assert second_a.status_code == final_a.status_code == 201
    assert captured[0]["conversation_history"] == []
    assert captured[1]["conversation_history"] == []
    assert captured[2]["conversation_history"] == [
        {"role": "user", "content": "First request in A"},
        {"role": "assistant", "content": "Reply for: First request in A"},
    ]
    assert captured[3]["conversation_history"] == [
        {"role": "user", "content": "First request in A"},
        {"role": "assistant", "content": "Reply for: First request in A"},
        {"role": "user", "content": "Second request in A"},
        {"role": "assistant", "content": "Reply for: Second request in A"},
    ]
    assert captured[3]["prompt"] == final_prompt
    assert all(
        message["content"] != "Private request in B"
        for message in captured[3]["conversation_history"]
    )

    history_a = client.get(f"/api/assistant/conversations/{conversation_a}").json()
    assert [message["role"] for message in history_a] == [
        "user", "assistant", "user", "assistant", "user", "assistant",
    ]
    assert sum(message["content"] == final_prompt for message in history_a) == 1
    delete_assistant_conversation(client, conversation_a)
    delete_assistant_conversation(client, conversation_b)


def test_malformed_conversation_context_does_not_store_new_user_message(
    client,
    monkeypatch,
):
    title = f"Malformed history {uuid4().hex}"

    async def generate(**_kwargs):
        return "Initial draft."

    monkeypatch.setattr(assistant_routes, "generate_marketing_content", generate)
    missing_thread = client.post(
        "/api/assistant/generate",
        json=assistant_payload(
            conversation_id=str(uuid4()),
            prompt="Unknown conversation",
        ),
    )
    assert missing_thread.status_code == 404

    created = client.post(
        "/api/assistant/generate",
        json=assistant_payload(prompt=title),
    )
    assert created.status_code == 201, created.text
    conversation_id = created.json()["conversation_id"]
    assistant_id = created.json()["assistant_message"]["id"]
    malformed = client.patch(
        f"/api/conversations/{assistant_id}",
        json={"role": "system"},
    )
    assert malformed.status_code == 200

    rejected = client.post(
        "/api/assistant/generate",
        json=assistant_payload(
            conversation_id=conversation_id,
            prompt="This must not be persisted",
        ),
    )
    assert rejected.status_code == 409
    assert "malformed message" in rejected.json()["detail"]
    saved_messages = client.get(
        "/api/conversations",
        params={"search": title},
    ).json()
    assert len([message for message in saved_messages if message["title"] == title]) == 2

    restored = client.patch(
        f"/api/conversations/{assistant_id}",
        json={"role": "assistant"},
    )
    assert restored.status_code == 200
    delete_assistant_conversation(client, conversation_id)


def test_assistant_conversation_history_pagination_and_search(client, monkeypatch):
    marker = f"history-{uuid4().hex}"
    content_needle = f"Orchid-{uuid4().hex}"

    async def generate(**kwargs):
        if kwargs["prompt"] == f"{marker} Beta strategy brief":
            return f"{content_needle} content search result."
        return f"Draft for {kwargs['prompt']}."

    monkeypatch.setattr(assistant_routes, "generate_marketing_content", generate)
    conversation_ids = []
    for prompt in (
        f"{marker} Alpha strategy brief",
        f"{marker} Beta strategy brief",
        f"{marker} Gamma strategy brief",
    ):
        response = client.post(
            "/api/assistant/generate",
            json=assistant_payload(prompt=prompt),
        )
        assert response.status_code == 201, response.text
        conversation_ids.append(response.json()["conversation_id"])

    first_page = client.get(
        "/api/assistant/conversations",
        params={"search": marker, "limit": 2, "offset": 0},
    )
    assert first_page.status_code == 200
    first_page_data = first_page.json()
    assert [item["title"] for item in first_page_data["items"]] == [
        f"{marker} Gamma strategy brief",
        f"{marker} Beta strategy brief",
    ]
    assert first_page_data["has_more"] is True
    assert first_page_data["limit"] == 2
    assert first_page_data["offset"] == 0

    final_page = client.get(
        "/api/assistant/conversations",
        params={"search": marker, "limit": 2, "offset": 2},
    ).json()
    assert [item["title"] for item in final_page["items"]] == [
        f"{marker} Alpha strategy brief",
    ]
    assert final_page["has_more"] is False

    title_match = client.get(
        "/api/assistant/conversations",
        params={"search": f"{marker} Alpha"},
    ).json()
    assert [item["title"] for item in title_match["items"]] == [
        f"{marker} Alpha strategy brief",
    ]

    message_match = client.get(
        "/api/assistant/conversations",
        params={"search": content_needle},
    ).json()
    assert [item["title"] for item in message_match["items"]] == [
        f"{marker} Beta strategy brief",
    ]

    combined_filter = client.get(
        "/api/assistant/conversations",
        params={"search": marker, "limit": 1, "offset": 1},
    ).json()
    assert [item["title"] for item in combined_filter["items"]] == [
        f"{marker} Beta strategy brief",
    ]
    assert combined_filter["has_more"] is True

    invalid_limit = client.get(
        "/api/assistant/conversations",
        params={"limit": 0},
    )
    assert invalid_limit.status_code == 422
    for conversation_id in conversation_ids:
        delete_assistant_conversation(client, conversation_id)


def test_assistant_regeneration_uses_saved_generation_context(client, monkeypatch):
    captured = []

    async def generate(**_kwargs):
        captured.append(_kwargs)
        return "Fresh copy generated from the original brief."

    monkeypatch.setattr(assistant_routes, "generate_marketing_content", generate)
    first = client.post("/api/assistant/generate", json=assistant_payload())
    assert first.status_code == 201, first.text
    conversation_id = first.json()["conversation_id"]

    regenerated = client.post(f"/api/assistant/conversations/{conversation_id}/regenerate")
    assert regenerated.status_code == 200, regenerated.text
    result = regenerated.json()
    assert result["assistant_message"]["content"] == "Fresh copy generated from the original brief."
    assert result["assistant_message"]["is_ai_generated"] is True
    assert captured[0]["conversation_history"] == []
    assert captured[1]["conversation_history"] == []
    history = client.get(f"/api/assistant/conversations/{conversation_id}").json()
    assert [message["role"] for message in history] == ["user", "assistant", "assistant"]
    delete_assistant_conversation(client, conversation_id)


def test_regeneration_uses_prior_turns_without_duplicating_latest_user_message(
    client,
    monkeypatch,
):
    captured = []

    async def generate(**kwargs):
        captured.append(kwargs)
        return f"Draft for: {kwargs['prompt']}"

    monkeypatch.setattr(assistant_routes, "generate_marketing_content", generate)
    initial = client.post(
        "/api/assistant/generate",
        json=assistant_payload(prompt="Original request"),
    )
    conversation_id = initial.json()["conversation_id"]
    follow_up_prompt = "Revise the original to be warmer"
    follow_up = client.post(
        "/api/assistant/generate",
        json=assistant_payload(
            conversation_id=conversation_id,
            prompt=follow_up_prompt,
        ),
    )
    assert follow_up.status_code == 201, follow_up.text

    regenerated = client.post(
        f"/api/assistant/conversations/{conversation_id}/regenerate",
    )
    assert regenerated.status_code == 200, regenerated.text
    assert captured[2]["prompt"] == follow_up_prompt
    assert captured[2]["conversation_history"] == [
        {"role": "user", "content": "Original request"},
        {"role": "assistant", "content": "Draft for: Original request"},
    ]

    history = client.get(f"/api/assistant/conversations/{conversation_id}").json()
    assert [message["role"] for message in history] == [
        "user", "assistant", "user", "assistant", "assistant",
    ]
    assert sum(message["content"] == follow_up_prompt for message in history) == 1
    delete_assistant_conversation(client, conversation_id)


def test_assistant_response_reports_selected_model(client, monkeypatch):
    async def generate(**_kwargs):
        return groq.GeneratedText("Generated content.", "openai/gpt-oss-20b")

    monkeypatch.setattr(assistant_routes, "generate_marketing_content", generate)
    response = client.post("/api/assistant/generate", json=assistant_payload())
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["model"] == "openai/gpt-oss-20b"
    delete_assistant_conversation(client, result["conversation_id"])


def test_social_caption_generation_accepts_tiktok_platform(client, monkeypatch):
    captured = []

    async def generate(**kwargs):
        captured.append(kwargs)
        return "A fresh idea for your next short video."

    monkeypatch.setattr(assistant_routes, "generate_marketing_content", generate)
    response = client.post(
        "/api/assistant/generate",
        json=assistant_payload(platform="TikTok", task="social_caption"),
    )

    assert response.status_code == 201, response.text
    result = response.json()
    assert result["assistant_message"]["content"] == (
        "A fresh idea for your next short video."
    )
    assert captured[0]["task"] == "social_caption"
    assert captured[0]["platform"] == "TikTok"
    delete_assistant_conversation(client, result["conversation_id"])


@pytest.mark.parametrize(
    "payload",
    [
        {"prompt": "   ", "task": "social_caption"},
        {"prompt": "caption", "task": "not_a_task"},
        {"prompt": "caption", "task": "social_caption", "tone": "not_a_tone"},
        {"prompt": "caption", "task": "social_caption", "unexpected": True},
    ],
)
def test_assistant_rejects_invalid_generation_inputs(client, payload):
    response = client.post("/api/assistant/generate", json=payload)
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("exception", "expected_status", "expected_message"),
    [
        (GroqUnavailableError("Groq API is not reachable."), 503, "not reachable"),
        (GroqTimeoutError("Groq generation timed out."), 504, "timed out"),
        (GroqResponseError("Groq returned empty content."), 502, "empty content"),
    ],
)
def test_assistant_generation_failures_are_reported_and_prompt_is_persisted(
    client,
    monkeypatch,
    exception,
    expected_status,
    expected_message,
):
    async def fail(**_kwargs):
        raise exception

    monkeypatch.setattr(assistant_routes, "generate_marketing_content", fail)
    response = client.post("/api/assistant/generate", json=assistant_payload())
    assert response.status_code == expected_status
    assert expected_message in response.json()["detail"]
    conversation_id = response.headers["X-Conversation-ID"]
    history = client.get(f"/api/assistant/conversations/{conversation_id}")
    assert history.status_code == 200
    assert [message["role"] for message in history.json()] == ["user"]
    assert all(not message["is_ai_generated"] for message in history.json())
    delete_assistant_conversation(client, conversation_id)


def test_marketing_content_uses_groq_and_context_without_invented_claims(monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {
                "content": "Meet your next growth milestone with thoughtful consulting. #SmallBusiness",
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
    from app.services.groq import generate_marketing_content

    result = asyncio.run(generate_marketing_content(
        task="social_caption",
        prompt="Introduce our consulting service",
        business_type="Business consulting",
        product="Growth consultation",
        product_details="45-minute introductory consultation",
        target_audience="Small business owners",
        platform="Instagram",
        tone="Friendly",
        objective="Encourage inquiries",
    ))
    prompt = captured["payload"]["messages"][1]["content"]
    assert captured["path"] == "/chat/completions"
    assert captured["payload"]["stream"] is False
    assert "Business consulting" in prompt
    assert "Growth consultation" in prompt
    assert "Small business owners" in prompt
    assert "Instagram" in prompt
    assert result.startswith("Meet your next growth milestone")


def test_marketing_content_bounds_prior_context_and_keeps_latest_prompt(monkeypatch):
    captured = {}
    history = [
        {
            "role": "user" if index % 2 == 0 else "assistant",
            "content": f"turn-{index:02}:" + ("x" * (3000 - len(f"turn-{index:02}:"))),
        }
        for index in range(MAX_ASSISTANT_HISTORY_MESSAGES)
    ]

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "Context-aware draft."}}]}

    class FakeAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, _path, json):
            captured.setdefault("requests", []).append(json["messages"])
            return FakeResponse()

    monkeypatch.setattr(
        groq.httpx,
        "AsyncClient",
        lambda **_kwargs: FakeAsyncClient(),
    )
    from app.services.groq import generate_marketing_content

    latest_prompt = "latest-request-sentinel"
    def generate(history):
        return asyncio.run(generate_marketing_content(
            task="social_caption",
            prompt=latest_prompt,
            business_type=None,
            product=None,
            product_details=None,
            target_audience=None,
            platform="Instagram",
            tone="Friendly",
            objective=None,
            conversation_history=history,
        ))

    result = generate(history)
    messages = captured["requests"][0]
    sent_history = messages[1:-1]
    assert result == "Context-aware draft."
    assert len(sent_history) <= MAX_ASSISTANT_HISTORY_MESSAGES
    assert sum(len(message["content"]) for message in sent_history) <= MAX_ASSISTANT_HISTORY_CHARS
    assert sent_history == history[-8:]
    assert messages[-1]["role"] == "user"
    assert messages[-1]["content"].endswith(f"Latest user request: {latest_prompt}")
    assert sum(message["content"].count(latest_prompt) for message in messages) == 1

    longer_history = [
        {
            "role": "user" if index % 2 == 0 else "assistant",
            "content": f"short turn {index:02}",
        }
        for index in range(MAX_ASSISTANT_HISTORY_MESSAGES + 5)
    ]
    generate(longer_history)
    message_limited_request = captured["requests"][1]
    assert message_limited_request[1:-1] == longer_history[-MAX_ASSISTANT_HISTORY_MESSAGES:]


@pytest.mark.parametrize(
    ("history", "latest_prompt", "target_audience", "tone"),
    [
        (
            [
                {"role": "user", "content": "Create a FreshBite launch campaign."},
                {"role": "assistant", "content": "FreshBite offers healthy food delivery."},
                {
                    "role": "user",
                    "content": (
                        "Make this campaign more attractive to college students "
                        "with a budget-friendly approach."
                    ),
                },
                {
                    "role": "assistant",
                    "content": (
                        "Focus on affordable meals and campus marketing for "
                        "college students."
                    ),
                },
            ],
            "Give me 5 new Instagram headlines for this campaign.",
            "College students and working professionals",
            "Friendly",
        ),
        (
            [
                {"role": "user", "content": "Create a FreshBite launch campaign."},
                {"role": "assistant", "content": "FreshBite offers healthy food delivery."},
                {
                    "role": "user",
                    "content": (
                        "Make this campaign more attractive to college students "
                        "with a budget-friendly approach."
                    ),
                },
                {
                    "role": "assistant",
                    "content": (
                        "Focus on affordable meals and campus marketing for "
                        "college students."
                    ),
                },
            ],
            "Create a 7-day Instagram content calendar for this campaign.",
            "College students and working professionals",
            "Friendly",
        ),
        (
            [
                {
                    "role": "user",
                    "content": "Refine the audience to college students.",
                },
                {
                    "role": "assistant",
                    "content": "The campaign will focus on college students.",
                },
                {
                    "role": "user",
                    "content": (
                        "Change the target audience to working professionals."
                    ),
                },
                {
                    "role": "assistant",
                    "content": "The campaign will now focus on working professionals.",
                },
            ],
            "Give me five new headlines.",
            "College students and working professionals",
            "Friendly",
        ),
        (
            [
                {
                    "role": "user",
                    "content": "Keep the tone playful in later campaign content.",
                },
                {
                    "role": "assistant",
                    "content": "I will use a playful tone.",
                },
            ],
            "Write another short launch caption.",
            "College students and working professionals",
            "Friendly",
        ),
        (
            [],
            "Create the first launch caption.",
            "College students and working professionals",
            "Friendly",
        ),
    ],
    ids=[
        "headlines-keep-audience-refinement",
        "calendar-keeps-audience-refinement",
        "latest-audience-change-wins",
        "tone-refinement-persists",
        "empty-history-uses-defaults",
    ],
)
def test_marketing_content_prioritizes_persistent_conversation_refinements(
    monkeypatch,
    history,
    latest_prompt,
    target_audience,
    tone,
):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "Context-aware draft."}}]}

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
    from app.services.groq import generate_marketing_content

    result = asyncio.run(generate_marketing_content(
        task="social_caption",
        prompt=latest_prompt,
        business_type="FreshBite",
        product="Healthy food delivery",
        product_details=None,
        target_audience=target_audience,
        platform="Instagram",
        tone=tone,
        objective="Increase awareness",
        conversation_history=history,
    ))

    messages = captured["payload"]["messages"]
    system_prompt = messages[0]["content"].casefold()
    latest_user_message = messages[-1]["content"]
    assert result == "Context-aware draft."
    assert captured["path"] == "/chat/completions"
    assert messages[1:-1] == history
    assert [message["role"] for message in messages] == [
        "system",
        *[message["role"] for message in history],
        "user",
    ]
    assert "latest explicit user refinement overrides earlier refinements" in system_prompt
    assert "earlier refinements override original structured campaign defaults" in system_prompt
    assert "does not reset those preferences" in system_prompt
    assert f"Target audience default: {target_audience}" in latest_user_message
    assert f"Latest user request: {latest_prompt}" in latest_user_message


def test_regeneration_keeps_prior_audience_refinement_in_context(client, monkeypatch):
    captured = []

    async def generate(**kwargs):
        captured.append(kwargs)
        return f"Draft for: {kwargs['prompt']}"

    monkeypatch.setattr(assistant_routes, "generate_marketing_content", generate)
    original_audience = "College students and working professionals"
    initial = client.post(
        "/api/assistant/generate",
        json=assistant_payload(
            prompt="Create a FreshBite campaign.",
            target_audience=original_audience,
        ),
    )
    conversation_id = initial.json()["conversation_id"]
    refinement = "Focus on college students with budget-friendly meals."
    follow_up = client.post(
        "/api/assistant/generate",
        json=assistant_payload(
            conversation_id=conversation_id,
            prompt=refinement,
            target_audience=original_audience,
        ),
    )
    assert follow_up.status_code == 201, follow_up.text

    latest_prompt = "Give me five new headlines."
    headlines = client.post(
        "/api/assistant/generate",
        json=assistant_payload(
            conversation_id=conversation_id,
            prompt=latest_prompt,
            target_audience=original_audience,
        ),
    )
    assert headlines.status_code == 201, headlines.text
    regenerated = client.post(
        f"/api/assistant/conversations/{conversation_id}/regenerate",
    )
    assert regenerated.status_code == 200, regenerated.text

    assert captured[3]["prompt"] == latest_prompt
    assert captured[3]["target_audience"] == original_audience
    assert captured[3]["conversation_history"] == captured[2]["conversation_history"]
    assert any(
        message == {"role": "user", "content": refinement}
        for message in captured[3]["conversation_history"]
    )
    delete_assistant_conversation(client, conversation_id)
@pytest.mark.parametrize(
    ("verified_details", "generated_content", "expected_error"),
    [
        ("No refunds.", "We offer refunds.", "contradicted verified business details"),
        ("No refunds.", "No refunds.", None),
        (
            "Refunds are available within 30 days.",
            "Refunds are available within 30 days.",
            None,
        ),
        (
            "Refunds are available within 30 days.",
            "We do not offer refunds.",
            "contradicted verified business details",
        ),
        (
            "Refund policy details are not specified.",
            "We offer refunds.",
            "unsupported business policy",
        ),
        ("", "We offer a refund.", "unsupported business policy"),
        ("", "We accept returns within 30 days.", "unsupported business policy"),
        ("", "A one-year warranty is included.", "unsupported business policy"),
        ("", "Shipping is included.", "unsupported business policy"),
        ("", "We offer delivery.", "unsupported business policy"),
        ("", "Shipping arrives by Friday.", "unsupported business policy"),
        ("", "Returns must be unused.", "unsupported business policy"),
        ("", "Refunds are not guaranteed.", "unsupported business policy"),
        ("", "Only 4 spots left.", "unsupported stock"),
        ("", "We deliver within 2 days.", "unsupported business policy"),
        ("", "A money-back guarantee is available.", "unsupported business policy"),
        ("Verified price: $500.", "Verified price: $500.", None),
        (
            "Verified price: $500.",
            "The price is $600.",
            "amount or percentage",
        ),
        ("No discounts.", "We offer a discount.", "contradicted verified business details"),
        (
            "A 10% discount is available.",
            "A 10% discount is available.",
            None,
        ),
        ("No returns.", "No returns.", None),
        (
            "Returns are accepted within 14 days.",
            "We accept returns within 14 days.",
            None,
        ),
        (
            "No warranty is included.",
            "A warranty is included.",
            "contradicted verified business details",
        ),
        (
            "A warranty is included.",
            "No warranty is included.",
            "contradicted verified business details",
        ),
        ("The service is guaranteed.", "The service is guaranteed.", None),
        ("No shipping.", "Shipping is available.", "contradicted verified business details"),
        ("We deliver locally.", "We do not deliver.", "contradicted verified business details"),
        (
            "The product is out of stock.",
            "The product is available.",
            "contradicted verified business details",
        ),
        (
            "Terms and conditions apply.",
            "Terms and conditions apply.",
            None,
        ),
        (
            "No cancellations are accepted.",
            "Cancellations are accepted.",
            "contradicted verified business details",
        ),
    ],
)
def test_marketing_claim_validation_requires_support_and_rejects_contradictions(
    verified_details,
    generated_content,
    expected_error,
):
    if expected_error is None:
        _validate_marketing_claims(generated_content, verified_details)
    else:
        with pytest.raises(GroqResponseError, match=expected_error):
            _validate_marketing_claims(generated_content, verified_details)


@pytest.mark.parametrize(
    "generated_content",
    [
        "Discuss delivery options during the next campaign.",
        "Our delivery experience makes every visit feel special.",
        "Return to your best self with a fresh start.",
        "A guaranteed brighter day starts with a little movement.",
        "No guarantees, just good vibes and great service.",
        "No return to the status quo required.",
        "We offer delivery options for our next campaign.",
        "We provide shipping tips for a smoother customer experience.",
        "Ask us about our policies and customer experience.",
        "Our warranty story inspires confidence.",
        "Refund ideas for a more confident buying experience.",
    ],
)
def test_neutral_policy_mentions_are_not_treated_as_business_claims(
    generated_content,
):
    _validate_marketing_claims(generated_content, "")


def test_marketing_content_removes_unsupported_policy_sentence(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {
                "content": (
                    "Explore our beginner classes this spring. "
                    "Free delivery within 24 hours. "
                    "Ask us which class is right for you."
                ),
            }}]}

    class FakeAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return FakeResponse()

    monkeypatch.setattr(groq.httpx, "AsyncClient", lambda **_kwargs: FakeAsyncClient())
    from app.services.groq import generate_marketing_content

    result = asyncio.run(generate_marketing_content(
        task="social_caption",
        prompt="Write a caption",
        business_type=None,
        product=None,
        product_details=None,
        target_audience=None,
        platform="Instagram",
        tone="Friendly",
        objective=None,
    ))
    assert result == (
        "Explore our beginner classes this spring. "
        "Ask us which class is right for you."
    )


@pytest.mark.parametrize(
    ("content_length", "should_succeed"),
    [
        (MAX_CONVERSATION_CONTENT_LENGTH - 1, True),
        (MAX_CONVERSATION_CONTENT_LENGTH, True),
        (MAX_CONVERSATION_CONTENT_LENGTH + 1, False),
    ],
)
def test_marketing_content_enforces_shared_character_limit(
    monkeypatch,
    content_length,
    should_succeed,
):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "x" * content_length}}]}

    class FakeAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return FakeResponse()

    monkeypatch.setattr(groq.httpx, "AsyncClient", lambda **_kwargs: FakeAsyncClient())
    from app.services.groq import generate_marketing_content

    def generate():
        return asyncio.run(generate_marketing_content(
            task="social_caption",
            prompt="Write a caption",
            business_type=None,
            product=None,
            product_details=None,
            target_audience=None,
            platform="Instagram",
            tone="Friendly",
            objective=None,
        ))

    if should_succeed:
        assert len(generate()) == content_length
    else:
        with pytest.raises(
            GroqResponseError,
            match="exceeded the 12,000-character limit",
        ):
            generate()


@pytest.mark.parametrize(
    ("content_length", "expected_status"),
    [
        (MAX_CONVERSATION_CONTENT_LENGTH - 1, 200),
        (MAX_CONVERSATION_CONTENT_LENGTH, 200),
        (MAX_CONVERSATION_CONTENT_LENGTH + 1, 422),
    ],
)
def test_conversation_edit_enforces_shared_character_limit(
    client,
    content_length,
    expected_status,
):
    created = client.post("/api/conversations", json={
        "title": "Character limit test",
        "role": "assistant",
        "content": "Initial draft",
    })
    assert created.status_code == 201, created.text
    record_id = created.json()["id"]
    try:
        response = client.patch(
            f"/api/conversations/{record_id}",
            json={"content": "x" * content_length},
        )
        assert response.status_code == expected_status, response.text
        if expected_status == 200:
            assert len(response.json()["content"]) == content_length
    finally:
        assert client.delete(f"/api/conversations/{record_id}").status_code == 204


def test_marketing_content_rejects_unsupported_price_and_invalid_groq_response(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {
                "content": "Get 30% off your next purchase for just ₹500!",
            }}]}

    class FakeAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return FakeResponse()

    monkeypatch.setattr(groq.httpx, "AsyncClient", lambda **_kwargs: FakeAsyncClient())
    from app.services.groq import generate_marketing_content

    with pytest.raises(GroqResponseError, match="unsupported price"):
        asyncio.run(generate_marketing_content(
            task="promotional_content",
            prompt="Introduce our product",
            business_type=None,
            product="Growth package",
            product_details="Verified features include adjustable appointment times.",
            target_audience=None,
            platform="Instagram",
            tone="Persuasive",
            objective=None,
        ))

    class DifferentAmountResponse(FakeResponse):
        def json(self):
            return {"choices": [{"message": {
                "content": "The verified package is priced at ₹600.",
            }}]}

    class DifferentAmountClient(FakeAsyncClient):
        async def post(self, *_args, **_kwargs):
            return DifferentAmountResponse()

    monkeypatch.setattr(groq.httpx, "AsyncClient", lambda **_kwargs: DifferentAmountClient())
    with pytest.raises(GroqResponseError, match="amount or percentage"):
        asyncio.run(generate_marketing_content(
            task="product_description",
            prompt="Describe the verified package",
            business_type=None,
            product="Growth package",
            product_details="Verified price: ₹500",
            target_audience=None,
            platform="Website",
            tone="Professional",
            objective=None,
        ))

    class InvalidAsyncClient(FakeAsyncClient):
        async def post(self, *_args, **_kwargs):
            raise httpx.ReadTimeout("Groq timed out")

    monkeypatch.setattr(groq.httpx, "AsyncClient", lambda **_kwargs: InvalidAsyncClient())
    with pytest.raises(GroqTimeoutError):
        asyncio.run(generate_marketing_content(
            task="social_caption",
            prompt="Write a caption",
            business_type=None,
            product=None,
            product_details=None,
            target_audience=None,
            platform="Instagram",
            tone="Friendly",
            objective=None,
        ))

    class EmptyResponse(FakeResponse):
        def json(self):
            return {"choices": [{"message": {"content": "   "}}]}

    class EmptyAsyncClient(FakeAsyncClient):
        async def post(self, *_args, **_kwargs):
            return EmptyResponse()

    monkeypatch.setattr(groq.httpx, "AsyncClient", lambda **_kwargs: EmptyAsyncClient())
    with pytest.raises(GroqResponseError, match="empty content"):
        asyncio.run(generate_marketing_content(
            task="social_caption",
            prompt="Write a caption",
            business_type=None,
            product=None,
            product_details=None,
            target_audience=None,
            platform="Instagram",
            tone="Friendly",
            objective=None,
        ))
