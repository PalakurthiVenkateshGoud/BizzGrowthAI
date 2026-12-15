import re
import zlib
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Campaign, CampaignImage
from app.services.image_generation import GeneratedImage, MAX_IMAGE_BYTES

MAX_IMAGE_DIMENSION = 16_384
_MIME_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
}
_JPEG_START_OF_FRAME_MARKERS = {
    0xC0,
    0xC1,
    0xC2,
    0xC3,
    0xC5,
    0xC6,
    0xC7,
    0xC9,
    0xCA,
    0xCB,
    0xCD,
    0xCE,
    0xCF,
}


class CampaignImageStorageError(Exception):
    pass


class CampaignNotFoundError(CampaignImageStorageError):
    pass


class InvalidCampaignImageError(CampaignImageStorageError):
    pass


@dataclass(frozen=True)
class StoredCampaignImage:
    metadata: CampaignImage
    content: bytes


def _invalid_image() -> InvalidCampaignImageError:
    return InvalidCampaignImageError(
        "Campaign image data is invalid or does not match its MIME type."
    )


def _png_dimensions(content: bytes) -> tuple[int, int]:
    if not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise _invalid_image()

    position = 8
    width = height = 0
    saw_header = saw_data = saw_end = False
    while position < len(content):
        if position + 12 > len(content):
            raise _invalid_image()
        chunk_size = int.from_bytes(content[position:position + 4], "big")
        chunk_type = content[position + 4:position + 8]
        chunk_end = position + 12 + chunk_size
        if chunk_end > len(content):
            raise _invalid_image()
        chunk_data = content[position + 8:position + 8 + chunk_size]
        expected_crc = int.from_bytes(content[position + 8 + chunk_size:chunk_end], "big")
        if zlib.crc32(chunk_type + chunk_data) & 0xFFFFFFFF != expected_crc:
            raise _invalid_image()

        if not saw_header:
            if chunk_type != b"IHDR" or chunk_size != 13:
                raise _invalid_image()
            width = int.from_bytes(chunk_data[:4], "big")
            height = int.from_bytes(chunk_data[4:8], "big")
            saw_header = True
        elif chunk_type == b"IHDR":
            raise _invalid_image()

        if chunk_type == b"IDAT":
            saw_data = True
        if chunk_type == b"IEND":
            if chunk_size != 0 or chunk_end != len(content):
                raise _invalid_image()
            saw_end = True
            break
        position = chunk_end

    if not saw_header or not saw_data or not saw_end:
        raise _invalid_image()
    return width, height


def _jpeg_dimensions(content: bytes) -> tuple[int, int]:
    if not content.startswith(b"\xff\xd8") or not content.endswith(b"\xff\xd9"):
        raise _invalid_image()

    position = 2
    while position < len(content) - 2:
        if content[position] != 0xFF:
            raise _invalid_image()
        while position < len(content) and content[position] == 0xFF:
            position += 1
        if position >= len(content):
            raise _invalid_image()
        marker = content[position]
        position += 1

        if marker == 0xDA:
            break
        if marker == 0xD9 or marker == 0x00:
            raise _invalid_image()
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            continue
        if position + 2 > len(content):
            raise _invalid_image()

        segment_size = int.from_bytes(content[position:position + 2], "big")
        segment_end = position + segment_size
        if segment_size < 2 or segment_end > len(content):
            raise _invalid_image()
        if marker in _JPEG_START_OF_FRAME_MARKERS:
            if segment_size < 7:
                raise _invalid_image()
            height = int.from_bytes(content[position + 3:position + 5], "big")
            width = int.from_bytes(content[position + 5:position + 7], "big")
            return width, height
        position = segment_end

    raise _invalid_image()


def _webp_dimensions(content: bytes) -> tuple[int, int]:
    if (
        len(content) < 20
        or content[:4] != b"RIFF"
        or content[8:12] != b"WEBP"
        or int.from_bytes(content[4:8], "little") != len(content) - 8
    ):
        raise _invalid_image()

    position = 12
    while position + 8 <= len(content):
        chunk_type = content[position:position + 4]
        chunk_size = int.from_bytes(content[position + 4:position + 8], "little")
        data_start = position + 8
        data_end = data_start + chunk_size
        if data_end > len(content):
            raise _invalid_image()
        chunk_data = content[data_start:data_end]

        if chunk_type == b"VP8X" and len(chunk_data) >= 10:
            width = 1 + int.from_bytes(chunk_data[4:7], "little")
            height = 1 + int.from_bytes(chunk_data[7:10], "little")
            return width, height
        if (
            chunk_type == b"VP8 "
            and len(chunk_data) >= 10
            and chunk_data[3:6] == b"\x9d\x01\x2a"
        ):
            width = int.from_bytes(chunk_data[6:8], "little") & 0x3FFF
            height = int.from_bytes(chunk_data[8:10], "little") & 0x3FFF
            return width, height
        if chunk_type == b"VP8L" and len(chunk_data) >= 5 and chunk_data[0] == 0x2F:
            bits = int.from_bytes(chunk_data[1:5], "little")
            width = 1 + (bits & 0x3FFF)
            height = 1 + ((bits >> 14) & 0x3FFF)
            return width, height

        position = data_end + (chunk_size & 1)

    raise _invalid_image()


