import re
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import SocialPost, SocialPostImage
from app.services.campaign_image_storage import InvalidCampaignImageError, inspect_generated_image
from app.services.image_generation import GeneratedImage, MAX_IMAGE_BYTES

_MIME_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
}


class SocialPostImageStorageError(Exception):
    pass


class SocialPostNotFoundError(SocialPostImageStorageError):
    pass


class InvalidSocialPostImageError(SocialPostImageStorageError):
    pass


@dataclass(frozen=True)
class StoredSocialPostImage:
    metadata: SocialPostImage
    content: bytes


def _storage_root() -> Path:
    return Path(settings.social_post_image_storage_dir).expanduser().resolve()


def _ensure_under_root(path: Path, root: Path) -> Path:
    resolved = path.resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        raise SocialPostImageStorageError("Social post image storage key is invalid.") from None
    return resolved


def _resolve_storage_key(storage_key: str, social_post_id: int) -> Path:
    if not isinstance(storage_key, str) or "\\" in storage_key:
        raise SocialPostImageStorageError("Social post image storage key is invalid.")
    parts = storage_key.split("/")
    if (
        len(parts) != 2
        or parts[0] != str(social_post_id)
        or not re.fullmatch(r"[0-9a-f]{32}\.(?:png|jpg|webp)", parts[1])
    ):
        raise SocialPostImageStorageError("Social post image storage key is invalid.")
    root = _storage_root()
    return _ensure_under_root(root / parts[0] / parts[1], root)


def _remove_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        raise SocialPostImageStorageError(
            "Social post image file cleanup failed."
        ) from None


def _write_image(
    social_post_id: int,
    content: bytes,
    extension: str,
) -> tuple[str, Path]:
    root = _storage_root()
    try:
        root.mkdir(parents=True, exist_ok=True)
        post_directory = _ensure_under_root(root / str(social_post_id), root)
        post_directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise SocialPostImageStorageError(
            "Social post image storage directory could not be created."
        ) from None
    post_directory = _ensure_under_root(post_directory, root)

    for _ in range(5):
        filename = f"{uuid4().hex}.{extension}"
        storage_key = f"{social_post_id}/{filename}"
        path = _ensure_under_root(post_directory / filename, root)
        try:
            with path.open("xb") as image_file:
                image_file.write(content)
        except FileExistsError:
            continue
        except OSError:
            _remove_file(path)
            raise SocialPostImageStorageError(
                "Social post image could not be saved to local storage."
            ) from None
        return storage_key, path
    raise SocialPostImageStorageError(
        "Could not allocate a unique social post image filename."
    )


def save_social_post_image(
    db: Session,
    social_post_id: int,
    image: GeneratedImage,
    *,
    prompt: str | None = None,
) -> SocialPostImage:
    if (
        not isinstance(social_post_id, int)
        or isinstance(social_post_id, bool)
        or social_post_id <= 0
    ):
        raise SocialPostImageStorageError("Social post ID must be a positive integer.")
    if prompt is not None and (not isinstance(prompt, str) or len(prompt) > 2048):
        raise SocialPostImageStorageError("Social post image prompt is invalid.")
    if db.get(SocialPost, social_post_id) is None:
        raise SocialPostNotFoundError("Social post does not exist.")

    try:
        mime_type, width, height = inspect_generated_image(image)
    except InvalidCampaignImageError as exc:
        raise InvalidSocialPostImageError(str(exc)) from exc
    extension = _MIME_EXTENSIONS[mime_type]
    storage_key, path = _write_image(social_post_id, image.content, extension)
    record = SocialPostImage(
        social_post_id=social_post_id,
        storage_key=storage_key,
        mime_type=mime_type,
        file_size_bytes=len(image.content),
        width=width,
        height=height,
        prompt=prompt.strip() if prompt else None,
        provider="cloudflare",
        model=settings.cloudflare_image_model,
        is_selected=False,
    )
    try:
        db.add(record)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        _remove_file(path)
        raise SocialPostImageStorageError(
            "Social post image metadata could not be saved."
        ) from None
    db.refresh(record)
    return record


