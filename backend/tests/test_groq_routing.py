import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app.services import groq
from app.services.groq import (
    GroqAuthenticationError,
    GroqResponseError,
    GroqTimeoutError,
    GroqUnavailableError,
)


class FakeResponse:
    def __init__(
        self,
        content: str = "Generated remotely.",
        status_code: int = 200,
        payload: dict | None = None,
    ):
        self.status_code = status_code
        self.payload = (
            payload
            if payload is not None
            else {"choices": [{"message": {"content": content}}]}
        )

    def raise_for_status(self):
        if self.status_code >= 400:
            request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
            response = httpx.Response(
                self.status_code,
                json={"error": {"message": "provider error"}},
                request=request,
            )
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}",
                request=request,
                response=response,
            )

    def json(self):
        return self.payload


class FakeAsyncClient:
    def __init__(self, *, post=None, get=None):
        self._post = post
        self._get = get

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def post(self, path, json):
        return await self._post(path, json)

    async def get(self, path):
        return await self._get(path)


def configure_groq(monkeypatch, *, api_key="test-groq-key"):
    monkeypatch.setattr(groq, "settings", SimpleNamespace(
        groq_api_key=api_key,
        groq_model="openai/gpt-oss-20b",
        groq_timeout_seconds=45,
    ))
    monkeypatch.setattr(groq, "_generation_lock", asyncio.Lock())


def install_client(monkeypatch, *, post=None, get=None):
    client_options = []

    def make_client(**kwargs):
        client_options.append(kwargs)
        return FakeAsyncClient(post=post, get=get)

    monkeypatch.setattr(groq.httpx, "AsyncClient", make_client)
    return client_options


def test_groq_chat_completion_uses_bearer_auth_and_openai_response(monkeypatch):
    configure_groq(monkeypatch)
    captured = []

    async def post(path, payload):
        captured.append((path, payload))
        return FakeResponse()

    options = install_client(monkeypatch, post=post)
    result = asyncio.run(groq._generate_chat_completion([
        {"role": "user", "content": "Write a draft"},
    ]))

    assert result == "Generated remotely."
    assert result.model == "openai/gpt-oss-20b"
    assert captured[0][0] == "/chat/completions"
    assert captured[0][1] == {
        "model": "openai/gpt-oss-20b",
        "stream": False,
        "messages": [{"role": "user", "content": "Write a draft"}],
    }
    assert options[0]["base_url"] == "https://api.groq.com/openai/v1"
    assert options[0]["headers"] == {"Authorization": "Bearer test-groq-key"}
    assert options[0]["timeout"] == 45


def test_campaign_generation_requests_json_object_mode(monkeypatch):
    configure_groq(monkeypatch)
    captured = []

    async def post(path, payload):
        captured.append(payload)
        return FakeResponse(content='{"headlines":["A"],"marketing_copy":"B"}')

    install_client(monkeypatch, post=post)
    asyncio.run(groq._generate_chat_completion(
        [{"role": "user", "content": "Create structured copy"}],
        "json",
    ))

    assert captured[0]["response_format"] == {"type": "json_object"}


def test_groq_authentication_failure_is_explicit_and_does_not_log_secrets(
    monkeypatch,
    caplog,
):
    configure_groq(monkeypatch)

    async def post(_path, _payload):
        return FakeResponse(status_code=401)

    install_client(monkeypatch, post=post)
    with pytest.raises(GroqAuthenticationError, match="authentication failed"):
        asyncio.run(groq._generate_chat_completion([
            {"role": "user", "content": "confidential customer brief"},
        ]))

    assert "test-groq-key" not in caplog.text
    assert "confidential customer brief" not in caplog.text


def test_missing_api_key_fails_without_making_a_request(monkeypatch):
    configure_groq(monkeypatch, api_key="")
    install_client(monkeypatch)

    with pytest.raises(GroqUnavailableError, match="GROQ_API_KEY"):
        asyncio.run(groq._generate_chat_completion([
            {"role": "user", "content": "Write a draft"},
        ]))


