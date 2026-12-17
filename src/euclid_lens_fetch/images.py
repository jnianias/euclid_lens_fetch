"""Download ECLIPSE per-lens products."""

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Literal
from urllib.parse import quote

import pandas as pd

from ._download import download_file

Product = Literal["fits", "rgb", "vis", "mask", "model"]
DEFAULT_BASE_URL = "https://euclid-eclipse-lenses.org/files"
_PRODUCTS: dict[Product, tuple[str, str]] = {
    "fits": ("dataset/{tile}.fits", "image_data.fits"),
    "rgb": ("results/rgb.png", "rgb.png"),
    "vis": ("results/vis_pix_fit.png", "vis_pix_fit.png"),
    "mask": ("dataset/segmentation/artefact_binary.fits", "artefact_binary_mask.fits"),
    "model": ("results/model.fits", "model.fits"),
}
_SAFE_TILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")


def download_images(
    identifiers: Iterable[str] | pd.DataFrame,
    output_dir: str | Path,
    *,
    products: Iterable[Product] = ("fits",),
    identifier_column: str = "tile_id",
    catalogue: pd.DataFrame | None = None,
    base_url: str = DEFAULT_BASE_URL,
    overwrite: bool = False,
    timeout: float = 30,
) -> dict[str, dict[str, Path]]:
    """Download products by tile ID, or resolve other IDs using a catalogue.

    Returns a mapping of tile IDs to product names and local paths. Downloading
    stops on the first error; previously downloaded files remain in place.
    """
    if isinstance(identifiers, pd.DataFrame):
        ids = identifiers[identifier_column].tolist()
    elif isinstance(identifiers, str):
        raise TypeError("Pass an iterable of identifiers, not a single string")
    else:
        ids = list(identifiers)
    if any(not isinstance(value, str) or not value for value in ids):
        raise ValueError("Identifiers must be non-empty strings")

    if catalogue is not None:
        mapping = catalogue.loc[
            catalogue[identifier_column].isin(ids), [identifier_column, "tile_id"]
        ]
        if identifier_column == "tile_id":
            mapping = mapping.loc[:, ~mapping.columns.duplicated()]
        if mapping[identifier_column].duplicated().any():
            raise ValueError(f"Catalogue has duplicate values in {identifier_column!r}")
        lookup = dict(zip(mapping[identifier_column], mapping["tile_id"]))
        missing = [value for value in ids if value not in lookup]
        if missing:
            raise KeyError(f"Identifiers not found in catalogue: {missing}")
        tiles = [lookup[value] for value in ids]
    else:
        if identifier_column != "tile_id":
            raise ValueError("A catalogue is required to resolve non-tile identifiers")
        tiles = ids
    if any(
        not isinstance(tile, str) or not _SAFE_TILE.fullmatch(tile) for tile in tiles
    ):
        raise ValueError("Each identifier must resolve to a valid, non-empty tile_id")

    if isinstance(products, str):
        raise TypeError("Pass an iterable of product names, not a single string")
    requested = list(dict.fromkeys(products))
    if not requested or any(product not in _PRODUCTS for product in requested):
        raise ValueError(f"products must contain names from {tuple(_PRODUCTS)}")

    results: dict[str, dict[str, Path]] = {}
    for tile in dict.fromkeys(tiles):
        results[tile] = {}
        for product in requested:
            remote, filename = _PRODUCTS[product]
            url = f"{base_url.rstrip('/')}/{quote(tile, safe='')}/{remote.format(tile=quote(tile, safe=''))}?download"
            path = Path(output_dir) / tile / filename
            results[tile][product] = download_file(
                url, path, overwrite=overwrite, timeout=timeout
            )
    return results
