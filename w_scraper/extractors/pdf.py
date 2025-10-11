from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Dict, Optional

try:  # pragma: no cover - optional import fallback
    import fitz  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    fitz = None

from pdfminer.high_level import extract_text

from w_scraper.config import PDFExtractionSettings


class PDFExtractor:
    def __init__(self, settings: PDFExtractionSettings) -> None:
        self.settings = settings

    def extract(self, data: bytes) -> tuple[str, Dict[str, Optional[str]]]:
        text = self._extract_text(data)
        metadata = self._extract_metadata(data)
        return text, metadata

    def _extract_text(self, data: bytes) -> str:
        if self.settings.backend == "pymupdf":
            if not fitz:
                raise RuntimeError("PyMuPDF backend requested but pymupdf is not installed")
            doc = fitz.open(stream=data, filetype="pdf")
            try:
                max_pages = self.settings.max_pages or doc.page_count
                return "\n".join(
                    doc.load_page(i).get_text() for i in range(min(max_pages, doc.page_count))
                )
            finally:
                doc.close()
        else:
            return extract_text(
                BytesIO(data),
                maxpages=self.settings.max_pages,
            )

    def _extract_metadata(self, data: bytes) -> Dict[str, Optional[str]]:
        if fitz:
            try:
                doc = fitz.open(stream=data, filetype="pdf")
                try:
                    info = doc.metadata or {}
                    return {
                        "author": info.get("author"),
                        "creation_date": self._normalize_date(info.get("creationDate")),
                        "title": info.get("title"),
                    }
                finally:
                    doc.close()
            except Exception:  # pragma: no cover - fallback to pdfminer
                pass
        return {}

    def _normalize_date(self, value: Optional[str]) -> Optional[str]:
        if not value:
            return None
        try:
            if value.startswith("D:"):
                value = value[2:]
            dt = datetime.strptime(value[:14], "%Y%m%d%H%M%S")
            return dt.isoformat()
        except Exception:
            return value
