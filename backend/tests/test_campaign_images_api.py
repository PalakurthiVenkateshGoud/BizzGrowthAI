import struct
import zlib
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.routes import campaigns as campaign_routes
from app.main import app
from app.services import campaign_image_storage, image_generation
from app.services.groq import CampaignGenerationContent
from app.services.image_generation import (
    CloudflareImageAuthenticationError,
    CloudflareImageFreeAllowanceExceededError,
    CloudflareImageNetworkError,
    CloudflareImageRateLimitError,
    CloudflareImageResponseError,
    CloudflareImageTimeoutError,
    GeneratedImage,
)


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + chunk_type
        + data
        + struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)
    )


def _solid_png(color: tuple[int, int, int, int]) -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
        + _png_chunk(b"IDAT", zlib.compress(b"\x00" + bytes(color)))
        + _png_chunk(b"IEND", b"")
    )


_RED_PNG = _solid_png((255, 0, 0, 255))
_BLUE_PNG = _solid_png((0, 0, 255, 255))


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def campaign_payload(name="FreshBite Spring Launch"):
    return {
        "campaign_name": name,
        "business_or_product": "FreshBite healthy meal delivery",
        "objective": "Increase awareness",
        "target_audience": "College students",
        "occasion": "Spring launch",
        "platform": "Instagram",
        "budget": 1200,
        "tone": "Friendly",
    }


def generated_campaign_content():
    return CampaignGenerationContent(
        headlines=["Fresh choices for busy days"],
        marketing_copy="FreshBite brings healthy meals to busy students.",
        calls_to_action=["Explore the menu"],
        hashtags=["#FreshBite"],
        target_audience_suggestion="College students looking for healthy meals.",
        strategy="Show colorful meals in relatable campus settings.",
    )


@pytest.fixture
def campaign_context(client, monkeypatch, tmp_path):
    monkeypatch.setattr(
        campaign_image_storage,
        "settings",
        SimpleNamespace(
            campaign_image_storage_dir=tmp_path / "campaign-images",
            cloudflare_image_model="@cf/black-forest-labs/flux-1-schnell",
        ),
    )

    async def generate_campaign(**_kwargs):
        return generated_campaign_content(), "openai/gpt-oss-20b"

    monkeypatch.setattr(
        campaign_routes,
        "generate_marketing_campaign",
        generate_campaign,
    )
    created_campaign_ids = []

    def create_campaign(name="FreshBite Spring Launch"):
        response = client.post(
            "/api/campaigns/generate",
            json=campaign_payload(name),
        )
        assert response.status_code == 201, response.text
        campaign_id = response.json()["campaign"]["id"]
        created_campaign_ids.append(campaign_id)
        return campaign_id

    campaign_id = create_campaign()
    yield client, campaign_id, create_campaign

    for campaign_id_to_delete in created_campaign_ids:
        response = client.get(f"/api/campaigns/{campaign_id_to_delete}/images")
        if response.status_code == 200:
            for image in response.json():
                client.delete(
                    f"/api/campaigns/{campaign_id_to_delete}/images/{image['id']}"
                )
        client.delete(f"/api/campaigns/{campaign_id_to_delete}")


def install_image_generator(monkeypatch, images=None):
    generated = list(images or [_RED_PNG])
    prompts = []

    async def generate(prompt):
        prompts.append(prompt)
        content = generated.pop(0) if len(generated) > 1 else generated[0]
        return GeneratedImage(content=content, media_type="image/png")

    monkeypatch.setattr(campaign_routes, "generate_campaign_image", generate)
    return prompts


def test_generate_campaign_image_uses_saved_brief_and_returns_metadata(
    campaign_context,
    monkeypatch,
):
    client, campaign_id, _create_campaign = campaign_context
    prompts = install_image_generator(monkeypatch)

    response = client.post(
        f"/api/campaigns/{campaign_id}/images",
        json={"creative_direction": "Warm colors, energetic campus scene"},
    )

    assert response.status_code == 201, response.text
    metadata = response.json()
    assert metadata["campaign_id"] == campaign_id
    assert metadata["mime_type"] == "image/png"
    assert metadata["width"] == metadata["height"] == 1
    assert metadata["provider"] == "cloudflare"
    assert metadata["model"] == "@cf/black-forest-labs/flux-1-schnell"
    assert "storage_key" not in metadata
    assert "prompt" not in metadata
    assert "FreshBite healthy meal delivery" in prompts[0]
    assert "College students" in prompts[0]
    assert "Warm colors, energetic campus scene" in prompts[0]
    assert "1200" not in prompts[0]


