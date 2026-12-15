import struct
from types import SimpleNamespace
import zlib

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import connection
from app.database.connection import Base
from app.models import Campaign, CampaignImage
from app.services import campaign_image_storage as storage
from app.services.campaign_image_storage import (
    CampaignImageStorageError,
    CampaignNotFoundError,
    InvalidCampaignImageError,
    delete_campaign_image,
    delete_campaign_with_images,
    get_campaign_image,
    save_campaign_image,
)
from app.services.image_generation import GeneratedImage

def png_chunk(chunk_type, data):
    return (
        struct.pack(">I", len(data))
        + chunk_type
        + data
        + struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)
    )


_ONE_PIXEL_PNG = (
    b"\x89PNG\r\n\x1a\n"
    + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
    + png_chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00\xff"))
    + png_chunk(b"IEND", b"")
)


@pytest.fixture
def storage_db(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'campaign-images.db'}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(
        storage,
        "settings",
        SimpleNamespace(
            campaign_image_storage_dir=tmp_path / "campaign-images",
            cloudflare_image_model="@cf/black-forest-labs/flux-1-schnell",
        ),
    )
    with Session(engine) as db:
        campaign = Campaign(
            name="Spring launch",
            objective="Increase awareness",
            platform="Instagram",
        )
        db.add(campaign)
        db.commit()
        db.refresh(campaign)
        yield db, campaign.id, tmp_path / "campaign-images"
    engine.dispose()


def png_image(content=_ONE_PIXEL_PNG):
    return GeneratedImage(content=content, media_type="image/png")


def test_saves_image_outside_database_with_campaign_metadata(storage_db):
    db, campaign_id, image_root = storage_db

    record = save_campaign_image(
        db,
        campaign_id,
        png_image(),
        prompt="Friendly spring launch image",
    )

    assert record.campaign_id == campaign_id
    assert record.storage_key.startswith(f"{campaign_id}/")
    assert record.mime_type == "image/png"
    assert record.file_size_bytes == len(_ONE_PIXEL_PNG)
    assert (record.width, record.height) == (1, 1)
    assert record.prompt == "Friendly spring launch image"
    assert record.provider == "cloudflare"
    assert record.model == "@cf/black-forest-labs/flux-1-schnell"
    assert (image_root / record.storage_key).read_bytes() == _ONE_PIXEL_PNG
    assert "content" not in {column.name for column in CampaignImage.__table__.columns}


def test_supports_multiple_variants_and_retrieval_after_reopening_session(
    storage_db,
    tmp_path,
):
    db, campaign_id, image_root = storage_db
    first = save_campaign_image(db, campaign_id, png_image(), prompt="Variant one")
    second = save_campaign_image(db, campaign_id, png_image(), prompt="Variant two")
    engine = db.get_bind()

    assert first.id != second.id
    assert first.storage_key != second.storage_key
    assert db.query(CampaignImage).filter_by(campaign_id=campaign_id).count() == 2

    with Session(engine) as reopened_db:
        reopened = get_campaign_image(reopened_db, first.id, campaign_id=campaign_id)
        assert reopened is not None
        assert reopened.content == _ONE_PIXEL_PNG
        assert reopened.metadata.prompt == "Variant one"
        assert (image_root / second.storage_key).is_file()


def test_duplicate_generated_filename_never_overwrites_existing_file(
    storage_db,
    monkeypatch,
):
    db, campaign_id, image_root = storage_db
    existing_id = "a" * 32
    replacement_id = "b" * 32
    campaign_directory = image_root / str(campaign_id)
    campaign_directory.mkdir(parents=True)
    existing_file = campaign_directory / f"{existing_id}.png"
    existing_file.write_bytes(b"keep this existing file")
    identifiers = iter([
        SimpleNamespace(hex=existing_id),
        SimpleNamespace(hex=existing_id),
        SimpleNamespace(hex=replacement_id),
    ])
    monkeypatch.setattr(storage, "uuid4", lambda: next(identifiers))

    record = save_campaign_image(db, campaign_id, png_image())

    assert existing_file.read_bytes() == b"keep this existing file"
    assert record.storage_key == f"{campaign_id}/{replacement_id}.png"


def test_database_save_failure_cleans_up_new_image_file(storage_db, monkeypatch):
    db, campaign_id, image_root = storage_db

    def fail_commit():
        raise IntegrityError("insert", {}, Exception("duplicate"))

    monkeypatch.setattr(db, "commit", fail_commit)
    with pytest.raises(CampaignImageStorageError, match="metadata could not be saved"):
        save_campaign_image(db, campaign_id, png_image())

    assert db.query(CampaignImage).count() == 0
    assert not list(image_root.rglob("*.png"))


@pytest.mark.parametrize(
    ("image", "error"),
    [
        (GeneratedImage(content=b"", media_type="image/png"), InvalidCampaignImageError),
        (GeneratedImage(content=b"not an image", media_type="image/png"), InvalidCampaignImageError),
        (GeneratedImage(content=_ONE_PIXEL_PNG, media_type="image/jpeg"), InvalidCampaignImageError),
        (
            GeneratedImage(
                content=b"x" * (storage.MAX_IMAGE_BYTES + 1),
                media_type="image/png",
            ),
            InvalidCampaignImageError,
        ),
    ],
)
def test_rejects_invalid_mime_content_and_oversized_images(storage_db, image, error):
    db, campaign_id, image_root = storage_db

    with pytest.raises(error):
        save_campaign_image(db, campaign_id, image)

    assert db.query(CampaignImage).count() == 0
    assert not image_root.exists()


