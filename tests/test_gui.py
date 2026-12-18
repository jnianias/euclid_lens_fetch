import json
import os

import pandas as pd
import pytest

from euclid_lens_fetch import _preview_cache
from euclid_lens_fetch._preview_cache import (
    cache_size,
    clear_cache,
    download_preview,
    preview_path,
    trim_cache,
)
from euclid_lens_fetch.gui import filter_catalogue, load_selection, save_selection


@pytest.fixture
def catalogue():
    return pd.DataFrame(
        {
            "unique_identifier": ["A", "B", "C"],
            "tile_id": ["TileA", "TileB", None],
            "grade": ["A", "B", "A"],
            "inspection_consensus_75": ["Success", "Failure", "Success"],
            "score": [2.9, 2.0, None],
            "source_light_effective_radius": [0.05, 0.2, None],
        }
    )


def test_filters_match_and_exclude_missing_measurements(catalogue):
    filtered = filter_catalogue(
        catalogue, grades=["A"], inspection="Success", min_score=2.5, max_radius=0.1
    )
    assert filtered["unique_identifier"].tolist() == ["A"]
    assert filter_catalogue(catalogue)["unique_identifier"].tolist() == ["A", "B", "C"]
    assert filter_catalogue(catalogue, identifier="tileb")[
        "unique_identifier"
    ].tolist() == ["B"]
    assert filter_catalogue(catalogue, identifier="[").empty


def test_selection_persists_and_invalid_files_are_rejected(tmp_path):
    path = tmp_path / "workspace" / "selection.json"
    assert load_selection(path) == set()
    save_selection(path, {"B", "A"})
    assert json.loads(path.read_text()) == ["A", "B"]
    assert load_selection(path) == {"A", "B"}
    path.write_text('{"selected": ["A"]}')
    with pytest.raises(ValueError, match="Invalid selection"):
        load_selection(path)


def test_thumbnail_download_reuse_and_url(tmp_path, monkeypatch):
    calls = []

    def download(url, path, *, overwrite, timeout):
        calls.append(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"thumbnail")
        return path

    monkeypatch.setattr(_preview_cache, "download_file", download)
    thumb = download_preview(tmp_path, "Tile1", "thumbnail", 100)
    assert calls == ["https://euclid-eclipse-lenses.org/thumbs/Tile1.jpg"]
    assert thumb.read_bytes() == b"thumbnail"
    assert download_preview(tmp_path, "Tile1", "thumbnail", 100) == thumb
    assert len(calls) == 1
    with pytest.raises(ValueError, match="Invalid tile ID"):
        preview_path(tmp_path, "../bad", "thumbnail")


def test_cache_eviction_clear_and_legacy_full_image(tmp_path):
    root = tmp_path / "previews"
    old = preview_path(root, "Tile1", "full")
    old.parent.mkdir(parents=True)
    old.write_bytes(b"old")
    thumb = preview_path(root, "Tile2", "thumbnail")
    thumb.parent.mkdir()
    thumb.write_bytes(b"new")
    selection = tmp_path / "selection.json"
    selection.write_text('["id1"]')
    unrelated = old.parent / "other.txt"
    unrelated.write_text("keep")
    os.utime(old, (1, 1))
    os.utime(thumb, (2, 2))
    assert cache_size(root) == 6
    trim_cache(root, 3)
    assert not old.exists()
    assert thumb.exists()
    old.write_bytes(b"old")
    os.utime(old, (1, 1))
    assert download_preview(root, "Tile1", "full", 6) == old
    trim_cache(root, 3)
    assert old.exists()
    assert not thumb.exists()
    clear_cache(root)
    assert not old.exists()
    assert selection.read_text() == '["id1"]'
    assert unrelated.read_text() == "keep"


def test_oversized_download_is_removed(tmp_path, monkeypatch):
    def download(url, path, *, overwrite, timeout):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"too large")
        return path

    monkeypatch.setattr(_preview_cache, "download_file", download)
    with pytest.raises(ValueError, match="exceeds the preview cache limit"):
        download_preview(tmp_path, "Tile1", "thumbnail", 1)
    assert cache_size(tmp_path) == 0


def test_full_figure_download_then_reuse(tmp_path, monkeypatch):
    calls = []

    def download_images(tiles, root, *, products):
        calls.append((tiles, products))
        path = preview_path(root, tiles[0], "full")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"full figure")

    monkeypatch.setattr(_preview_cache, "download_images", download_images)
    path = download_preview(tmp_path, "Tile1", "full", 100)
    assert path.read_bytes() == b"full figure"
    assert download_preview(tmp_path, "Tile1", "full", 100) == path
    assert calls == [(["Tile1"], ("rgb",))]
