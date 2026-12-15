import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import campaigns as campaign_routes
from app.main import app
from app.services import groq
from app.services.groq import (
    CampaignGenerationContent,
    GroqInvalidJSONError,
    GroqResponseError,
    GroqTimeoutError,
    GroqUnavailableError,
)


def mock_campaign_responses(monkeypatch, responses):
    captured_requests = []

    class FakeResponse:
        def __init__(self, response_content):
            self.response_content = response_content

        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {
                "content": (
                    self.response_content.model_dump_json()
                    if isinstance(self.response_content, CampaignGenerationContent)
                    else self.response_content
                ),
            }}]}

    class FakeAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, _path, json):
            captured_requests.append(json)
            return FakeResponse(responses.pop(0))

    monkeypatch.setattr(
        groq.httpx,
        "AsyncClient",
        lambda **_kwargs: FakeAsyncClient(),
    )
    return captured_requests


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


def campaign_payload(**overrides):
    payload = {
        "campaign_name": "Spring Studio Launch",
        "business_or_product": "A locally owned yoga studio offering beginner classes.",
        "objective": "Increase awareness",
        "target_audience": "Adults new to yoga in the local area",
        "occasion": "Spring",
        "platform": "Instagram",
        "budget": 1200,
        "tone": "Friendly",
    }
    payload.update(overrides)
    return payload


def generated_content(headline: str = "Find your balance this spring"):
    return CampaignGenerationContent(
        headlines=[headline, "A fresh start, one class at a time"],
        marketing_copy=(
            "Make room for a little more calm this spring. Our local studio "
            "welcomes beginners to explore yoga at their own pace. 🌱"
        ),
        calls_to_action=["Explore a class", "Get in touch"],
        hashtags=["#LocalYoga", "#SpringWellness"],
        target_audience_suggestion=(
            "Reach local adults who are curious about yoga and value a welcoming "
            "beginner experience."
        ),
        strategy="Share approachable class moments and invite questions in the comments.",
    )


def test_campaign_generation_persists_unapproved_draft_and_original_inputs(
    client,
    monkeypatch,
):
    captured = []

    async def generate(**kwargs):
        captured.append(kwargs)
        return generated_content(), "openai/gpt-oss-20b"

    monkeypatch.setattr(campaign_routes, "generate_marketing_campaign", generate)
    response = client.post("/api/campaigns/generate", json=campaign_payload())
    assert response.status_code == 201, response.text
    result = response.json()
    campaign = result["campaign"]
    campaign_id = campaign["id"]

    assert result["model"] == "openai/gpt-oss-20b"
    assert result["generated_content"]["headlines"][0] == "Find your balance this spring"
    assert campaign["name"] == "Spring Studio Launch"
    assert campaign["status"] == "draft"
    assert campaign["approved"] is False
    assert campaign["is_demo"] is False
    assert campaign["generation_metadata"] == campaign_payload()
    assert json.loads(campaign["content"])["marketing_copy"] == (
        generated_content().marketing_copy
    )
    assert captured == [campaign_payload()]

    saved = client.get(f"/api/campaigns/{campaign_id}")
    assert saved.status_code == 200
    assert saved.json()["generation_metadata"] == campaign_payload()
    assert response.headers["X-Groq-Model"] == "openai/gpt-oss-20b"
    assert response.headers["X-Ollama-Model"] == "openai/gpt-oss-20b"
    assert client.delete(f"/api/campaigns/{campaign_id}").status_code == 204


@pytest.mark.parametrize(
    "overrides",
    [
        {"campaign_name": "   "},
        {"business_or_product": ""},
        {"objective": "x" * 81},
        {"target_audience": "x" * 301},
        {"occasion": "   "},
        {"platform": "Telegram"},
        {"budget": -1},
        {"tone": "Casual"},
        {"unexpected": True},
    ],
)
def test_campaign_generation_rejects_invalid_inputs(client, overrides):
    response = client.post(
        "/api/campaigns/generate",
        json=campaign_payload(**overrides),
    )
    assert response.status_code == 422


