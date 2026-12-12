"""Perceptual photo hashes: copies of someone else's photos (concept: moderation) and search by photo (BOT-006).

dHash: the picture is shrunk to 9x8 greyscale and each bit says whether a pixel is brighter than its right
neighbour. Resizing, recompression and small edits keep most bits; the Hamming distance compares two photos.
Stored as a signed 64-bit number. Matching runs in Python over all hashes, which is fine for the pilot;
with hundreds of thousands of photos move it to a BK-tree or to the search index.
"""
from __future__ import annotations

import io

from PIL import Image, ImageOps

COPY = 5     # at most this many differing bits: the same photo
SIMILAR = 12  # for search by photo: looks alike


def dhash(data: bytes) -> int | None:
    try:
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img).convert("L").resize((9, 8), Image.Resampling.LANCZOS)
            px = list(img.getdata())
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (px[row * 9 + col] > px[row * 9 + col + 1])
    return bits - (1 << 64) if bits >= 1 << 63 else bits  # fits a signed BIGINT


def distance(a: int, b: int) -> int:
    return ((a ^ b) & ((1 << 64) - 1)).bit_count()
