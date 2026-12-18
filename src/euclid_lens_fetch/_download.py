"""Shared streaming download implementation."""

import os
import tempfile
from pathlib import Path

import requests

import warnings


def download_file(
    url: str, destination: Path, *, overwrite: bool, timeout: float
) -> Path:
    if destination.exists() and not overwrite:
        warnings.warn(
            f"File {destination} already exists! Use overwrite=True to replace it."
        )
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)

    with requests.get(url, stream=True, timeout=timeout) as response:
        response.raise_for_status()
        with tempfile.NamedTemporaryFile(
            dir=destination.parent, delete=False
        ) as output:
            temporary = Path(output.name)
            try:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        output.write(chunk)
                output.close()
                if overwrite:
                    os.replace(temporary, destination)
                else:
                    # A hard link prevents another process's file being overwritten.
                    os.link(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)
    return destination
