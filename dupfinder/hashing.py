"""Hash- und Vergleichsfunktionen fuer die Duplikaterkennung."""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".bmp", ".dib", ".gif",
    ".tif", ".tiff", ".webp", ".pnm", ".pbm", ".pgm", ".ppm", ".tga", ".ico",
}


def is_image_file(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_EXTENSIONS


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_image(path: Path) -> Image.Image:
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image)
        image.load()
        return image


def image_size(path: Path) -> tuple[int, int]:
    with Image.open(path) as image:
        return image.size


def pixel_sha256(path: Path) -> str:
    """Hash ueber die reinen Pixeldaten (unabhaengig von Metadaten/Compression)."""
    image = load_image(path).convert("RGB")
    return hashlib.sha256(image.tobytes()).hexdigest()


def _dct_matrix(size: int) -> np.ndarray:
    n = np.arange(size)
    k = n.reshape((size, 1))
    matrix = np.cos(np.pi * (2 * n + 1) * k / (2 * size))
    matrix[0, :] = 1.0 / np.sqrt(2.0)
    return matrix * np.sqrt(2.0 / size)


_DCT32 = _dct_matrix(32)


def phash(path: Path, hash_size: int = 16) -> np.ndarray:
    """Perceptual Hash als gepacktes Bit-Array (hash_size * hash_size Bits).

    Robust gegen Skalierung, leichte Kompression und Farbabweichungen.
    """
    image = load_image(path).convert("L").resize((32, 32), Image.LANCZOS)
    pixels = np.asarray(image, dtype=np.float64)
    dct = _DCT32 @ pixels @ _DCT32.T
    low = dct[:hash_size, :hash_size].flatten()[1:]  # DC-Anteil (Helligkeit) ignorieren
    return np.packbits(low > np.median(low))


POPCOUNT = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)


def hamming_distance(a: np.ndarray, b: np.ndarray) -> int:
    return int(POPCOUNT[np.bitwise_xor(a, b)].sum())


def distances_below(hashes: np.ndarray, index: int) -> np.ndarray:
    """Hamming-Distanzen von hashes[index] zu allen folgenden Eintraegen."""
    xor = np.bitwise_xor(hashes[index + 1:], hashes[index])
    return POPCOUNT[xor].sum(axis=1)