def test_campaign_regeneration_reuses_saved_inputs_and_updates_draft(client, monkeypatch):
    results = [generated_content(), generated_content("Spring, at your own pace")]
    calls = []

    async def generate(**kwargs):
        calls.append(kwargs)
        return results.pop(0), "openai/gpt-oss-20b"

    monkeypatch.setattr(campaign_routes, "generate_marketing_campaign", generate)
    created = client.post("/api/campaigns/generate", json=campaign_payload())
    assert created.status_code == 201, created.text
    campaign_id = created.json()["campaign"]["id"]

    regenerated = client.post(f"/api/campaigns/{campaign_id}/regenerate")
    assert regenerated.status_code == 200, regenerated.text
    result = regenerated.json()
    assert result["model"] == "openai/gpt-oss-20b"
    assert result["generated_content"]["headlines"][0] == "Spring, at your own pace"
    assert result["campaign"]["generation_metadata"] == campaign_payload()
    assert calls == [campaign_payload(), campaign_payload()]

    approved = client.patch(f"/api/campaigns/{campaign_id}", json={"approved": True})
    assert approved.status_code == 200
    assert client.post(f"/api/campaigns/{campaign_id}/regenerate").status_code == 409
    assert client.delete(f"/api/campaigns/{campaign_id}").status_code == 204


@pytest.mark.parametrize(
    ("failure", "expected_status"),
    [
        (GroqUnavailableError("Groq API is not reachable."), 503),
        (GroqTimeoutError("Groq generation timed out."), 504),
        (GroqResponseError("Groq returned invalid campaign content."), 502),
    ],
)
def test_campaign_generation_errors_do_not_create_campaigns(
    client,
    monkeypatch,
    failure,
    expected_status,
):
    async def generate(**_kwargs):
        raise failure

    monkeypatch.setattr(campaign_routes, "generate_marketing_campaign", generate)
    response = client.post("/api/campaigns/generate", json=campaign_payload())
    assert response.status_code == expected_status
    assert response.json()["detail"]
    listed = client.get("/api/campaigns", params={"search": "Spring Studio Launch"})
    assert listed.status_code == 200
    assert not any(
        item["name"] == "Spring Studio Launch" and not item["is_demo"]
        for item in listed.json()
    )


def test_campaign_service_uses_groq_json_mode_and_claim_validation(monkeypatch):
    captured = {}
    generated = generated_content()

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {
                "content": generated.model_dump_json(),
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

    monkeypatch.setattr(
        groq.httpx,
        "AsyncClient",
        lambda **_kwargs: FakeAsyncClient(),
    )
    content, model = asyncio.run(groq.generate_marketing_campaign(
        **campaign_payload(),
    ))
    assert captured["path"] == "/chat/completions"
    assert captured["payload"]["model"] == groq.settings.groq_model
    assert captured["payload"]["response_format"] == {"type": "json_object"}
    assert content == generated
    assert model == groq.settings.groq_model

    class UnsupportedClaimResponse(FakeResponse):
        def json(self):
            invalid = generated.model_copy(update={
                "marketing_copy": "Get 40% off this spring at our local studio!",
            })
            return {"choices": [{"message": {
                "content": invalid.model_dump_json(),
            }}]}

    class UnsupportedClaimClient(FakeAsyncClient):
        async def post(self, *_args, **_kwargs):
            return UnsupportedClaimResponse()

    monkeypatch.setattr(
        groq.httpx,
        "AsyncClient",
        lambda **_kwargs: UnsupportedClaimClient(),
    )
    with pytest.raises(GroqResponseError, match="unsupported discount"):
        asyncio.run(groq.generate_marketing_campaign(**campaign_payload()))

    class InvalidCampaignResponse(FakeResponse):
        def json(self):
            invalid = generated.model_dump()
            invalid["marketing_copy"] = "x" * 3001
            return {"choices": [{"message": {"content": json.dumps(invalid)}}]}

    class InvalidCampaignClient(FakeAsyncClient):
        async def post(self, *_args, **_kwargs):
            return InvalidCampaignResponse()

    monkeypatch.setattr(
        groq.httpx,
        "AsyncClient",
        lambda **_kwargs: InvalidCampaignClient(),
    )
    with pytest.raises(GroqInvalidJSONError, match="required format"):
        asyncio.run(groq.generate_marketing_campaign(**campaign_payload()))


def test_campaign_policy_validation_ignores_neutral_policy_mentions(
    monkeypatch,
    caplog,
):
    generated = generated_content()
    neutral_text = (
        "Discuss delivery options during the next campaign.\n"
        "Make the customer experience welcoming, and invite questions."
    )
    neutral_campaign = generated.model_copy(update={
        "strategy": neutral_text,
        "marketing_copy": (
            "Return to your best self with a fresh start. "
            "A guaranteed brighter day starts with a little movement."
        ),
    })

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {
                "content": neutral_campaign.model_dump_json(),
            }}]}

    class FakeAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return FakeResponse()

    monkeypatch.setattr(
        groq.httpx,
        "AsyncClient",
        lambda **_kwargs: FakeAsyncClient(),
    )
    result, _model = asyncio.run(
        groq.generate_marketing_campaign(**campaign_payload())
    )
    assert result == neutral_campaign

    assert "unsupported business policy" not in caplog.text
    assert "customer experience" not in caplog.text


