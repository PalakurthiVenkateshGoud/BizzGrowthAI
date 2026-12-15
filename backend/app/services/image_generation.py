import base64
import binascii
from dataclasses import dataclass
from urllib.parse import quote

import httpx

from app.core.config import settings

CLOUDFLARE_API_BASE_URL = "https://api.cloudflare.com/client/v4"
MAX_IMAGE_PROMPT_LENGTH = 2048
MAX_IMAGE_RESPONSE_BYTES = 28 * 1024 * 1024
MAX_IMAGE_BYTES = 20 * 1024 * 1024


class CloudflareImageError(Exception):
    pass


class CloudflareImageConfigurationError(CloudflareImageError):
    pass


class CloudflareImageAuthenticationError(CloudflareImageError):
    pass


class CloudflareImageFreeAllowanceExceededError(CloudflareImageError):
    pass


class CloudflareImageRateLimitError(CloudflareImageError):
    pass


class CloudflareImageTimeoutError(CloudflareImageError):
    pass


class CloudflareImageNetworkError(CloudflareImageError):
    pass


class CloudflareImageRequestError(CloudflareImageError):
    pass


class CloudflareImageResponseError(CloudflareImageError):
    pass


@dataclass(frozen=True)
class GeneratedImage:
    content: bytes
    media_type: str


def _error_codes(payload: object) -> set[int]:
    if not isinstance(payload, dict):
        return set()
    errors = payload.get("errors")
    if not isinstance(errors, list):
        return set()
    return {
        code
        for error in errors
        if isinstance(error, dict)
        for value in (error.get("code"),)
        if (code := _as_error_code(value)) is not None
    }


def _as_error_code(value: object) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _is_free_allowance_error(response: httpx.Response) -> bool:
    try:
        payload = response.json()
    except ValueError:
        return False
    if 3036 in _error_codes(payload):
        return True
    if not isinstance(payload, dict):
        return False
    errors = payload.get("errors")
    return isinstance(errors, list) and any(
        isinstance(error, dict)
        and isinstance(error.get("message"), str)
        and "daily free allocation" in error["message"].casefold()
        for error in errors
    )


def _raise_for_provider_status(response: httpx.Response) -> None:
    if response.status_code in {401, 403}:
        raise CloudflareImageAuthenticationError(
            "Cloudflare image generation authentication failed."
        )
    if response.status_code == 429:
        if _is_free_allowance_error(response):
            raise CloudflareImageFreeAllowanceExceededError(
                "Cloudflare Workers AI free daily allowance is exhausted. "
                "No paid upgrade or fallback was attempted."
            )
        raise CloudflareImageRateLimitError(
            "Cloudflare image generation is rate limited or temporarily unavailable."
        )
    if not response.is_success:
        raise CloudflareImageResponseError(
            "Cloudflare image generation returned an unsuccessful response."
        )


def _image_type(image: bytes) -> str | None:
    if (
        len(image) >= 33
        and image.startswith(b"\x89PNG\r\n\x1a\n")
        and image.endswith(b"\x00\x00\x00\x00IEND\xaeB`\x82")
    ):
        return "image/png"
    if len(image) >= 4 and image.startswith(b"\xff\xd8\xff") and image.endswith(b"\xff\xd9"):
        return "image/jpeg"
    if (
        len(image) >= 12
        and image.startswith(b"RIFF")
        and image[8:12] == b"WEBP"
        and int.from_bytes(image[4:8], "little") == len(image) - 8
    ):
        return "image/webp"
    return None


def _extract_image(response: httpx.Response) -> GeneratedImage:
    if len(response.content) > MAX_IMAGE_RESPONSE_BYTES:
        raise CloudflareImageResponseError(
            "Cloudflare returned an image response that exceeded the size limit."
        )

    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type.startswith("image/"):
        image = response.content
    else:
        try:
            payload = response.json()
        except ValueError:
            raise CloudflareImageResponseError(
                "Cloudflare returned an invalid image response."
            ) from None
        if not isinstance(payload, dict):
            raise CloudflareImageResponseError(
                "Cloudflare returned an invalid image response."
            )
        if payload.get("success") is False:
            _raise_for_provider_status(response)
            raise CloudflareImageResponseError(
                "Cloudflare returned an unsuccessful image response."
            )
        result = payload.get("result")
        encoded_image = result.get("image") if isinstance(result, dict) else None
        if not isinstance(encoded_image, str) or not encoded_image:
            raise CloudflareImageResponseError(
                "Cloudflare did not return image data."
            )
        try:
            image = base64.b64decode(encoded_image, validate=True)
        except (binascii.Error, ValueError):
            raise CloudflareImageResponseError(
                "Cloudflare returned invalid image data."
            ) from None

    if not image:
        raise CloudflareImageResponseError("Cloudflare returned an empty image.")
    if len(image) > MAX_IMAGE_BYTES:
        raise CloudflareImageResponseError(
            "Cloudflare returned an image that exceeded the size limit."
        )
    detected_type = _image_type(image)
    if detected_type is None:
        raise CloudflareImageResponseError(
            "Cloudflare returned data that is not a supported image."
        )
    if content_type.startswith("image/") and content_type != detected_type:
        raise CloudflareImageResponseError(
            "Cloudflare image content type did not match the returned image."
        )
    return GeneratedImage(content=image, media_type=detected_type)


async def generate_campaign_image(prompt: str) -> GeneratedImage:
    if not isinstance(prompt, str) or not prompt.strip():
        raise CloudflareImageRequestError("An image prompt is required.")
    clean_prompt = prompt.strip()
    if len(clean_prompt) > MAX_IMAGE_PROMPT_LENGTH:
        raise CloudflareImageRequestError(
            f"Image prompts must be at most {MAX_IMAGE_PROMPT_LENGTH} characters."
        )
    if not settings.cloudflare_account_id or not settings.cloudflare_api_token:
        raise CloudflareImageConfigurationError(
            "Cloudflare image generation is not configured."
        )
    if not settings.cloudflare_image_model:
        raise CloudflareImageConfigurationError(
            "Cloudflare image model is not configured."
        )

    account_id = quote(settings.cloudflare_account_id, safe="")
    model = quote(settings.cloudflare_image_model, safe="/@-")
    endpoint = f"/accounts/{account_id}/ai/run/{model}"
    headers = {"Authorization": f"Bearer {settings.cloudflare_api_token}"}

    try:
        async with httpx.AsyncClient(
            base_url=CLOUDFLARE_API_BASE_URL,
            headers=headers,
            timeout=settings.cloudflare_image_timeout_seconds,
        ) as client:
            response = await client.post(endpoint, json={"prompt": clean_prompt})
    except httpx.TimeoutException:
        raise CloudflareImageTimeoutError(
            "Cloudflare image generation timed out."
        ) from None
    except httpx.RequestError:
        raise CloudflareImageNetworkError(
            "Cloudflare image generation could not reach the provider."
        ) from None

    _raise_for_provider_status(response)
    return _extract_image(response)
