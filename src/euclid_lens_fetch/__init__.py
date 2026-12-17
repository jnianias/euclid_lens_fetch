"""Tools for accessing Euclid ECLIPSE strong-lens data."""

from .catalogue import download_catalogue, find_lenses, load_catalogue
from .images import download_images
from .subtraction import subtract_lens

__all__ = [
    "download_catalogue",
    "download_images",
    "find_lenses",
    "load_catalogue",
    "subtract_lens",
]