def _inspect_image(image: GeneratedImage) -> tuple[str, int, int]:
    if (
        not isinstance(image, GeneratedImage)
        or not isinstance(image.content, bytes)
        or not image.content
        or not isinstance(image.media_type, str)
    ):
        raise _invalid_image()
    if len(image.content) > MAX_IMAGE_BYTES:
        raise InvalidCampaignImageError(
            f"Campaign images must be no larger than {MAX_IMAGE_BYTES} bytes."
        )

    inspectors = {
        "image/png": _png_dimensions,
        "image/jpeg": _jpeg_dimensions,
        "image/webp": _webp_dimensions,
    }
    inspector = inspectors.get(image.media_type)
    if inspector is None:
        raise _invalid_image()
    width, height = inspector(image.content)
    if (
        width <= 0
        or height <= 0
        or width > MAX_IMAGE_DIMENSION
        or height > MAX_IMAGE_DIMENSION
    ):
        raise InvalidCampaignImageError(
            f"Campaign image dimensions must be between 1 and {MAX_IMAGE_DIMENSION} pixels."
        )
    return image.media_type, width, height


def inspect_generated_image(image: GeneratedImage) -> tuple[str, int, int]:
    return _inspect_image(image)


def _storage_root() -> Path:
    return Path(settings.campaign_image_storage_dir).expanduser().resolve()


def _ensure_under_root(path: Path, root: Path) -> Path:
    resolved = path.resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        raise CampaignImageStorageError("Campaign image storage key is invalid.") from None
    return resolved


def _resolve_storage_key(storage_key: str, campaign_id: int) -> Path:
    if not isinstance(storage_key, str) or "\\" in storage_key:
        raise CampaignImageStorageError("Campaign image storage key is invalid.")
    parts = storage_key.split("/")
    if (
        len(parts) != 2
        or parts[0] != str(campaign_id)
        or not re.fullmatch(r"[0-9a-f]{32}\.(?:png|jpg|webp)", parts[1])
    ):
        raise CampaignImageStorageError("Campaign image storage key is invalid.")
    root = _storage_root()
    return _ensure_under_root(root / parts[0] / parts[1], root)


def _remove_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        raise CampaignImageStorageError(
            "Campaign image file cleanup failed."
        ) from None


def _restore_staged_files(staged_files: list[tuple[Path, Path]]) -> None:
    for original, tombstone in reversed(staged_files):
        if not tombstone.exists():
            continue
        try:
            tombstone.rename(original)
        except OSError:
            raise CampaignImageStorageError(
                "Campaign deletion failed and an image file could not be restored."
            ) from None


def _write_image(
    campaign_id: int,
    content: bytes,
    extension: str,
) -> tuple[str, Path]:
    root = _storage_root()
    root.mkdir(parents=True, exist_ok=True)
    campaign_directory = _ensure_under_root(root / str(campaign_id), root)
    campaign_directory.mkdir(parents=True, exist_ok=True)
    campaign_directory = _ensure_under_root(campaign_directory, root)

    for _ in range(5):
        filename = f"{uuid4().hex}.{extension}"
        storage_key = f"{campaign_id}/{filename}"
        path = _ensure_under_root(campaign_directory / filename, root)
        try:
            with path.open("xb") as image_file:
                image_file.write(content)
        except FileExistsError:
            continue
        except OSError:
            _remove_file(path)
            raise CampaignImageStorageError(
                "Campaign image could not be saved to local storage."
            ) from None
        return storage_key, path
    raise CampaignImageStorageError(
        "Could not allocate a unique campaign image filename."
    )


