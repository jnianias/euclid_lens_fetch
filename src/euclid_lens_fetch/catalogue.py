"""Download, read and search ECLIPSE catalogue tables."""

from collections.abc import Iterable
from pathlib import Path
from zipfile import ZipFile

import pandas as pd

from ._download import download_file

DEFAULT_CATALOGUE_URL = (
    "https://euclid-eclipse-lenses.org/files/_release/"
    "dr1_v5_northup/csv/catalogue_csvs.zip?download"
)
DEFAULT_TABLE = "dr1_catalogue_15072_master.csv"


def download_catalogue(
    destination: str | Path = "catalogue_csvs.zip",
    *,
    url: str = DEFAULT_CATALOGUE_URL,
    overwrite: bool = False,
    timeout: float = 30,
) -> Path:
    """Download a catalogue archive without extracting it."""
    return download_file(url, Path(destination), overwrite=overwrite, timeout=timeout)


def load_catalogue(
    archive: str | Path, *, table: str = DEFAULT_TABLE, **read_csv_options: object
) -> pd.DataFrame:
    """Read a CSV from a downloaded ZIP, selected by full member path or basename."""
    with ZipFile(archive) as zipped:
        names = [name for name in zipped.namelist() if not name.endswith("/")]
        matches = [name for name in names if name == table]
        if not matches:
            matches = [name for name in names if Path(name).name == table]
        if len(matches) != 1:
            raise ValueError(
                f"Expected one archive member matching {table!r}, found {len(matches)}"
            )
        with zipped.open(matches[0]) as csv_file:
            return pd.read_csv(csv_file, **read_csv_options)


def find_lenses(
    catalogue: pd.DataFrame,
    identifiers: Iterable[str],
    *,
    column: str = "unique_identifier",
) -> pd.DataFrame:
    """Find catalogue rows by identifier; raise if an identifier is not present."""
    if isinstance(identifiers, str):
        raise TypeError("Pass an iterable of identifiers, not a single string")
    ids = list(identifiers)
    if any(not isinstance(value, str) or not value for value in ids):
        raise ValueError("Identifiers must be non-empty strings")
    selected = catalogue.loc[catalogue[column].isin(ids)].copy()
    found = set(selected[column])
    missing = list(dict.fromkeys(value for value in ids if value not in found))
    if missing:
        raise KeyError(f"Identifiers not found in {column!r}: {missing}")
    return selected
