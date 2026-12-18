"""Bounded cache for GUI thumbnails and full ECLIPSE RGB figures."""

import os
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from ._download import download_file
from .images import _SAFE_TILE, download_images

PreviewKind = Literal["thumbnail", "full"]
THUMBNAIL_BASE_URL = "https://euclid-eclipse-lenses.org/thumbs"
_FILENAMES: dict[PreviewKind, str] = {"thumbnail": "thumbnail.jpg", "full": "rgb.png"}


def preview_path(root: Path, tile: str, kind: PreviewKind) -> Path:
    if not isinstance(tile, str) or not _SAFE_TILE.fullmatch(tile):
        raise ValueError(f"Invalid tile ID: {tile!r}")
    return root / tile / _FILENAMES[kind]


def cache_files(root: Path) -> list[Path]:
    if not root.exists():
        return []
    files = []
    for directory in root.iterdir():
        if directory.is_symlink() or not directory.is_dir():
            continue
        if not _SAFE_TILE.fullmatch(directory.name):
            continue
        for name in _FILENAMES.values():
            path = directory / name
            if not path.is_symlink() and path.is_file():
                files.append(path)
    return files


def cache_size(root: Path) -> int:
    return sum(path.stat().st_size for path in cache_files(root))


def trim_cache(root: Path, limit: int, *, keep: Path | None = None) -> None:
    """Evict least recently used cached files until their total fits the limit."""
    files = sorted(cache_files(root), key=lambda path: path.stat().st_mtime_ns)
    total = sum(path.stat().st_size for path in files)
    for path in files:
        if total <= limit:
            break
        if path == keep:
            continue
        total -= path.stat().st_size
        path.unlink()


def clear_cache(root: Path) -> None:
    """Remove only managed preview files, leaving selection and other files alone."""
    for path in cache_files(root):
        path.unlink()


def download_preview(root: Path, tile: str, kind: PreviewKind, limit: int) -> Path:
    path = preview_path(root, tile, kind)
    if not path.is_file():
        if kind == "thumbnail":
            url = f"{THUMBNAIL_BASE_URL}/{quote(tile, safe='')}.jpg"
            download_file(url, path, overwrite=False, timeout=30)
        else:
            download_images([tile], root, products=("rgb",))
    size = path.stat().st_size
    if size > limit:
        path.unlink()
        raise ValueError(
            f"{kind.capitalize()} for {tile} exceeds the preview cache limit"
        )
    os.utime(path, None)
    trim_cache(root, limit, keep=path)
    return path
