from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest
import requests
from astropy.io import fits
from astropy.wcs import WCS

from euclid_lens_fetch import (
    download_catalogue,
    download_images,
    find_lenses,
    load_catalogue,
    subtract_lens,
)


class Response:
    def __init__(self, content=b"data", error=None):
        self.content = content
        self.error = error

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def raise_for_status(self):
        if self.error:
            raise self.error

    def iter_content(self, chunk_size):
        yield self.content


def test_catalogue_archive_search_and_custom_url(tmp_path, monkeypatch):
    source = tmp_path / "source.zip"
    with ZipFile(source, "w") as archive:
        archive.writestr(
            "release/csv/dr1_catalogue_15072_master.csv",
            "unique_identifier,tile_id,grade\nid1,Tile1,A\nid2,Tile2,B\n",
        )
        archive.writestr("release/csv/other.csv", "x\n3\n")
    urls = []

    def get(url, **kwargs):
        urls.append(url)
        return Response(source.read_bytes())

    monkeypatch.setattr(requests, "get", get)
    archive = download_catalogue(
        tmp_path / "catalogue.zip", url="https://example.org/new.zip"
    )
    assert urls == ["https://example.org/new.zip"]
    table = load_catalogue(archive)
    assert find_lenses(table, ["id2"])["tile_id"].tolist() == ["Tile2"]
    assert load_catalogue(archive, table="other.csv")["x"].tolist() == [3]
    with pytest.raises(KeyError, match="missing"):
        find_lenses(table, ["missing"])
    with pytest.raises(ValueError, match="found 0"):
        load_catalogue(archive, table="missing.csv")
    original = archive.read_bytes()
    with pytest.warns(UserWarning, match="already exists"):
        assert download_catalogue(archive) == archive
    assert archive.read_bytes() == original
    assert urls == ["https://example.org/new.zip"]


def test_download_products_and_resolve_dataframe(tmp_path, monkeypatch):
    urls = []

    def get(url, **kwargs):
        urls.append(url)
        return Response(url.encode())

    monkeypatch.setattr(requests, "get", get)
    catalogue = pd.DataFrame({"unique_identifier": ["id1"], "tile_id": ["Tile1"]})
    result = download_images(
        pd.DataFrame({"unique_identifier": ["id1", "id1"]}),
        tmp_path,
        identifier_column="unique_identifier",
        catalogue=catalogue,
        base_url="https://example.org/files/",
        products=("fits", "rgb", "vis", "mask", "model"),
    )
    assert len(urls) == 5
    assert urls == [
        "https://example.org/files/Tile1/dataset/Tile1.fits?download",
        "https://example.org/files/Tile1/results/rgb.png?download",
        "https://example.org/files/Tile1/results/vis_pix_fit.png?download",
        "https://example.org/files/Tile1/dataset/segmentation/artefact_binary.fits?download",
        "https://example.org/files/Tile1/results/model.fits?download",
    ]
    assert result["Tile1"]["fits"].read_bytes() == urls[0].encode()
    assert result["Tile1"]["model"] == tmp_path / "Tile1" / "model.fits"
    with pytest.warns(UserWarning, match="already exists"):
        reused = download_images(["Tile1"], tmp_path)
    assert reused["Tile1"]["fits"] == result["Tile1"]["fits"]
    assert reused["Tile1"]["fits"].read_bytes() == urls[0].encode()
    assert len(urls) == 5
    download_images(["Tile1"], tmp_path, overwrite=True)
    assert len(urls) == 6
    assert reused["Tile1"]["fits"].read_bytes() == urls[-1].encode()


def test_invalid_identifiers_and_download_failure(tmp_path, monkeypatch):
    catalogue = pd.DataFrame(
        {"unique_identifier": ["id1", "id2"], "tile_id": ["Tile1", None]}
    )
    with pytest.raises(ValueError, match="valid"):
        download_images(["../bad"], tmp_path)
    with pytest.raises(ValueError, match="valid"):
        download_images(
            ["id2"],
            tmp_path,
            catalogue=catalogue,
            identifier_column="unique_identifier",
        )
    with pytest.raises(KeyError, match="missing"):
        download_images(
            ["missing"],
            tmp_path,
            catalogue=catalogue,
            identifier_column="unique_identifier",
        )
    with pytest.raises(ValueError, match="duplicate"):
        download_images(
            ["id1"],
            tmp_path,
            identifier_column="unique_identifier",
            catalogue=pd.concat([catalogue, catalogue.iloc[[0]]]),
        )
    monkeypatch.setattr(
        requests, "get", lambda *a, **k: Response(error=requests.HTTPError("404"))
    )
    with pytest.raises(requests.HTTPError):
        download_images(["Tile1"], tmp_path)
    assert not (tmp_path / "Tile1" / "image_data.fits").exists()


def test_interrupted_download_preserves_existing_file(tmp_path, monkeypatch):
    class Interrupted(Response):
        def iter_content(self, chunk_size):
            yield b"partial"
            raise requests.ConnectionError("interrupted")

    destination = tmp_path / "catalogue.zip"
    destination.write_bytes(b"original")
    monkeypatch.setattr(requests, "get", lambda *a, **k: Interrupted())
    with pytest.raises(requests.ConnectionError):
        download_catalogue(destination, overwrite=True)
    assert destination.read_bytes() == b"original"
    assert list(tmp_path.iterdir()) == [destination]


def wcs_header():
    wcs = WCS(naxis=2)
    wcs.wcs.crpix = [1, 1]
    wcs.wcs.cdelt = [-0.0001, 0.0001]
    wcs.wcs.crval = [10, 20]
    wcs.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    return wcs.to_header()


def make_fits(path: Path, name: str, data: np.ndarray, header=None):
    fits.HDUList(
        [
            fits.PrimaryHDU(),
            fits.ImageHDU(data=data, header=header or wcs_header(), name=name),
        ]
    ).writeto(path)


def test_subtracts_lens_only_and_preserves_wcs(tmp_path):
    image = tmp_path / "image.fits"
    model = tmp_path / "model.fits"
    output = tmp_path / "residual.fits"
    make_fits(image, "VIS_BGSUB", np.array([[10.0, 8.0], [3.0, 1.0]]))
    make_fits(model, "VIS_GALAXY_0", np.array([[4.0, 2.0], [0.0, 0.0]]))
    assert subtract_lens(image, model, output) == output
    np.testing.assert_array_equal(fits.getdata(output), [[6, 6], [3, 1]])
    assert fits.getheader(output)["CTYPE1"] == "RA---TAN"
    with pytest.raises(OSError):
        subtract_lens(image, model, output)
    with pytest.raises(ValueError, match="different"):
        subtract_lens(image, model, image, overwrite=True)


def test_subtraction_rejects_misaligned_or_missing_models(tmp_path):
    image, model = tmp_path / "image.fits", tmp_path / "model.fits"
    make_fits(image, "VIS_BGSUB", np.ones((2, 2)))
    header = wcs_header()
    header["CRVAL1"] += 1
    make_fits(model, "VIS_GALAXY_0", np.ones((2, 2)), header)
    with pytest.raises(ValueError, match="WCS do not match"):
        subtract_lens(image, model, tmp_path / "result.fits")
    with pytest.raises(KeyError):
        subtract_lens(image, model, tmp_path / "result.fits", band="NIR_Y")

    model.unlink()
    make_fits(model, "VIS_GALAXY_0", np.ones((3, 3)))
    with pytest.raises(ValueError, match="same shape"):
        subtract_lens(image, model, tmp_path / "result.fits")
