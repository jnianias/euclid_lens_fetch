import json

import pandas as pd
import pytest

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