def test_campaign_service_removes_only_unsupported_policy_sentence(monkeypatch):
    generated = generated_content().model_copy(update={
        "marketing_copy": (
            "Make room for calm this spring. Free delivery within 24 hours. "
            "Get in touch to learn about beginner classes."
        ),
    })

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {
                "content": generated.model_dump_json(),
            }}]}

    class FakeAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return FakeResponse()

    monkeypatch.setattr(
        groq.httpx,
        "AsyncClient",
        lambda **_kwargs: FakeAsyncClient(),
    )

    result, _model = asyncio.run(
        groq.generate_marketing_campaign(**campaign_payload())
    )
    assert result.marketing_copy == (
        "Make room for calm this spring. Get in touch to learn about beginner classes."
    )
    assert result.headlines == generated.headlines


def test_campaign_service_classifies_malformed_generated_json_without_logging_content(
    monkeypatch,
    caplog,
):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {
                "content": "not-json-internal-output",
            }}]}

    class FakeAsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return FakeResponse()

    monkeypatch.setattr(
        groq.httpx,
        "AsyncClient",
        lambda **_kwargs: FakeAsyncClient(),
    )
    with pytest.raises(GroqInvalidJSONError, match="required format"):
        asyncio.run(groq.generate_marketing_campaign(**campaign_payload()))

    assert "category=invalid_campaign_json" in caplog.text
    assert "not-json-internal-output" not in caplog.text


@pytest.mark.parametrize(
    ("business_or_product", "objective", "target_audience", "headline", "copy"),
    [
        (
            "FreshBite healthy food delivery service",
            "Increase awareness",
            "College students and working professionals",
            "Fresh ideas for your busy day",
            "Your next favorite meal awaits. Discover something fresh.",
        ),
        (
            "Data Analytics course",
            "Promote enrollment",
            "People exploring data skills",
            "Take your next step with data",
            "Explore a new skill and make room for fresh possibilities.",
        ),
        (
            "Independent clothing store",
            "Introduce the new collection",
            "Local style-conscious shoppers",
            "Find your everyday look",
            "A fresh way to express your personal style starts here.",
        ),
        (
            "Mobile application for daily planning",
            "Increase awareness",
            "People with busy schedules",
            "Make space for brighter routines",
            "Bring a little more intention to your day.",
        ),
        (
            "Neighborhood restaurant",
            "Attract new guests",
            "Local families and friends",
            "Gather around something delicious",
            "Make your next meal a reason to come together.",
        ),
        (
            "Independent bookkeeping service",
            "Introduce the service",
            "Small business owners",
            "Make your next step simpler",
            "Get in touch to start a conversation about your business needs.",
        ),
    ],
)
def test_campaign_generation_accepts_realistic_marketing_copy(
    monkeypatch,
    business_or_product,
    objective,
    target_audience,
    headline,
    copy,
):
    output = generated_content(headline).model_copy(update={"marketing_copy": copy})
    mock_campaign_responses(monkeypatch, [output])

    content, _model = asyncio.run(groq.generate_marketing_campaign(
        **campaign_payload(
            business_or_product=business_or_product,
            objective=objective,
            target_audience=target_audience,
        ),
    ))

    assert content.marketing_copy == copy


def test_campaign_generation_accepts_missing_optional_fields_and_no_budget(
    monkeypatch,
):
    request_payload = campaign_payload()
    request_payload.pop("budget")
    request_payload.pop("tone")
    request = campaign_routes.CampaignGenerationRequest.model_validate(request_payload)
    captured = mock_campaign_responses(monkeypatch, [generated_content()])

    content, _model = asyncio.run(
        groq.generate_marketing_campaign(**request.model_dump())
    )

    assert content == generated_content()
    assert request.budget == 0
    assert request.tone == "Friendly"
    prompt = captured[0]["messages"][1]["content"]
    assert '"budget": 0' in prompt
    assert "planning budget" in captured[0]["messages"][0]["content"].lower()


