# euclid-lens-fetch

Download and search the Euclid ECLIPSE DR1 lens-model catalogue and retrieve
per-lens image products. Python 3.11 or newer is required.

```bash
pip install .
```

## Catalogue

The default download is the ECLIPSE DR1 v5 catalogue archive (about 127 MB).
It is saved locally, not extracted; the loader reads a CSV directly from it.
Pass `url=` to use a future release or another compatible archive. To load a
different table, pass its basename or exact archive member path as `table=`.
Additional keyword arguments are passed to `pandas.read_csv`.

```python
from euclid_lens_fetch import download_catalogue, find_lenses, load_catalogue

archive = download_catalogue("catalogue_csvs.zip")
# Or: download_catalogue("catalogue_csvs.zip", url="https://example.org/catalogue.zip")
catalogue = load_catalogue(archive)

# Search by any catalogue column, or use ordinary pandas filtering:
selected = catalogue.query(
    "grade == 'A' and inspection_consensus_75 == 'Success' "
    "and source_light_effective_radius < 0.1"
)
selected_by_id = find_lenses(catalogue, ["EUCL-DR1-L000001"])
```

The default master table contains both `unique_identifier` (the catalogue object
ID) and `tile_id` (the cutout used by the download service). Some catalogue rows
have no usable model or tile ID. See the release's README and known issues.

## Download products

```python
from euclid_lens_fetch import download_images

tile = "Tile102021050RA0879270764997DECNEG0486625311207"
files = download_images([tile], "lenses", products=("fits", "model", "rgb"))
# files[tile]["fits"] is lenses/<tile>/image_data.fits

# A DataFrame with a tile_id column is accepted directly:
paths = download_images(selected, "lenses", products=("fits",))

# Resolve catalogue object IDs (or a DataFrame column of those IDs) to tile IDs:
paths = download_images(
    ["EUCL-DR1-L000001"], "lenses",
    identifier_column="unique_identifier", catalogue=catalogue,
)
```

Products are `fits` (multi-band cutout, noise and PSF), `rgb`, `vis` (the
VIS fit figure), `mask` (artefact mask), and `model` (PSF-convolved galaxy
models). The default is `fits`. Override `base_url` if the per-lens service
changes. Files are stored under one directory per tile. Existing files raise
`FileExistsError` unless `overwrite=True`; HTTP errors and missing products
raise exceptions. A batch stops on its first error and retains earlier files.
Some systems or bands lack a completed model.

## Subtract foreground lens light

```python
from euclid_lens_fetch import subtract_lens

subtract_lens(
    files[tile]["fits"],
    files[tile]["model"],
    f"lenses/{tile}/vis_lens_subtracted.fits",
    band="VIS",
)
```

Download both `fits` and `model` for this example. The output is a single
background-subtracted FITS image with the source image's WCS and units.
The package subtracts ECLIPSE's published, PSF-convolved `GALAXY_0` foreground
model from the matching `<band>_BGSUB` extension, not the source galaxy or
the total model. Other bands can be specified by their FITS prefix, e.g.
`NIR_Y`. Inputs must be from the same cutout with matching shapes and celestial
WCS; they are not reprojected. The model is zero outside the modelling mask,
so those pixels remain unchanged. Results depend on the fit's quality and do
not include model uncertainty. Consult the catalogue inspection and completion
flags before scientific use.

See the [ECLIPSE data documentation](https://euclid-eclipse-lenses.org/about)
and [release information and citations](https://zenodo.org/records/19654904).

## Development

Install [uv](https://docs.astral.sh/uv/), then run the checks used by CI:

```bash
uv sync --locked --group dev
uv run --locked --no-sync ruff check src tests
uv run --locked --no-sync ruff format --check src tests
uv run --locked --no-sync pytest -q
uv build
```

GitHub Actions runs these checks on pushes and pull requests with Python
3.11 through 3.14.