from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import List

import httpx

from w_scraper.config import AppConfig
from w_scraper.crawler.state import CrawlTask
from w_scraper.extractors.entities import extract_entities
from w_scraper.extractors.excel import ExcelExtractor
from w_scraper.extractors.html import HTMLExtractor
from w_scraper.extractors.pdf import PDFExtractor
from w_scraper.extractors.utils import guess_extension, sanitize_filename, sha256_bytes
from w_scraper.models import ExtractionResult, FileArtifact, PageMetadata


class ExtractionPipeline:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._html = HTMLExtractor(config.extraction.html)
        self._pdf = PDFExtractor(config.extraction.pdf)
        self._excel = ExcelExtractor(config.extraction.excel)

    async def process(self, task: CrawlTask, response: httpx.Response) -> ExtractionResult:
        raw_bytes = response.content
        content_type = response.headers.get("content-type", "application/octet-stream")
        extension = guess_extension(content_type, task.url)
        checksum = sha256_bytes(raw_bytes)
        now = datetime.now(timezone.utc)
        filename = sanitize_filename(task.url.split("?")[0].rsplit("/", 1)[-1] or "index", extension)
        artifact = FileArtifact(
            url=task.url,
            content_type=content_type,
            extension=extension,
            size=len(raw_bytes),
            checksum=checksum,
            filename=filename,
            downloaded_at=now,
        )

        last_modified = response.headers.get("last-modified")
        published_at = None
        if last_modified:
            try:
                published_at = parsedate_to_datetime(last_modified)
            except (TypeError, ValueError):
                published_at = None

        title = None
        company = None
        contact_points: List[str] = []
        addresses: List[str] = []
        outlinks: List[str] = []
        extracted_text = None
        raw_metadata: dict[str, str] = {}

        if "text/html" in content_type:
            html_result = self._html.extract(task.url, response.text)
            title = html_result.title
            company = html_result.company_name
            contact_points = html_result.contact_points
            addresses = html_result.addresses
            outlinks = html_result.outlinks
            extracted_text = html_result.text_content
            raw_metadata = html_result.raw_metadata
        elif "pdf" in content_type or extension.lower() == "pdf":
            text, metadata = self._pdf.extract(raw_bytes)
            extracted_text = text
            raw_metadata = {k: v for k, v in metadata.items() if v}
            title = metadata.get("title") or title
        elif extension.lower() in {"xls", "xlsx"}:
            records = self._excel.extract(raw_bytes)
            extracted_text = "\n".join(str(row) for sheet in records.values() for row in sheet)
            raw_metadata = {f"sheet_{idx}": str(name) for idx, name in enumerate(records.keys())}
        elif extension.lower() == "csv":
            try:
                extracted_text = raw_bytes.decode("utf-8", errors="ignore")
            except Exception:
                extracted_text = ""
            raw_metadata = {"rows": str(len(extracted_text.splitlines()))}
        else:
            extracted_text = ""

        metadata = PageMetadata(
            url=task.url,
            title=title,
            company_name=company,
            published_at=published_at,
            file_type=extension.lower(),
            file_size=len(raw_bytes),
            checksum=checksum,
            crawl_timestamp=now,
            extracted_text=extracted_text,
            raw_metadata=raw_metadata,
            contact_points=contact_points,
            addresses=addresses,
        )

        entities = []
        if self.config.extraction.entity.enabled and extracted_text:
            entities = extract_entities(extracted_text, self.config.extraction.entity.patterns)

        return ExtractionResult(
            metadata=metadata,
            artifact=artifact,
            outlinks=outlinks,
            entities=entities,
            raw_bytes=raw_bytes,
        )
