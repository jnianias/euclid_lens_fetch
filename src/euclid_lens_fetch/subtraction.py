"""Subtract the published PSF-convolved lens-galaxy model."""

from pathlib import Path

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS


def subtract_lens(
    image_file: str | Path,
    model_file: str | Path,
    output_file: str | Path,
    *,
    band: str = "VIS",
    overwrite: bool = False,
) -> Path:
    """Write a background-subtracted band image minus its published lens model.

    The ECLIPSE model's GALAXY_0 is the foreground lens. Both input extensions
    must have matching shapes and celestial WCS; no reprojection is performed.
    """
    output = Path(output_file)
    if output.resolve() in {Path(image_file).resolve(), Path(model_file).resolve()}:
        raise ValueError("Output must be different from the input files")
    with fits.open(image_file) as images, fits.open(model_file) as models:
        image = images[f"{band}_BGSUB"]
        model = models[f"{band}_GALAXY_0"]
        if image.data is None or model.data is None:
            raise ValueError("Image and model extensions must contain image data")
        if image.data.ndim != 2 or image.data.shape != model.data.shape:
            raise ValueError(
                "Image and model must be two-dimensional and have the same shape"
            )
        image_wcs = WCS(image.header)
        model_wcs = WCS(model.header)
        if not image_wcs.has_celestial or not model_wcs.has_celestial:
            raise ValueError("Image and model must both have celestial WCS")
        height, width = image.data.shape
        x = np.array([0, width - 1, 0, width - 1, (width - 1) / 2])
        y = np.array([0, 0, height - 1, height - 1, (height - 1) / 2])
        image_world = np.asarray(image_wcs.celestial.pixel_to_world_values(x, y))
        model_world = np.asarray(model_wcs.celestial.pixel_to_world_values(x, y))
        if not np.all(np.isfinite(image_world)) or not np.allclose(
            image_world, model_world, rtol=0, atol=1e-8
        ):
            raise ValueError("Image and model WCS do not match")
        residual = np.asarray(image.data, dtype=np.float64) - np.asarray(
            model.data, dtype=np.float64
        )
        header = image.header.copy()
        header.add_history(f"Subtracted {band}_GALAXY_0 from {band}_BGSUB")
        fits.PrimaryHDU(data=residual, header=header).writeto(
            output, overwrite=overwrite
        )
    return output