def get_social_post_image(
    db: Session,
    image_id: int,
    *,
    social_post_id: int,
) -> StoredSocialPostImage | None:
    record = (
        db.query(SocialPostImage)
        .filter(
            SocialPostImage.id == image_id,
            SocialPostImage.social_post_id == social_post_id,
        )
        .one_or_none()
    )
    if record is None:
        return None

    path = _resolve_storage_key(record.storage_key, record.social_post_id)
    try:
        if path.stat().st_size != record.file_size_bytes or record.file_size_bytes > MAX_IMAGE_BYTES:
            raise SocialPostImageStorageError(
                "Stored social post image does not match its metadata."
            )
        content = path.read_bytes()
    except SocialPostImageStorageError:
        raise
    except OSError:
        raise SocialPostImageStorageError(
            "Stored social post image could not be read."
        ) from None
    try:
        mime_type, width, height = inspect_generated_image(
            GeneratedImage(content=content, media_type=record.mime_type)
        )
    except InvalidCampaignImageError as exc:
        raise SocialPostImageStorageError(
            "Stored social post image does not match its metadata."
        ) from exc
    if (
        len(content) != record.file_size_bytes
        or mime_type != record.mime_type
        or width != record.width
        or height != record.height
    ):
        raise SocialPostImageStorageError(
            "Stored social post image does not match its metadata."
        )
    return StoredSocialPostImage(metadata=record, content=content)


def select_social_post_image(
    db: Session,
    image_id: int,
    *,
    social_post_id: int,
) -> SocialPostImage | None:
    record = (
        db.query(SocialPostImage)
        .filter(
            SocialPostImage.id == image_id,
            SocialPostImage.social_post_id == social_post_id,
        )
        .one_or_none()
    )
    if record is None:
        return None
    try:
        (
            db.query(SocialPostImage)
            .filter(
                SocialPostImage.social_post_id == social_post_id,
                SocialPostImage.id != image_id,
            )
            .update(
                {SocialPostImage.is_selected: False},
                synchronize_session=False,
            )
        )
        record.is_selected = True
        db.commit()
        db.refresh(record)
    except SQLAlchemyError:
        db.rollback()
        raise SocialPostImageStorageError(
            "Social post image selection could not be saved."
        ) from None
    return record


def _stage_file(path: Path) -> Path | None:
    if not path.exists():
        return None
    tombstone = path.with_name(f".{uuid4().hex}.deleting")
    try:
        path.rename(tombstone)
    except OSError:
        raise SocialPostImageStorageError(
            "Social post image could not be prepared for deletion."
        ) from None
    return tombstone


def _restore_staged_files(staged_files: list[tuple[Path, Path]]) -> None:
    for original, tombstone in reversed(staged_files):
        if not tombstone.exists():
            continue
        try:
            tombstone.rename(original)
        except OSError:
            raise SocialPostImageStorageError(
                "Social post deletion failed and an image file could not be restored."
            ) from None


def _delete_records_and_files(
    db: Session,
    records: list[SocialPostImage],
    post: SocialPost,
    *,
    delete_post: bool,
) -> None:
    staged_files: list[tuple[Path, Path]] = []
    try:
        for record in records:
            path = _resolve_storage_key(record.storage_key, record.social_post_id)
            tombstone = _stage_file(path)
            if tombstone is not None:
                staged_files.append((path, tombstone))
    except SocialPostImageStorageError:
        _restore_staged_files(staged_files)
        raise

    try:
        for record in records:
            db.delete(record)
        if delete_post:
            db.delete(post)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        _restore_staged_files(staged_files)
        raise SocialPostImageStorageError(
            "Social post and image metadata could not be deleted."
        ) from None

    for _original, tombstone in staged_files:
        _remove_file(tombstone)


def delete_social_post_image(
    db: Session,
    image_id: int,
    *,
    social_post_id: int,
) -> bool:
    record = (
        db.query(SocialPostImage)
        .filter(
            SocialPostImage.id == image_id,
            SocialPostImage.social_post_id == social_post_id,
        )
        .one_or_none()
    )
    if record is None:
        return False
    post = db.get(SocialPost, social_post_id)
    if post is None:
        raise SocialPostNotFoundError("Social post does not exist.")
    _delete_records_and_files(db, [record], post, delete_post=False)
    return True


def delete_social_post_with_images(db: Session, social_post_id: int) -> bool:
    post = db.get(SocialPost, social_post_id)
    if post is None:
        return False
    records = (
        db.query(SocialPostImage)
        .filter(SocialPostImage.social_post_id == social_post_id)
        .all()
    )
    _delete_records_and_files(db, records, post, delete_post=True)
    return True