def save_campaign_image(
    db: Session,
    campaign_id: int,
    image: GeneratedImage,
    *,
    prompt: str | None = None,
) -> CampaignImage:
    if not isinstance(campaign_id, int) or isinstance(campaign_id, bool) or campaign_id <= 0:
        raise CampaignImageStorageError("Campaign ID must be a positive integer.")
    if prompt is not None and (
        not isinstance(prompt, str) or len(prompt) > 2048
    ):
        raise CampaignImageStorageError("Campaign image prompt is invalid.")
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise CampaignNotFoundError("Campaign does not exist.")

    mime_type, width, height = _inspect_image(image)
    extension = _MIME_EXTENSIONS[mime_type]
    storage_key, path = _write_image(campaign_id, image.content, extension)
    record = CampaignImage(
        campaign_id=campaign_id,
        storage_key=storage_key,
        mime_type=mime_type,
        file_size_bytes=len(image.content),
        width=width,
        height=height,
        prompt=prompt.strip() if prompt else None,
        provider="cloudflare",
        model=settings.cloudflare_image_model,
    )
    try:
        db.add(record)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        _remove_file(path)
        raise CampaignImageStorageError(
            "Campaign image metadata could not be saved."
        ) from None
    return record


def get_campaign_image(
    db: Session,
    image_id: int,
    *,
    campaign_id: int | None = None,
) -> StoredCampaignImage | None:
    query = db.query(CampaignImage).filter(CampaignImage.id == image_id)
    if campaign_id is not None:
        query = query.filter(CampaignImage.campaign_id == campaign_id)
    record = query.one_or_none()
    if record is None:
        return None

    path = _resolve_storage_key(record.storage_key, record.campaign_id)
    try:
        if (
            path.stat().st_size != record.file_size_bytes
            or record.file_size_bytes > MAX_IMAGE_BYTES
        ):
            raise CampaignImageStorageError(
                "Stored campaign image does not match its metadata."
            )
        content = path.read_bytes()
    except CampaignImageStorageError:
        raise
    except OSError:
        raise CampaignImageStorageError(
            "Stored campaign image could not be read."
        ) from None
    media_type, width, height = _inspect_image(
        GeneratedImage(content=content, media_type=record.mime_type)
    )
    if (
        len(content) != record.file_size_bytes
        or media_type != record.mime_type
        or width != record.width
        or height != record.height
    ):
        raise CampaignImageStorageError(
            "Stored campaign image does not match its metadata."
        )
    return StoredCampaignImage(metadata=record, content=content)


def delete_campaign_with_images(db: Session, campaign_id: int) -> bool:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise CampaignNotFoundError("Campaign does not exist.")

    image_records = (
        db.query(CampaignImage)
        .filter(CampaignImage.campaign_id == campaign_id)
        .all()
    )
    staged_files: list[tuple[Path, Path]] = []
    try:
        for record in image_records:
            path = _resolve_storage_key(record.storage_key, record.campaign_id)
            if not path.exists():
                continue
            tombstone = path.with_name(f".{uuid4().hex}.deleting")
            try:
                path.rename(tombstone)
            except OSError:
                raise CampaignImageStorageError(
                    "Campaign image could not be prepared for campaign deletion."
                ) from None
            staged_files.append((path, tombstone))
    except CampaignImageStorageError:
        _restore_staged_files(staged_files)
        raise

    try:
        for record in image_records:
            db.delete(record)
        db.delete(campaign)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        _restore_staged_files(staged_files)
        raise CampaignImageStorageError(
            "Campaign and image metadata could not be deleted."
        ) from None

    for _original, tombstone in staged_files:
        _remove_file(tombstone)
    return True


def delete_campaign_image(
    db: Session,
    image_id: int,
    *,
    campaign_id: int | None = None,
) -> bool:
    query = db.query(CampaignImage).filter(CampaignImage.id == image_id)
    if campaign_id is not None:
        query = query.filter(CampaignImage.campaign_id == campaign_id)
    record = query.one_or_none()
    if record is None:
        return False

    path = _resolve_storage_key(record.storage_key, record.campaign_id)
    tombstone: Path | None = None
    if path.exists():
        tombstone = path.with_name(f".{uuid4().hex}.deleting")
        try:
            path.rename(tombstone)
        except OSError:
            raise CampaignImageStorageError(
                "Stored campaign image could not be prepared for deletion."
            ) from None

    try:
        db.delete(record)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        if tombstone is not None:
            try:
                tombstone.rename(path)
            except OSError:
                raise CampaignImageStorageError(
                    "Campaign image deletion failed and file restoration failed."
                ) from None
        raise CampaignImageStorageError(
            "Campaign image metadata could not be deleted."
        ) from None

    if tombstone is not None:
        _remove_file(tombstone)
    return True