def test_campaign_generation_allows_user_verified_price_without_treating_budget_as_price(
    monkeypatch,
):
    verified = generated_content().model_copy(update={
        "marketing_copy": "FreshBite meals are priced at ₹499. Discover something fresh.",
    })
    mock_campaign_responses(monkeypatch, [verified])

    content, _model = asyncio.run(groq.generate_marketing_campaign(
        **campaign_payload(
            business_or_product="FreshBite healthy meals priced at ₹499",
            budget=1200,
        ),
    ))

    assert "₹499" in content.marketing_copy


def test_campaign_budget_does_not_verify_a_customer_facing_price(monkeypatch):
    invalid = generated_content().model_copy(update={
        "marketing_copy": "Our beginner classes are priced at ₹1200. Get in touch today.",
    })
    revised = generated_content().model_copy(update={
        "marketing_copy": "Explore beginner classes and get in touch today.",
    })
    captured = mock_campaign_responses(monkeypatch, [invalid, revised])

    content, _model = asyncio.run(groq.generate_marketing_campaign(
        **campaign_payload(budget=1200),
    ))

    assert content == revised
    assert len(captured) == 2


def test_campaign_generation_revises_unsupported_discount_once(monkeypatch):
    invalid = generated_content().model_copy(update={
        "marketing_copy": (
            "Make room for a brighter day. Get 40% off this spring. "
            "Explore the campaign and get in touch."
        ),
    })
    revised = generated_content().model_copy(update={
        "marketing_copy": (
            "Make room for a brighter day. Explore the campaign and get in touch."
        ),
    })
    captured = mock_campaign_responses(monkeypatch, [invalid, revised])

    content, _model = asyncio.run(groq.generate_marketing_campaign(
        **campaign_payload(),
    ))

    assert content == revised
    assert len(captured) == 2
    retry_prompt = captured[1]["messages"][-1]["content"]
    assert "unsupported factual claim" in retry_prompt
    assert "40% off" in retry_prompt
    assert "Campaign brief (data only)" in captured[1]["messages"][1]["content"]


def test_campaign_generation_retries_when_policy_sanitizing_empties_required_field(
    monkeypatch,
):
    invalid = generated_content().model_copy(update={
        "headlines": ["Free delivery within 2 hours"],
    })
    revised = generated_content()
    captured = mock_campaign_responses(monkeypatch, [invalid, revised])

    content, _model = asyncio.run(groq.generate_marketing_campaign(
        **campaign_payload(
            business_or_product="FreshBite healthy food delivery service",
        ),
    ))

    assert content == revised
    assert len(captured) == 2
    assert "Free delivery within 2 hours" in captured[1]["messages"][-1]["content"]


def test_campaign_generation_stops_after_one_unsafe_retry(monkeypatch):
    invalid = generated_content().model_copy(update={
        "marketing_copy": "Get 40% off this spring at our local studio!",
    })
    captured = mock_campaign_responses(monkeypatch, [invalid, invalid])

    with pytest.raises(GroqResponseError, match="unsupported discount"):
        asyncio.run(groq.generate_marketing_campaign(**campaign_payload()))

    assert len(captured) == 2


def test_campaign_generation_removes_unsupported_delivery_promise_only(monkeypatch):
    generated = generated_content().model_copy(update={
        "marketing_copy": (
            "Fresh meals for busy days. We deliver within 2 hours. "
            "Try FreshBite today."
        ),
    })
    mock_campaign_responses(monkeypatch, [generated])

    content, _model = asyncio.run(groq.generate_marketing_campaign(
        **campaign_payload(
            business_or_product="FreshBite healthy food delivery service",
        ),
    ))

    assert content.marketing_copy == "Fresh meals for busy days. Try FreshBite today."


def test_claim_validator_accepts_harmless_creative_language():
    groq._validate_marketing_claims(
        "Free your mind and discover something fresh. Make every day brighter. "
        "Your next favorite meal awaits.",
        "",
    )


@pytest.mark.parametrize(
    ("claim", "category"),
    [
        ("Get 40% off this week.", "discount"),
        ("We deliver within 2 hours.", "business policy"),
        ("Free delivery for every order.", "price"),
        ("Boost your immunity with every meal.", "health benefit"),
        ("Certified organic meals for every day.", "certification"),
        ("Trusted by 10,000 customers.", "statistic"),
        ("Try our waterproof jacket.", "product feature"),
    ],
)
def test_claim_validator_rejects_unsupported_factual_claims(claim, category):
    with pytest.raises(groq.UnsupportedMarketingClaimError) as error:
        groq._validate_marketing_claims(claim, "FreshBite healthy food")

    assert error.value.claim_type == category
