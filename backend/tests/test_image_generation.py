import asyncio
import base64
from types import SimpleNamespace

import httpx
import pytest

from app.services import image_generation
from app.services.image_generation import (
    CloudflareImageAuthenticationError,
    CloudflareImageConfigurationError,
    CloudflareImageFreeAllowanceExceededError,
    CloudflareImageNetworkError,
    CloudflareImageRateLimitError,
    CloudflareImageRequestError,
    CloudflareImageResponseError,
    CloudflareImageTimeoutError,
    generate_campaign_image,
)

_ONE_PIXEL_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/rckAAAAASUVORK5CYII="
)


def configure_cloudflare(
    monkeypatch,
    *,
    account_id="test-account-id",
    api_token="test-cloudflare-token",
    image_model="@cf/black-forest-labs/flux-1-schnell",
    timeout=17,
):
    monkeypatch.setattr(
        image_generation,
        "settings",
        SimpleNamespace(
            cloudflare_account_id=account_id,
            cloudflare_api_token=api_token,
            cloudflare_image_model=image_model,
            cloudflare_image_timeout_seconds=timeout,
        ),
    )


def install_mock_transport(monkeypatch, handler):
    request_options = []
    original_async_client = httpx.AsyncClient

    def make_client(**kwargs):
        request_options.append(kwargs)
        return original_async_client(
            transport=httpx.MockTransport(handler),
            **kwargs,
        )

    monkeypatch.setattr(image_generation.httpx, "AsyncClient", make_client)
    return request_options


def json_response(request, payload, status_code=200):
    return httpx.Response(
        status_code,
        json=payload,
        request=request,
    )


def test_generates_image_with_configured_cloudflare_model_and_bearer_token(
    monkeypatch,
):
    configure_cloudflare(monkeypatch)
    captured = {}

    async def handler(request):
        captured["request"] = request
        return json_response(
            request,
            {
                "success": True,
                "result": {"image": base64.b64encode(_ONE_PIXEL_PNG).decode("ascii")},
            },
        )

    options = install_mock_transport(monkeypatch, handler)
    result = asyncio.run(generate_campaign_image("A bright FreshBite launch poster"))

    assert result.content == _ONE_PIXEL_PNG
    assert result.media_type == "image/png"
    request = captured["request"]
    assert request.method == "POST"
    assert request.url == (
        "https://api.cloudflare.com/client/v4/accounts/test-account-id/"
        "ai/run/@cf/black-forest-labs/flux-1-schnell"
    )
    assert request.headers["authorization"] == "Bearer test-cloudflare-token"
    assert request.read() == b'{"prompt":"A bright FreshBite launch poster"}'
    assert options[0]["timeout"] == 17


@pytest.mark.parametrize(
    ("account_id", "api_token"),
    [
        ("", "test-token"),
        ("test-account", ""),
    ],
)
def test_missing_credentials_fail_without_request(
    monkeypatch,
    account_id,
    api_token,
):
    configure_cloudflare(
        monkeypatch,
        account_id=account_id,
        api_token=api_token,
    )
    install_mock_transport(
        monkeypatch,
        lambda request: pytest.fail("No request should be sent without credentials"),
    )

    with pytest.raises(CloudflareImageConfigurationError):
        asyncio.run(generate_campaign_image("campaign image"))


@pytest.mark.parametrize("status_code", [401, 403])
def test_authentication_failures_are_sanitized(monkeypatch, status_code):
    configure_cloudflare(monkeypatch)

    async def handler(request):
        return json_response(
            request,
            {"success": False, "errors": [{"code": 10000, "message": "secret provider detail"}]},
            status_code,
        )

    install_mock_transport(monkeypatch, handler)
    with pytest.raises(CloudflareImageAuthenticationError) as error:
        asyncio.run(generate_campaign_image("private campaign brief"))

    assert "test-cloudflare-token" not in str(error.value)
    assert "secret provider detail" not in str(error.value)


