"""W-scraper package exposing production-ready web data harvesting utilities."""

from importlib.metadata import version

__all__ = ["__version__"]

try:
    __version__ = version("w-scraper")
except Exception:  # pragma: no cover - fallback when package metadata unavailable
    __version__ = "0.1.0"