def test_identical_generation_request_reuses_saved_image(campaign_context, monkeypatch):
    client, campaign_id, _create_campaign = campaign_context
    prompts = install_image_generator(monkeypatch)
    path = f"/api/campaigns/{campaign_id}/images"

    first = client.post(path, json={"creative_direction": "Warm campus colors"})
    second = client.post(path, json={"creative_direction": "Warm campus colors"})

    assert first.status_code == 201, first.text
    assert second.status_code == 200, second.text
    assert first.json()["id"] == second.json()["id"]
    assert len(prompts) == 1


def test_campaign_not_found_and_invalid_campaign_or_image_ids(
    client,
    campaign_context,
):
    _client, campaign_id, _create_campaign = campaign_context

    assert client.post("/api/campaigns/2147483647/images", json={}).status_code == 404
    assert client.get("/api/campaigns/0/images").status_code == 422
    assert client.get(f"/api/campaigns/{campaign_id}/images/0").status_code == 422
    assert client.get(f"/api/campaigns/{campaign_id}/images/2147483648").status_code == 422
    assert client.get(f"/api/campaigns/{campaign_id}/images/999999999").status_code == 404


def test_creative_direction_length_is_validated(campaign_context, monkeypatch):
    client, campaign_id, _create_campaign = campaign_context
    install_image_generator(monkeypatch)

    response = client.post(
        f"/api/campaigns/{campaign_id}/images",
        json={"creative_direction": "x" * 601},
    )

    assert response.status_code == 422


def test_missing_cloudflare_configuration_returns_503_without_request(
    campaign_context,
    monkeypatch,
):
    client, campaign_id, _create_campaign = campaign_context
    monkeypatch.setattr(
        image_generation,
        "settings",
        SimpleNamespace(
            cloudflare_account_id="",
            cloudflare_api_token="",
            cloudflare_image_model="@cf/black-forest-labs/flux-1-schnell",
            cloudflare_image_timeout_seconds=1,
        ),
    )

    response = client.post(f"/api/campaigns/{campaign_id}/images", json={})

    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]


@pytest.mark.parametrize(
    ("failure", "expected_status"),
    [
        (CloudflareImageAuthenticationError("Cloudflare authentication failed."), 502),
        (CloudflareImageRateLimitError("Cloudflare rate limit reached."), 429),
        (
            CloudflareImageFreeAllowanceExceededError(
                "Cloudflare free daily allowance is exhausted."
            ),
            429,
        ),
        (CloudflareImageTimeoutError("Cloudflare image generation timed out."), 504),
        (CloudflareImageNetworkError("Cloudflare provider is unreachable."), 503),
        (CloudflareImageResponseError("Cloudflare returned invalid image data."), 502),
    ],
)
def test_cloudflare_errors_map_to_safe_http_responses(
    campaign_context,
    monkeypatch,
    failure,
    expected_status,
):
    client, campaign_id, _create_campaign = campaign_context

    async def fail(_prompt):
        raise failure

    monkeypatch.setattr(campaign_routes, "generate_campaign_image", fail)
    response = client.post(f"/api/campaigns/{campaign_id}/images", json={})

    assert response.status_code == expected_status
    assert response.json()["detail"] == str(failure)
    assert "CLOUDFLARE_API_TOKEN" not in response.text


def test_invalid_image_response_is_rejected_without_saving(
    campaign_context,
    monkeypatch,
):
    client, campaign_id, _create_campaign = campaign_context

    async def invalid_image(_prompt):
        return GeneratedImage(content=b"not an image", media_type="image/png")

    monkeypatch.setattr(campaign_routes, "generate_campaign_image", invalid_image)
    response = client.post(f"/api/campaigns/{campaign_id}/images", json={})

    assert response.status_code == 502
    assert "image data is invalid" in response.json()["detail"]
    assert client.get(f"/api/campaigns/{campaign_id}/images").json() == []