def test_free_daily_allowance_exhaustion_is_not_upgraded_or_fallen_back_to(
    monkeypatch,
):
    configure_cloudflare(monkeypatch)

    async def handler(request):
        return json_response(
            request,
            {
                "success": False,
                "errors": [
                    {
                        "code": 3036,
                        "message": "You have used up your daily free allocation.",
                    }
                ],
            },
            429,
        )

    install_mock_transport(monkeypatch, handler)
    with pytest.raises(CloudflareImageFreeAllowanceExceededError) as error:
        asyncio.run(generate_campaign_image("campaign image"))

    assert "No paid upgrade or fallback was attempted" in str(error.value)


@pytest.mark.parametrize(
    ("status_code", "errors"),
    [
        (429, [{"code": 3040, "message": "Capacity temporarily exceeded"}]),
        (429, [{"code": 9999, "message": "Rate limit reached"}]),
    ],
)
def test_other_rate_limits_and_capacity_errors_are_reported(
    monkeypatch,
    status_code,
    errors,
):
    configure_cloudflare(monkeypatch)

    async def handler(request):
        return json_response(
            request,
            {"success": False, "errors": errors},
            status_code,
        )

    install_mock_transport(monkeypatch, handler)
    with pytest.raises(CloudflareImageRateLimitError):
        asyncio.run(generate_campaign_image("campaign image"))


@pytest.mark.parametrize(
    ("failure", "expected_error"),
    [
        (httpx.ReadTimeout("sensitive request context"), CloudflareImageTimeoutError),
        (
            httpx.ConnectError("sensitive request context"),
            CloudflareImageNetworkError,
        ),
    ],
)
def test_timeout_and_network_failures_are_sanitized(
    monkeypatch,
    failure,
    expected_error,
):
    configure_cloudflare(monkeypatch)

    async def handler(_request):
        raise failure

    install_mock_transport(monkeypatch, handler)
    with pytest.raises(expected_error) as error:
        asyncio.run(generate_campaign_image("private campaign brief"))

    assert "test-cloudflare-token" not in str(error.value)
    assert "sensitive request context" not in str(error.value)


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"success": True, "result": {"image": ""}}, "image data"),
        ({"success": True, "result": {}}, "image data"),
        ({"success": True, "result": {"image": "not-base64!"}}, "invalid image data"),
        (
            {
                "success": True,
                "result": {"image": base64.b64encode(b"not an image").decode("ascii")},
            },
            "not a supported image",
        ),
    ],
)
def test_invalid_or_empty_image_responses_are_rejected(monkeypatch, payload, message):
    configure_cloudflare(monkeypatch)

    async def handler(request):
        return json_response(request, payload)

    install_mock_transport(monkeypatch, handler)
    with pytest.raises(CloudflareImageResponseError, match=message):
        asyncio.run(generate_campaign_image("campaign image"))


@pytest.mark.parametrize(
    "response",
    [
        lambda request: httpx.Response(
            200,
            content=b"",
            headers={"content-type": "image/png"},
            request=request,
        ),
        lambda request: httpx.Response(
            200,
            content=b"not-json",
            headers={"content-type": "application/json"},
            request=request,
        ),
        lambda request: json_response(
            request,
            {"success": True, "result": {"image": base64.b64encode(_ONE_PIXEL_PNG).decode()}},
            500,
        ),
    ],
)
def test_empty_malformed_and_unsuccessful_responses_are_rejected(monkeypatch, response):
    configure_cloudflare(monkeypatch)

    async def handler(request):
        return response(request)

    install_mock_transport(monkeypatch, handler)
    with pytest.raises(CloudflareImageResponseError):
        asyncio.run(generate_campaign_image("campaign image"))


@pytest.mark.parametrize(
    "prompt",
    [
        "",
        "  ",
        "x" * (image_generation.MAX_IMAGE_PROMPT_LENGTH + 1),
    ],
)
def test_invalid_prompts_fail_without_request(monkeypatch, prompt):
    configure_cloudflare(monkeypatch)
    install_mock_transport(
        monkeypatch,
        lambda request: pytest.fail("No request should be sent for an invalid prompt"),
    )

    with pytest.raises(CloudflareImageRequestError):
        asyncio.run(generate_campaign_image(prompt))