def test_groq_timeout_and_connection_failures_are_classified(monkeypatch, caplog):
    configure_groq(monkeypatch)

    async def timeout(_path, _payload):
        raise httpx.ReadTimeout("request timed out")

    install_client(monkeypatch, post=timeout)
    with pytest.raises(GroqTimeoutError):
        asyncio.run(groq._generate_chat_completion([
            {"role": "user", "content": "Write a draft"},
        ]))
    assert "category=timeout" in caplog.text

    async def unavailable(_path, _payload):
        raise httpx.ConnectError("connection refused")

    install_client(monkeypatch, post=unavailable)
    with pytest.raises(GroqUnavailableError):
        asyncio.run(groq._generate_chat_completion([
            {"role": "user", "content": "Write a draft"},
        ]))
    assert "category=connection" in caplog.text


@pytest.mark.parametrize(
    ("status_code", "expected_error"),
    [(400, GroqResponseError), (429, GroqUnavailableError), (500, GroqResponseError)],
)
def test_groq_http_errors_are_classified_without_logging_provider_body(
    monkeypatch,
    caplog,
    status_code,
    expected_error,
):
    configure_groq(monkeypatch)

    async def post(_path, _payload):
        return FakeResponse(status_code=status_code)

    install_client(monkeypatch, post=post)
    with pytest.raises(expected_error):
        asyncio.run(groq._generate_chat_completion([
            {"role": "user", "content": "private prompt content"},
        ]))

    assert f"status={status_code}" in caplog.text
    assert "provider error" not in caplog.text
    assert "private prompt content" not in caplog.text


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"choices": []},
        {"choices": [{"message": {"content": ""}}]},
        {"choices": [{"message": {"content": None}}]},
    ],
)
def test_malformed_and_empty_groq_responses_are_rejected(monkeypatch, payload):
    configure_groq(monkeypatch)

    async def post(_path, _payload):
        return FakeResponse(payload=payload)

    install_client(monkeypatch, post=post)
    with pytest.raises(GroqResponseError):
        asyncio.run(groq._generate_chat_completion([
            {"role": "user", "content": "Write a draft"},
        ]))


def test_invalid_response_json_is_reported(monkeypatch):
    configure_groq(monkeypatch)

    class InvalidJSONResponse(FakeResponse):
        def json(self):
            raise ValueError("invalid json")

    async def post(_path, _payload):
        return InvalidJSONResponse()

    install_client(monkeypatch, post=post)
    with pytest.raises(GroqResponseError, match="invalid response"):
        asyncio.run(groq._generate_chat_completion([
            {"role": "user", "content": "Write a draft"},
        ]))


def test_generation_requests_remain_serialized(monkeypatch):
    configure_groq(monkeypatch)
    active_requests = 0
    maximum_active_requests = 0

    async def post(_path, _payload):
        nonlocal active_requests, maximum_active_requests
        active_requests += 1
        maximum_active_requests = max(maximum_active_requests, active_requests)
        await asyncio.sleep(0.01)
        active_requests -= 1
        return FakeResponse()

    install_client(monkeypatch, post=post)

    async def generate_concurrently():
        return await asyncio.gather(*[
            groq._generate_chat_completion([
                {"role": "user", "content": f"Draft {index}"},
            ])
            for index in range(3)
        ])

    results = asyncio.run(generate_concurrently())
    assert maximum_active_requests == 1
    assert len(results) == 3


def test_groq_status_preserves_legacy_fields_and_reports_model_availability(monkeypatch):
    configure_groq(monkeypatch)

    async def get(path):
        assert path == "/models"
        return FakeResponse(payload={"data": [{"id": "openai/gpt-oss-20b"}]})

    options = install_client(monkeypatch, get=get)
    result = asyncio.run(groq.groq_status())

    assert options[0]["headers"] == {"Authorization": "Bearer test-groq-key"}
    assert result["provider"] == "groq"
    assert result["available"] is True
    assert result["model"] == "openai/gpt-oss-20b"
    assert result["primary_model"] == "openai/gpt-oss-20b"
    assert result["fallback_model"] == ""
    assert result["primary_available"] is True
    assert result["fallback_available"] is False


def test_groq_status_reports_invalid_credentials_without_exposing_key(monkeypatch):
    configure_groq(monkeypatch)

    async def get(_path):
        request = httpx.Request("GET", "https://api.groq.com/openai/v1/models")
        response = httpx.Response(401, request=request)
        raise httpx.HTTPStatusError("unauthorized", request=request, response=response)

    install_client(monkeypatch, get=get)
    result = asyncio.run(groq.groq_status())
    assert result["available"] is False
    assert "authentication failed" in result["message"]
    assert "test-groq-key" not in json.dumps(result)
