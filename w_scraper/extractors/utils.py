from __future__ import annotations

import hashlib
import mimetypes
from pathlib import Path
from typing import Optional

from python_slugify import slugify


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def guess_extension(content_type: str, url: str) -> str:
    if content_type:
        extension = mimetypes.guess_extension(content_type.split(";")[0].strip())
        if extension:
            return extension.lstrip(".")
    path = Path(url)
    if path.suffix:
        return path.suffix.lstrip(".")
    return "bin"


def sanitize_filename(name: str, extension: Optional[str] = None) -> str:
    slug = slugify(name, lowercase=False)
    if not slug:
        slug = "file"
    if extension:
        return f"{slug}.{extension.lstrip('.')}"
    return slug
