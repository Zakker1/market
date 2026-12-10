"""Listing photos: checking, cleaning and storing uploaded images.

Every upload is decoded with Pillow and saved again as WebP. That rejects files that only
pretend to be pictures, strips EXIF (phone GPS coordinates) and caps the size.
Files go to a local folder in development or to any S3-compatible storage.
"""
from __future__ import annotations

import io
import secrets
from pathlib import Path
from typing import Protocol

from PIL import Image, ImageOps, UnidentifiedImageError

from .config import settings

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_SIDE = 1600
THUMB_SIDE = 480
# Refuse decompression bombs: a small file that expands to a huge bitmap.
Image.MAX_IMAGE_PIXELS = 40_000_000


class PhotoError(ValueError):
    """The upload is not an acceptable picture; the message is shown to the user."""


def _encode(img: Image.Image, side: int) -> bytes:
    copy = img.copy()
    copy.thumbnail((side, side))
    out = io.BytesIO()
    copy.save(out, "WEBP", quality=82, method=4)
    return out.getvalue()


def process(data: bytes) -> tuple[bytes, bytes]:
    """Return (full, thumbnail) WebP bytes, or raise PhotoError."""
    if not data:
        raise PhotoError("Пустой файл")
    if len(data) > settings.max_photo_mb * 1024 * 1024:
        raise PhotoError(f"Фото больше {settings.max_photo_mb} МБ")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format not in ALLOWED_FORMATS:
                raise PhotoError("Подходят только JPEG, PNG и WebP")
            probe.verify()
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
            return _encode(img, MAX_SIDE), _encode(img, THUMB_SIDE)
    except PhotoError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise PhotoError("Файл не похож на изображение") from exc


class Storage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def delete(self, key: str) -> None: ...
    def url(self, key: str) -> str: ...


class LocalStorage:
    def __init__(self, root: Path, public_prefix: str = "/media"):
        self.root = root
        self.prefix = public_prefix

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root.resolve()):
            raise ValueError("bad media key")
        return path

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def url(self, key: str) -> str:
        return f"{self.prefix}/{key}"


class S3Storage:
    def __init__(self):
        import boto3  # imported lazily: not needed for local runs and tests

        self.bucket = settings.s3_bucket
        self.client = boto3.client(
            "s3", endpoint_url=settings.s3_endpoint or None, region_name=settings.s3_region,
            aws_access_key_id=settings.s3_access_key or None, aws_secret_access_key=settings.s3_secret_key or None,
        )
        self.public = (settings.s3_public_url or f"{settings.s3_endpoint}/{self.bucket}").rstrip("/")

    def ensure_bucket(self) -> None:
        names = {b["Name"] for b in self.client.list_buckets().get("Buckets", [])}
        if self.bucket not in names:
            self.client.create_bucket(Bucket=self.bucket)

    def put(self, key: str, data: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType="image/webp",
                               CacheControl="public, max-age=31536000, immutable")

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def url(self, key: str) -> str:
        return f"{self.public}/{key}"


def _make_storage() -> Storage:
    if settings.media_backend == "s3":
        return S3Storage()
    return LocalStorage(Path(settings.media_dir))


storage: Storage = _make_storage()


def save(listing_id: str, data: bytes) -> tuple[str, str]:
    """Check, convert and store a photo. Returns (key, thumb_key)."""
    full, thumb = process(data)
    name = secrets.token_hex(8)
    key, thumb_key = f"listings/{listing_id}/{name}.webp", f"listings/{listing_id}/{name}_t.webp"
    storage.put(key, full)
    storage.put(thumb_key, thumb)
    return key, thumb_key
