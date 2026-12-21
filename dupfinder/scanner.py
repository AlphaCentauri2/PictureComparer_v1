"""Ordner scannen, Duplikatgruppen bilden und Dateien verschieben."""
from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from .hashing import (
    distances_below,
    file_sha256,
    hamming_distance,
    image_size,
    is_image_file,
    phash,
    pixel_sha256,
)

MODE_FILE = "file"
MODE_PIXEL = "pixel"
MODE_PHASH = "phash"

MODE_LABELS = {
    MODE_FILE: "Exakt (Datei-Inhalt per SHA-256)",
    MODE_PIXEL: "Pixelgenau (Bilddaten, Metadaten egal)",
    MODE_PHASH: "Aehnliche Bilder (pHash mit Schwellwert)",
}

ProgressCallback = Callable[[int, int, str], None]


@dataclass
class ImageInfo:
    path: Path
    size_bytes: int = 0
    width: int = 0
    height: int = 0
    file_hash: str = ""
    pixel_hash: str = ""
    phash: np.ndarray | None = None
    error: str = ""


@dataclass
class DuplicateGroup:
    number: int
    items: list[ImageInfo] = field(default_factory=list)
    max_distance: int = 0


def iter_image_files(root: Path, recursive: bool) -> list[Path]:
    iterator = root.rglob("*") if recursive else root.glob("*")
    return sorted(p for p in iterator if p.is_file() and is_image_file(p))


def _analyze(path: Path, mode: str) -> ImageInfo:
    info = ImageInfo(path=path)
    try:
        info.size_bytes = path.stat().st_size
        if mode == MODE_FILE:
            info.file_hash = file_sha256(path)
            info.width, info.height = image_size(path)
        elif mode == MODE_PIXEL:
            info.pixel_hash = pixel_sha256(path)
            info.width, info.height = image_size(path)
        else:
            info.phash = phash(path)
            info.width, info.height = image_size(path)
    except Exception as exc:  # defekte/nicht lesbare Dateien ueberspringen
        info.error = str(exc)
    return info


def _groups_from_keys(infos: list[ImageInfo], key) -> list[DuplicateGroup]:
    buckets: dict[tuple, list[ImageInfo]] = {}
    for info in infos:
        if info.error:
            continue
        buckets.setdefault(key(info), []).append(info)
    groups = [items for items in buckets.values() if len(items) > 1]
    groups.sort(key=lambda items: str(items[0].path))
    return [DuplicateGroup(number=i + 1, items=items) for i, items in enumerate(groups)]


def _groups_by_phash(infos: list[ImageInfo], threshold: int,
                     progress: ProgressCallback | None,
                     cancel) -> list[DuplicateGroup]:
    usable = [info for info in infos if not info.error and info.phash is not None]
    total = len(usable)
    if total < 2:
        return []
    hashes = np.stack([info.phash for info in usable])
    parent = list(range(total))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(total):
        if cancel is not None and cancel.is_set():
            break
        if progress:
            progress(i, total, f"Vergleiche Bild {i + 1} von {total}")
        distances = distances_below(hashes, i)
        for offset in np.nonzero(distances <= threshold)[0]:
            j = i + 1 + int(offset)
            ri, rj = find(i), find(j)
            if ri != rj:
                parent[ri] = rj

    clusters: dict[int, list[ImageInfo]] = {}
    for i, info in enumerate(usable):
        clusters.setdefault(find(i), []).append(info)
    groups = [items for items in clusters.values() if len(items) > 1]
    groups.sort(key=lambda items: str(items[0].path))
    result = []
    for i, items in enumerate(groups):
        distances = [
            hamming_distance(items[a].phash, items[b].phash)
            for a in range(len(items)) for b in range(a + 1, len(items))
        ]
        result.append(DuplicateGroup(
            number=i + 1, items=items, max_distance=max(distances, default=0)))
    return result


def find_duplicates(root: Path, recursive: bool, mode: str, threshold: int = 6,
                    progress: ProgressCallback | None = None,
                    cancel=None) -> tuple[list[DuplicateGroup], list[ImageInfo]]:
    """Liefert (Duplikatgruppen, fehlerhafte Dateien)."""
    files = iter_image_files(root, recursive)
    total = len(files)
    infos: list[ImageInfo] = []
    for index, path in enumerate(files):
        if cancel is not None and cancel.is_set():
            break
        if progress:
            progress(index, total, f"Analysiere {path.name}")
        infos.append(_analyze(path, mode))
    errors = [info for info in infos if info.error]

    if mode == MODE_FILE:
        groups = _groups_from_keys(infos, lambda info: info.file_hash)
    elif mode == MODE_PIXEL:
        groups = _groups_from_keys(
            infos, lambda info: (info.width, info.height, info.pixel_hash))
    else:
        groups = _groups_by_phash(infos, threshold, progress, cancel)
    if progress:
        progress(total, total, "Fertig")
    return groups, errors


def unique_destination(dest: Path) -> Path:
    if not dest.exists():
        return dest
    counter = 1
    while True:
        candidate = dest.with_name(f"{dest.stem}_dup{counter}{dest.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def move_files(paths: list[Path], source_root: Path, dest_root: Path,
               preserve_structure: bool = True,
               progress: Callable[[int, int], None] | None = None
               ) -> tuple[list[tuple[Path, Path]], list[str]]:
    """Verschiebt Dateien und gibt (verschobene Paare, Fehlermeldungen) zurueck."""
    moved: list[tuple[Path, Path]] = []
    errors: list[str] = []
    dest_root.mkdir(parents=True, exist_ok=True)
    for index, path in enumerate(paths):
        try:
            if preserve_structure:
                try:
                    relative = path.parent.relative_to(source_root)
                except ValueError:
                    relative = Path()
                target_dir = dest_root / relative
            else:
                target_dir = dest_root
            target_dir.mkdir(parents=True, exist_ok=True)
            target = unique_destination(target_dir / path.name)
            shutil.move(str(path), str(target))
            moved.append((path, target))
        except OSError as exc:
            errors.append(f"{path}: {exc}")
        if progress:
            progress(index + 1, len(paths))
    return moved, errors