def test_list_preview_and_download_campaign_images(
    campaign_context,
    monkeypatch,
):
    client, campaign_id, _create_campaign = campaign_context
    install_image_generator(monkeypatch, [_RED_PNG, _BLUE_PNG])
    root = f"/api/campaigns/{campaign_id}/images"

    first = client.post(root, json={"creative_direction": "warm"})
    second = client.post(root, json={"creative_direction": "cool"})
    assert first.status_code == second.status_code == 201

    listed = client.get(root)
    assert listed.status_code == 200
    assert {item["id"] for item in listed.json()} == {
        first.json()["id"],
        second.json()["id"],
    }
    assert all("file_size_bytes" in item and "created_at" in item for item in listed.json())

    image_id = first.json()["id"]
    preview = client.get(f"{root}/{image_id}")
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "image/png"
    assert preview.headers["content-disposition"].startswith("inline;")
    assert preview.headers["x-content-type-options"] == "nosniff"
    assert preview.content == _RED_PNG

    download = client.get(f"{root}/{image_id}/download")
    assert download.status_code == 200
    assert download.headers["content-disposition"] == (
        f'attachment; filename="campaign-image-{image_id}.png"'
    )
    assert download.content == _RED_PNG


def test_regeneration_creates_new_variant_and_preserves_original(
    campaign_context,
    monkeypatch,
):
    client, campaign_id, _create_campaign = campaign_context
    install_image_generator(monkeypatch, [_RED_PNG, _BLUE_PNG])
    root = f"/api/campaigns/{campaign_id}/images"
    original = client.post(root, json={"creative_direction": "Warm"})
    original_id = original.json()["id"]

    regenerated = client.post(
        f"{root}/{original_id}/regenerate",
        json={"creative_direction": "Cool blue palette"},
    )

    assert regenerated.status_code == 201, regenerated.text
    assert regenerated.json()["id"] != original_id
    assert client.get(f"{root}/{original_id}").content == _RED_PNG
    assert client.get(f"{root}/{regenerated.json()['id']}").content == _BLUE_PNG
    assert len(client.get(root).json()) == 2


def test_delete_removes_only_selected_image_and_scopes_access_to_campaign(
    campaign_context,
    monkeypatch,
):
    client, campaign_id, create_campaign = campaign_context
    other_campaign_id = create_campaign("Other campaign")
    install_image_generator(monkeypatch, [_RED_PNG, _BLUE_PNG])
    root = f"/api/campaigns/{campaign_id}/images"
    first = client.post(root, json={"creative_direction": "first"})
    second = client.post(root, json={"creative_direction": "second"})
    first_id, second_id = first.json()["id"], second.json()["id"]

    other_campaign_access = client.get(
        f"/api/campaigns/{other_campaign_id}/images/{first_id}"
    )
    assert other_campaign_access.status_code == 404
    assert client.delete(
        f"/api/campaigns/{other_campaign_id}/images/{first_id}"
    ).status_code == 404

    deleted = client.delete(f"{root}/{first_id}")
    assert deleted.status_code == 204
    assert client.get(f"{root}/{first_id}").status_code == 404
    assert client.get(f"{root}/{second_id}").content == _BLUE_PNG
    assert [item["id"] for item in client.get(root).json()] == [second_id]


def test_regenerate_requires_image_belonging_to_campaign(campaign_context):
    client, campaign_id, create_campaign = campaign_context
    other_campaign_id = create_campaign("Separate campaign")
    response = client.post(
        f"/api/campaigns/{campaign_id}/images/999999999/regenerate",
        json={},
    )
    assert response.status_code == 404
    assert client.get(f"/api/campaigns/{other_campaign_id}/images").json() == []


def test_deleting_campaign_cleans_up_its_image_files_and_metadata(
    campaign_context,
    monkeypatch,
):
    client, campaign_id, _create_campaign = campaign_context
    install_image_generator(monkeypatch)
    generated = client.post(
        f"/api/campaigns/{campaign_id}/images",
        json={"creative_direction": "Spring campaign visual"},
    )
    assert generated.status_code == 201, generated.text
    image_root = campaign_image_storage.settings.campaign_image_storage_dir
    assert list(image_root.rglob("*.png"))

    deleted = client.delete(f"/api/campaigns/{campaign_id}")

    assert deleted.status_code == 204
    assert not list(image_root.rglob("*.png"))
    assert client.get(f"/api/campaigns/{campaign_id}/images").status_code == 404
