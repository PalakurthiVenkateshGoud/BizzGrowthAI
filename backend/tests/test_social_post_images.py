import struct
import zlib
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.routes import social_posts as social_post_routes
from app.database.connection import Base, SessionLocal
from app.main import app
from app.models import SocialPost, SocialPostImage
from app.services import social_post_image_storage
from app.services.image_generation import (
    CloudflareImageFreeAllowanceExceededError,
    GeneratedImage,
)
from app.services.social_post_image_storage import SocialPostImageStorageError
from app.services.social_post_image_storage import (
    delete_social_post_image,
    delete_social_post_with_images,
    save_social_post_image,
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


@pytest.fixture
def social_post_image_context(client, monkeypatch, tmp_path):
    image_root = tmp_path / "social-post-images"
    monkeypatch.setattr(
        social_post_image_storage,
        "settings",
        SimpleNamespace(
            social_post_image_storage_dir=image_root,
            cloudflare_image_model="@cf/black-forest-labs/flux-1-schnell",
        ),
    )
    generated_images = [_RED_PNG]
    prompts = []

    async def generate_image(prompt: str) -> GeneratedImage:
        prompts.append(prompt)
        content = generated_images.pop(0) if len(generated_images) > 1 else generated_images[0]
        return GeneratedImage(content=content, media_type="image/png")

    monkeypatch.setattr(social_post_routes, "generate_campaign_image", generate_image)
    response = client.post(
        "/api/social-posts",
        json={
            "platform": "Instagram",
            "caption": f"Fresh seasonal launch {uuid4()}",
            "status": "planned",
            "planned_at": "2030-01-15T10:30:00Z",
        },
    )
    assert response.status_code == 201, response.text
    post = response.json()
    yield client, post, image_root, generated_images, prompts
    client.delete(f"/api/social-posts/{post['id']}")


def test_generate_and_preview_social_post_image(social_post_image_context):
    client, post, image_root, _generated_images, prompts = social_post_image_context

    response = client.post(
        f"/api/social-posts/{post['id']}/images",
        json={"topic": "A sunny summer product launch"},
    )

    assert response.status_code == 201, response.text
    metadata = response.json()
    assert metadata["social_post_id"] == post["id"]
    assert metadata["provider"] == "cloudflare"
    assert metadata["model"] == "@cf/black-forest-labs/flux-1-schnell"
    assert metadata["is_selected"] is False
    assert "storage_key" not in metadata
    assert "prompt" not in metadata
    assert "A sunny summer product launch" in prompts[0]
    assert "Fresh seasonal launch" in prompts[0]
    assert "Instagram" in prompts[0]

    preview = client.get(
        f"/api/social-posts/{post['id']}/images/{metadata['id']}"
    )
    assert preview.status_code == 200
    assert preview.content == _RED_PNG
    assert preview.headers["content-type"] == "image/png"
    assert preview.headers["x-content-type-options"] == "nosniff"

    listed = client.get(f"/api/social-posts/{post['id']}/images")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [metadata["id"]]
    stored_files = list(image_root.rglob("*.png"))
    assert len(stored_files) == 1
    assert stored_files[0].read_bytes() == _RED_PNG


def test_select_replace_and_delete_social_post_image(social_post_image_context):
    client, post, image_root, generated_images, _prompts = social_post_image_context
    generated_images.append(_BLUE_PNG)
    endpoint = f"/api/social-posts/{post['id']}/images"
    first = client.post(endpoint, json={}).json()
    second_response = client.post(endpoint, json={"topic": "Another visual"})
    assert second_response.status_code == 201
    second = second_response.json()

    selected_first = client.post(f"{endpoint}/{first['id']}/select")
    assert selected_first.status_code == 200
    assert selected_first.json()["is_selected"] is True
    selected_second = client.post(f"{endpoint}/{second['id']}/select")
    assert selected_second.status_code == 200
    listed = client.get(endpoint).json()
    assert {item["id"]: item["is_selected"] for item in listed} == {
        first["id"]: False,
        second["id"]: True,
    }
    assert len(list(image_root.rglob("*.png"))) == 2
    second_preview = client.get(f"{endpoint}/{second['id']}")
    assert second_preview.status_code == 200
    assert second_preview.content == _BLUE_PNG
    assert second_preview.headers["content-type"] == "image/png"

    deleted = client.delete(f"{endpoint}/{second['id']}")
    assert deleted.status_code == 204
    assert client.get(endpoint).json()[0]["id"] == first["id"]
    assert client.get(f"{endpoint}/{first['id']}").content == _RED_PNG
    assert len(list(image_root.rglob("*.png"))) == 1


def test_deleting_social_post_cleans_associated_image_files_and_metadata(
    social_post_image_context,
):
    client, post, image_root, generated_images, _prompts = social_post_image_context
    generated_images.append(_BLUE_PNG)
    endpoint = f"/api/social-posts/{post['id']}/images"
    generated = [client.post(endpoint, json={}), client.post(endpoint, json={})]
    assert all(response.status_code == 201 for response in generated)

    unrelated_response = client.post(
        "/api/social-posts",
        json={"platform": "LinkedIn", "caption": f"Unrelated post {uuid4()}"},
    )
    assert unrelated_response.status_code == 201
    unrelated_post = unrelated_response.json()
    unrelated_endpoint = f"/api/social-posts/{unrelated_post['id']}/images"
    unrelated_image = client.post(unrelated_endpoint, json={})
    assert unrelated_image.status_code == 201
    assert len(list(image_root.rglob("*.png"))) == 3

    try:
        deleted = client.delete(f"/api/social-posts/{post['id']}")

        assert deleted.status_code == 204
        assert client.get(f"/api/social-posts/{post['id']}").status_code == 404
        assert client.get(endpoint).status_code == 404
        assert not any(
            path.is_file()
            for path in (image_root / str(post["id"])).rglob("*")
        )
        assert client.get(unrelated_endpoint).json()[0]["id"] == unrelated_image.json()["id"]
        assert client.get(
            f"{unrelated_endpoint}/{unrelated_image.json()['id']}"
        ).content == _BLUE_PNG
        assert len(list(image_root.rglob("*.png"))) == 1
        with SessionLocal() as db:
            assert db.query(SocialPostImage).filter_by(
                social_post_id=post["id"]
            ).count() == 0
            assert db.query(SocialPostImage).filter_by(
                social_post_id=unrelated_post["id"]
            ).count() == 1
    finally:
        client.delete(f"/api/social-posts/{unrelated_post['id']}")


def test_image_generation_errors_and_validation_are_explicit(
    social_post_image_context,
    monkeypatch,
):
    client, post, image_root, _generated_images, _prompts = social_post_image_context
    endpoint = f"/api/social-posts/{post['id']}/images"

    too_long = client.post(endpoint, json={"topic": "x" * 501})
    assert too_long.status_code == 422

    async def unavailable(_prompt: str):
        raise CloudflareImageFreeAllowanceExceededError("Free allowance exhausted")

    monkeypatch.setattr(social_post_routes, "generate_campaign_image", unavailable)
    limited = client.post(endpoint, json={"topic": "A topic"})
    assert limited.status_code == 429
    assert "Free allowance exhausted" in limited.json()["detail"]

    async def invalid_image(_prompt: str):
        return GeneratedImage(content=b"not an image", media_type="image/png")

    monkeypatch.setattr(social_post_routes, "generate_campaign_image", invalid_image)
    invalid = client.post(endpoint, json={"topic": "A topic"})
    assert invalid.status_code == 502
    assert client.get(endpoint).json() == []
    assert not image_root.exists()


def test_image_storage_failure_does_not_create_image_metadata(
    social_post_image_context,
    monkeypatch,
):
    client, post, image_root, _generated_images, _prompts = social_post_image_context

    def fail_storage(*_args, **_kwargs):
        raise SocialPostImageStorageError("Local image storage is unavailable.")

    monkeypatch.setattr(social_post_image_storage, "_write_image", fail_storage)
    response = client.post(
        f"/api/social-posts/{post['id']}/images",
        json={"topic": "A topic"},
    )

    assert response.status_code == 500
    assert response.json()["detail"] == "Local image storage is unavailable."
    assert client.get(f"/api/social-posts/{post['id']}/images").json() == []
    assert not image_root.exists()


def test_social_post_image_routes_validate_ids_and_post_ownership(
    client,
    social_post_image_context,
):
    _client, post, _image_root, _generated_images, _prompts = social_post_image_context

    assert client.post("/api/social-posts/2147483647/images", json={}).status_code == 404
    assert client.get("/api/social-posts/0/images").status_code == 422
    assert client.get(f"/api/social-posts/{post['id']}/images/0").status_code == 422
    assert client.get(f"/api/social-posts/{post['id']}/images/999999999").status_code == 404
    assert client.post(
        f"/api/social-posts/{post['id']}/images/999999999/select"
    ).status_code == 404
    assert client.delete(
        f"/api/social-posts/{post['id']}/images/999999999"
    ).status_code == 404


def test_failed_social_post_image_metadata_save_removes_image_file(
    tmp_path,
    monkeypatch,
):
    engine = create_engine(f"sqlite:///{tmp_path / 'social-post-image-save.db'}")
    Base.metadata.create_all(engine)
    image_root = tmp_path / "post-images"
    monkeypatch.setattr(
        social_post_image_storage,
        "settings",
        SimpleNamespace(
            social_post_image_storage_dir=image_root,
            cloudflare_image_model="@cf/black-forest-labs/flux-1-schnell",
        ),
    )
    with Session(engine) as db:
        post = SocialPost(platform="Instagram", caption="A post")
        db.add(post)
        db.commit()
        original_commit = db.commit

        def fail_commit():
            raise IntegrityError("insert", {}, Exception("simulated failure"))

        monkeypatch.setattr(db, "commit", fail_commit)
        with pytest.raises(
            SocialPostImageStorageError,
            match="metadata could not be saved",
        ):
            save_social_post_image(
                db,
                post.id,
                GeneratedImage(content=_RED_PNG, media_type="image/png"),
            )

        monkeypatch.setattr(db, "commit", original_commit)
        assert db.query(SocialPostImage).count() == 0
        assert not list(image_root.rglob("*.png"))
    engine.dispose()


def test_social_post_image_metadata_model_is_registered():
    assert SocialPostImage.__tablename__ == "social_post_images"


def test_failed_image_delete_restores_file_and_metadata(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'social-post-images.db'}")
    Base.metadata.create_all(engine)
    image_root = tmp_path / "post-images"
    monkeypatch.setattr(
        social_post_image_storage,
        "settings",
        SimpleNamespace(
            social_post_image_storage_dir=image_root,
            cloudflare_image_model="@cf/black-forest-labs/flux-1-schnell",
        ),
    )
    with Session(engine) as db:
        post = SocialPost(platform="Instagram", caption="A post")
        db.add(post)
        db.commit()
        image = save_social_post_image(
            db,
            post.id,
            GeneratedImage(content=_RED_PNG, media_type="image/png"),
        )
        image_path = image_root / image.storage_key
        original_commit = db.commit

        def fail_commit():
            raise IntegrityError("delete", {}, Exception("simulated failure"))

        monkeypatch.setattr(db, "commit", fail_commit)
        with pytest.raises(SocialPostImageStorageError, match="metadata could not be deleted"):
            delete_social_post_image(
                db,
                image.id,
                social_post_id=post.id,
            )

        monkeypatch.setattr(db, "commit", original_commit)
        assert image_path.read_bytes() == _RED_PNG
        assert db.get(SocialPostImage, image.id) is not None
    engine.dispose()


def test_failed_social_post_delete_restores_all_image_files_and_metadata(
    tmp_path,
    monkeypatch,
):
    engine = create_engine(f"sqlite:///{tmp_path / 'social-post-delete.db'}")
    Base.metadata.create_all(engine)
    image_root = tmp_path / "post-images"
    monkeypatch.setattr(
        social_post_image_storage,
        "settings",
        SimpleNamespace(
            social_post_image_storage_dir=image_root,
            cloudflare_image_model="@cf/black-forest-labs/flux-1-schnell",
        ),
    )
    with Session(engine) as db:
        post = SocialPost(platform="Instagram", caption="Post to delete")
        unrelated_post = SocialPost(platform="LinkedIn", caption="Keep this post")
        db.add_all([post, unrelated_post])
        db.commit()
        images = [
            save_social_post_image(
                db,
                post.id,
                GeneratedImage(content=content, media_type="image/png"),
            )
            for content in (_RED_PNG, _BLUE_PNG)
        ]
        unrelated_image = save_social_post_image(
            db,
            unrelated_post.id,
            GeneratedImage(content=_RED_PNG, media_type="image/png"),
        )
        image_paths = [image_root / image.storage_key for image in images]
        unrelated_path = image_root / unrelated_image.storage_key
        original_commit = db.commit

        def fail_commit():
            raise IntegrityError("delete", {}, Exception("simulated failure"))

        monkeypatch.setattr(db, "commit", fail_commit)
        with pytest.raises(
            SocialPostImageStorageError,
            match="metadata could not be deleted",
        ):
            delete_social_post_with_images(db, post.id)

        monkeypatch.setattr(db, "commit", original_commit)
        assert db.get(SocialPost, post.id) is not None
        assert db.get(SocialPost, unrelated_post.id) is not None
        assert [path.read_bytes() for path in image_paths] == [_RED_PNG, _BLUE_PNG]
        assert unrelated_path.read_bytes() == _RED_PNG
        assert all(db.get(SocialPostImage, image.id) is not None for image in images)
        assert db.get(SocialPostImage, unrelated_image.id) is not None
        assert not list(image_root.rglob("*.deleting"))
    engine.dispose()
