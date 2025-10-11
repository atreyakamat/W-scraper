from __future__ import annotations

import csv
import json
from io import StringIO
from pathlib import Path
from typing import List
from zipfile import ZIP_DEFLATED, ZipFile

import sqlalchemy as sa
from sqlalchemy.orm import selectinload

from w_scraper.config import AppConfig
from w_scraper.storage.repository import StorageManager
from w_scraper.storage.models import Page, Run


class Exporter:
    def __init__(self, config: AppConfig, storage: StorageManager) -> None:
        self.config = config
        self.storage = storage

    async def export_run(self, run_id: str, destination: Path | None = None) -> Path:
        if destination is None:
            destination = Path(self.config.export.output_dir)
        destination.mkdir(parents=True, exist_ok=True)
        zip_path = destination / f"{run_id}.zip"

        async with self.storage.db.session() as session:
            run = await session.get(Run, run_id)
            if not run:
                raise ValueError(f"Run {run_id} not found")
            result = await session.execute(
                sa.select(Page)
                .where(Page.run_id == run_id)
                .options(selectinload(Page.file), selectinload(Page.entities))
            )
            pages: List[Page] = list(result.scalars().all())

        metadata_rows = [self._page_to_row(page) for page in pages]
        manifest = {
            "run_id": run_id,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "status": run.status,
            "page_count": len(pages),
        }

        with ZipFile(zip_path, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, indent=2))
            archive.writestr("metadata.csv", self._rows_to_csv(metadata_rows))
            archive.writestr("metadata.ndjson", "\n".join(json.dumps(row) for row in metadata_rows))
            for page in pages:
                if page.file:
                    data = await self.storage.object_store.fetch(page.file.storage_path)
                    filename = Path(page.file.storage_path).name
                    archive.writestr(f"files/{filename}", data)
        return zip_path

    def _page_to_row(self, page: Page) -> dict[str, object]:
        return {
            "url": page.url,
            "status_code": page.status_code,
            "title": page.title,
            "company_name": page.company_name,
            "published_at": page.published_at.isoformat() if page.published_at else None,
            "file_type": page.file_type,
            "file_size": page.file_size,
            "checksum": page.checksum,
            "crawl_timestamp": page.crawl_timestamp.isoformat(),
            "contact_points": page.contact_points,
            "addresses": page.addresses,
            "entities": [entity.value for entity in page.entities],
            "storage_path": page.file.storage_path if page.file else None,
        }

    def _rows_to_csv(self, rows: List[dict[str, object]]) -> str:
        if not rows:
            return ""
        buffer = StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
        return buffer.getvalue()
