"""Listing photos and video: checking, converting, watermarking and storing uploads.

Every photo is decoded with Pillow and saved again as WebP. That rejects files that only
pretend to be pictures, strips EXIF (phone GPS coordinates) and caps the size. The full-size
picture gets a small «Sauda» watermark in the corner (settings.watermark_text); thumbnails in the
cards stay clean. Video is converted with ffmpeg when it is installed (core of the Docker image).
Files go to a local folder in development or to any S3-compatible storage.
"""
from __future__ import annotations

import io
import logging
import secrets
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from .config import settings

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_SIDE = 1600
THUMB_SIDE = 480
# Refuse decompression bombs: a small file that expands to a huge bitmap.
Image.MAX_IMAGE_PIXELS = 40_000_000


log = logging.getLogger("sauda.media")
FONT = Path(__file__).parents[1] / "static" / "fonts" / "onest-latin-wght-normal.woff2"


@lru_cache(maxsize=16)
def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(str(FONT), size)
    except OSError:  # a Pillow build without WOFF2 support
        return ImageFont.load_default(size)


def watermark_layer(width: int, height: int) -> Image.Image | None:
    """A transparent layer of the picture's size with the mark in the bottom right corner."""
    text = settings.watermark_text.strip()
    if not text:
        return None
    size = max(12, round(min(width, height) * 0.05))
    font = _font(size)
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    l, t, r, b = draw.textbbox((0, 0), text, font=font)
    pad = max(6, size // 2)
    x, y = width - (r - l) - pad - l, height - (b - t) - pad - t
    # white letters with a thin dark outline: readable on light and dark pictures, without hiding the item
    draw.text((x, y), text, font=font, fill=(255, 255, 255, 160), stroke_width=max(1, size // 16),
              stroke_fill=(0, 0, 0, 110))
    return layer


def _marked(img: Image.Image) -> Image.Image:
    layer = watermark_layer(*img.size)
    if layer is None:
        return img
    base = img.convert("RGBA")
    base.alpha_composite(layer)
    return base if img.mode == "RGBA" else base.convert("RGB")


class PhotoError(ValueError):
    """The upload is not an acceptable picture; the message is shown to the user."""


def _encode(img: Image.Image, side: int, mark: bool = False) -> bytes:
    copy = img.copy()
    copy.thumbnail((side, side))
    if mark:
        copy = _marked(copy)
    out = io.BytesIO()
    copy.save(out, "WEBP", quality=82, method=4)
    return out.getvalue()


def process(data: bytes, mark: bool = False) -> tuple[bytes, bytes]:
    """Return (full, thumbnail) WebP bytes, or raise PhotoError. `mark`: watermark on the full picture."""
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
            return _encode(img, MAX_SIDE, mark), _encode(img, THUMB_SIDE)
    except PhotoError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise PhotoError("Файл не похож на изображение") from exc


class Storage(Protocol):
    def put(self, key: str, data: bytes, content_type: str = "image/webp") -> None: ...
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

    def put(self, key: str, data: bytes, content_type: str = "image/webp") -> None:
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

    def put(self, key: str, data: bytes, content_type: str = "image/webp") -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type,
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
    full, thumb = process(data, mark=True)
    name = secrets.token_hex(8)
    key, thumb_key = f"listings/{listing_id}/{name}.webp", f"listings/{listing_id}/{name}_t.webp"
    storage.put(key, full)
    storage.put(thumb_key, thumb)
    return key, thumb_key


# ---------- listing video (one short clip per listing) ----------
# Video is not re-encoded on the server (no ffmpeg in the image), so it is checked by its container instead:
# only MP4/MOV and WebM, a size and length cap, and the location boxes a phone writes into MP4 (©xyz, loci)
# are blanked so the place where it was filmed does not leak, like EXIF GPS for photos.

VIDEO_TYPES = {"mp4": "video/mp4", "webm": "video/webm"}


def _boxes(data: bytes, start: int, end: int):
    """MP4 boxes between start and end: (type, payload_start, box_end)."""
    i = start
    while i + 8 <= end:
        size = int.from_bytes(data[i:i + 4], "big")
        kind = bytes(data[i + 4:i + 8])
        head = 8
        if size == 1 and i + 16 <= end:
            size, head = int.from_bytes(data[i + 8:i + 16], "big"), 16
        elif size == 0:
            size = end - i
        if size < head or i + size > end:
            return
        yield kind, i + head, i + size
        i += size


CONTAINERS = {b"moov", b"udta", b"meta", b"trak", b"mdia", b"minf", b"stbl", b"ilst"}
LOCATION = {b"\xa9xyz", b"loci"}


def _mp4_scan(data: bytearray, start: int, end: int, out: dict) -> None:
    for kind, body, stop in _boxes(data, start, end):
        if kind in LOCATION:
            data[body - 4:body] = b"free"  # a free box is skipped by every player
            data[body:stop] = bytes(stop - body)
        elif kind == b"mvhd" and stop - body >= 20:
            v = data[body]
            if v == 1 and stop - body >= 32:
                scale = int.from_bytes(data[body + 20:body + 24], "big")
                dur = int.from_bytes(data[body + 24:body + 32], "big")
            else:
                scale = int.from_bytes(data[body + 12:body + 16], "big")
                dur = int.from_bytes(data[body + 16:body + 20], "big")
            if scale:
                out["duration"] = dur / scale
        elif kind in CONTAINERS:
            inner = body + 4 if kind == b"meta" else body  # meta is a full box: version and flags first
            _mp4_scan(data, inner, stop, out)


def check_video(data: bytes) -> tuple[bytes, str]:
    """Return (cleaned bytes, extension) or raise PhotoError with a message for the person."""
    if not data:
        raise PhotoError("Пустой файл")
    if len(data) > settings.max_video_mb * 1024 * 1024:
        raise PhotoError(f"Видео больше {settings.max_video_mb} МБ")
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return data, "webm"  # Matroska/WebM: browsers record it; there is no location field in WebM from phones
    if data[4:8] != b"ftyp":
        raise PhotoError("Подходят только MP4, MOV и WebM")
    buf, info = bytearray(data), {}
    _mp4_scan(buf, 0, len(buf), info)
    dur = info.get("duration")
    if dur is None:
        raise PhotoError("Не удалось прочитать видео")
    if dur > settings.max_video_sec + 1:
        raise PhotoError(f"Видео длиннее {settings.max_video_sec} секунд")
    return bytes(buf), "mp4"


def ffmpeg() -> str | None:
    return shutil.which(settings.ffmpeg_path)


VIDEO_SIDE = 1280  # 720p for a horizontal clip


# Untrusted input: the container type is fixed from the checked magic bytes and only local files may be opened,
# so a crafted file cannot make ffmpeg fetch URLs or read other files (HLS/concat tricks).
SAFE_INPUT = ["-protocol_whitelist", "file"]


def _fmt(data: bytes) -> str:
    return "matroska" if data[:4] == b"\x1a\x45\xdf\xa3" else "mov"


def _probe(src: Path, tool: str, fmt: str) -> tuple[int, int, float]:
    """(width, height, seconds) of the first video stream, via ffprobe next to ffmpeg."""
    probe = str(Path(tool).with_name("ffprobe" + Path(tool).suffix))
    r = subprocess.run([probe, "-v", "error", *SAFE_INPUT, "-f", fmt, "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:stream_side_data=rotation:format=duration", "-of", "json", str(src)],
                       capture_output=True, timeout=30, check=True)
    import json

    info = json.loads(r.stdout or b"{}")
    st = (info.get("streams") or [{}])[0]
    w, h = int(st.get("width") or 0), int(st.get("height") or 0)
    rot = next((abs(int(d.get("rotation", 0))) for d in st.get("side_data_list", []) if "rotation" in d), 0)
    if rot in (90, 270):
        w, h = h, w
    return w, h, float((info.get("format") or {}).get("duration") or 0)


def convert_video(data: bytes, tool: str) -> bytes:
    """Any phone clip -> H.264/AAC MP4 up to 1280 px, no metadata (GPS, device), with the watermark, fast start
    for streaming. Raises PhotoError when ffmpeg cannot read it or it is longer than max_video_sec."""
    with tempfile.TemporaryDirectory(prefix="sauda-video-") as tmp:
        src, out, mark = Path(tmp) / "in", Path(tmp) / "out.mp4", Path(tmp) / "mark.png"
        src.write_bytes(data)
        try:
            w, h, dur = _probe(src, tool, _fmt(data))
        except (subprocess.SubprocessError, OSError, ValueError) as exc:
            raise PhotoError("Не удалось прочитать видео") from exc
        if not w or not h:
            raise PhotoError("Не удалось прочитать видео")
        if dur > settings.max_video_sec + 1:
            raise PhotoError(f"Видео длиннее {settings.max_video_sec} секунд")
        k = min(1.0, VIDEO_SIDE / max(w, h))
        ow, oh = max(2, round(w * k / 2) * 2), max(2, round(h * k / 2) * 2)
        cmd = [tool, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *SAFE_INPUT, "-f", _fmt(data), "-i", str(src)]
        layer = watermark_layer(ow, oh)
        if layer is not None:
            layer.save(mark)
            cmd += ["-i", str(mark), "-filter_complex", f"[0:v]scale={ow}:{oh}[v];[v][1:v]overlay=0:0[out]",
                    "-map", "[out]", "-map", "0:a?"]
        else:
            cmd += ["-vf", f"scale={ow}:{oh}", "-map", "0:v:0", "-map", "0:a?"]
        cmd += ["-t", str(settings.max_video_sec), "-map_metadata", "-1", "-map_chapters", "-1",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(out)]
        try:
            subprocess.run(cmd, check=True, timeout=180, capture_output=True)
        except subprocess.TimeoutExpired as exc:
            raise PhotoError("Видео слишком долго обрабатывается, попробуйте файл короче") from exc
        except (subprocess.CalledProcessError, OSError) as exc:
            log.info("ffmpeg refused a video: %s", getattr(exc, "stderr", b"")[-300:] if getattr(exc, "stderr", None) else exc)
            raise PhotoError("Не удалось прочитать видео") from exc
        return out.read_bytes()


def save_video(listing_id: str, data: bytes) -> str:
    """Checks the clip (type, size, length), converts it when ffmpeg is there, stores it. Blocking: run it in a
    thread from async code."""
    clean, ext = check_video(data)
    tool = ffmpeg()
    if tool:
        clean, ext = convert_video(clean, tool), "mp4"
    key = f"listings/{listing_id}/{secrets.token_hex(8)}.{ext}"
    storage.put(key, clean, VIDEO_TYPES[ext])
    return key