def test_image_must_belong_to_an_existing_campaign(storage_db):
    db, _campaign_id, image_root = storage_db

    with pytest.raises(CampaignNotFoundError):
        save_campaign_image(db, 999_999, png_image())

    assert db.query(CampaignImage).count() == 0
    assert not image_root.exists()


def test_delete_removes_only_the_selected_campaign_image(storage_db):
    db, campaign_id, image_root = storage_db
    first = save_campaign_image(db, campaign_id, png_image(), prompt="First variant")
    second = save_campaign_image(db, campaign_id, png_image(), prompt="Second variant")
    first_path = image_root / first.storage_key
    second_path = image_root / second.storage_key

    assert delete_campaign_image(db, first.id, campaign_id=campaign_id) is True

    assert not first_path.exists()
    assert second_path.read_bytes() == _ONE_PIXEL_PNG
    assert db.get(CampaignImage, first.id) is None
    assert db.get(CampaignImage, second.id) is not None
    assert delete_campaign_image(db, first.id, campaign_id=campaign_id) is False


def test_database_delete_failure_restores_image_file(storage_db, monkeypatch):
    db, campaign_id, image_root = storage_db
    record = save_campaign_image(db, campaign_id, png_image())
    image_path = image_root / record.storage_key

    def fail_commit():
        raise IntegrityError("delete", {}, Exception("database failure"))

    monkeypatch.setattr(db, "commit", fail_commit)
    with pytest.raises(CampaignImageStorageError, match="metadata could not be deleted"):
        delete_campaign_image(db, record.id)

    assert db.get(CampaignImage, record.id) is not None
    assert image_path.read_bytes() == _ONE_PIXEL_PNG
    assert not list(image_root.rglob("*.deleting"))


def test_campaign_deletion_removes_image_files_and_metadata(storage_db):
    db, campaign_id, image_root = storage_db
    records = [
        save_campaign_image(db, campaign_id, png_image(), prompt=f"Variant {index}")
        for index in range(2)
    ]
    image_paths = [image_root / record.storage_key for record in records]

    assert delete_campaign_with_images(db, campaign_id) is True

    assert db.get(Campaign, campaign_id) is None
    assert db.query(CampaignImage).filter_by(campaign_id=campaign_id).count() == 0
    assert all(not path.exists() for path in image_paths)
    assert not list(image_root.rglob("*.deleting"))


def test_campaign_delete_database_failure_restores_all_image_files(
    storage_db,
    monkeypatch,
):
    db, campaign_id, image_root = storage_db
    records = [
        save_campaign_image(db, campaign_id, png_image(), prompt=f"Variant {index}")
        for index in range(2)
    ]
    image_paths = [image_root / record.storage_key for record in records]

    def fail_commit():
        raise IntegrityError("delete", {}, Exception("database failure"))

    monkeypatch.setattr(db, "commit", fail_commit)
    with pytest.raises(CampaignImageStorageError, match="could not be deleted"):
        delete_campaign_with_images(db, campaign_id)

    assert db.get(Campaign, campaign_id) is not None
    assert db.query(CampaignImage).filter_by(campaign_id=campaign_id).count() == 2
    assert all(path.read_bytes() == _ONE_PIXEL_PNG for path in image_paths)
    assert not list(image_root.rglob("*.deleting"))


def test_campaign_filter_prevents_access_to_another_campaign_image(storage_db):
    db, campaign_id, _image_root = storage_db
    record = save_campaign_image(db, campaign_id, png_image())

    assert get_campaign_image(db, record.id, campaign_id=campaign_id + 1) is None
    assert delete_campaign_image(db, record.id, campaign_id=campaign_id + 1) is False
    assert db.get(CampaignImage, record.id) is not None


def test_path_traversal_storage_key_is_rejected_without_deleting_metadata(storage_db):
    db, campaign_id, _image_root = storage_db
    record = save_campaign_image(db, campaign_id, png_image())
    record.storage_key = f"{campaign_id}/../../outside.png"
    db.commit()

    with pytest.raises(CampaignImageStorageError, match="storage key is invalid"):
        get_campaign_image(db, record.id)
    with pytest.raises(CampaignImageStorageError, match="storage key is invalid"):
        delete_campaign_image(db, record.id)
    assert db.get(CampaignImage, record.id) is not None


def test_rejects_non_generated_image_objects(storage_db):
    db, campaign_id, _image_root = storage_db

    with pytest.raises(InvalidCampaignImageError):
        save_campaign_image(db, campaign_id, object())


def test_existing_database_initialization_creates_campaign_images_table(
    tmp_path,
    monkeypatch,
):
    engine = create_engine(f"sqlite:///{tmp_path / 'existing.db'}")
    Base.metadata.create_all(engine, tables=[
        Campaign.__table__,
    ])
    monkeypatch.setattr(connection, "engine", engine)

    connection.init_db()

    assert inspect(engine).has_table("campaign_images")
    engine.dispose()
