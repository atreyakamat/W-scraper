from __future__ import annotations

import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from w_scraper.config import AppConfig
from w_scraper.crawler.state import CrawlTask
from w_scraper.legal.consent import ConsentRecord
from w_scraper.models import ExtractionResult
from w_scraper.storage.database import DatabaseManager
from w_scraper.storage.models import ConsentLog, Entity, File, Page, Run
from w_scraper.storage.object_store import ObjectStore, ObjectStoreFactory


class StorageManager:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.db = DatabaseManager(config.database)
        self.object_store: ObjectStore = ObjectStoreFactory.from_settings(config.object_store)
        self.domain = config.crawler.target_domain

    async def initialize(self) -> None:
        await self.db.init_models()

    async def start_run(self) -> str:
        run_id = str(uuid.uuid4())
        async with self.db.session() as session:
            run = Run(id=run_id, started_at=datetime.now(timezone.utc), status="running")
            session.add(run)
            await session.commit()
        return run_id

    async def complete_run(self, run_id: str, status: str = "completed") -> None:
        async with self.db.session() as session:
            run = await session.get(Run, run_id)
            if run:
                run.status = status
                run.finished_at = datetime.now(timezone.utc)
                await session.commit()

    async def log_consent(self, record: ConsentRecord) -> None:
        async with self.db.session() as session:
            session.add(
                ConsentLog(
                    domain=record.domain,
                    consent_source=record.consent_source,
                    document_path=str(record.document_path) if record.document_path else None,
                    recorded_at=record.recorded_at,
                )
            )
            await session.commit()

    async def persist_extraction(
        self,
        run_id: str,
        task: CrawlTask,
        response_status: int,
        result: ExtractionResult,
    ) -> None:
        async with self.db.session() as session:
            existing = await session.scalar(
                sa.select(Page).where(Page.url == result.metadata.url, Page.checksum == result.metadata.checksum)
            )
            if existing:
                return
            storage_path = await self.object_store.store(self.domain, result.artifact, result.raw_bytes)
            page = Page(
                run_id=run_id,
                url=result.metadata.url,
                status_code=response_status,
                title=result.metadata.title,
                company_name=result.metadata.company_name,
                published_at=result.metadata.published_at,
                file_type=result.metadata.file_type,
                file_size=result.metadata.file_size,
                checksum=result.metadata.checksum,
                crawl_timestamp=result.metadata.crawl_timestamp,
                contact_points=result.metadata.contact_points or [],
                addresses=result.metadata.addresses or [],
                raw_metadata=result.metadata.raw_metadata or {},
                extracted_text=result.metadata.extracted_text,
                referer=task.referer,
            )
            page.file = File(
                url=result.artifact.url,
                storage_path=storage_path,
                content_type=result.artifact.content_type,
                extension=result.artifact.extension,
                size=result.artifact.size,
                checksum=result.artifact.checksum,
            )
            page.entities = [
                Entity(type=entity.type.value, value=entity.value, context=entity.context)
                for entity in result.entities
            ]
            session.add(page)
            await session.commit()

    async def latest_run_id(self) -> str | None:
        async with self.db.session() as session:
            result = await session.execute(
                sa.select(Run.id).order_by(Run.started_at.desc()).limit(1)
            )
            return result.scalar_one_or_none()

    async def list_runs(self, limit: int = 10) -> list[Run]:
        async with self.db.session() as session:
            result = await session.execute(
                sa.select(Run).order_by(Run.started_at.desc()).limit(limit)
            )
            return list(result.scalars().all())

    async def run_summaries(self, limit: int = 10) -> list[dict[str, object]]:
        async with self.db.session() as session:
            result = await session.execute(
                sa.select(
                    Run.id,
                    Run.started_at,
                    Run.finished_at,
                    Run.status,
                    sa.func.count(Page.id).label("page_count"),
                )
                .outerjoin(Page, Page.run_id == Run.id)
                .group_by(Run.id)
                .order_by(Run.started_at.desc())
                .limit(limit)
            )
            summaries: list[dict[str, object]] = []
            for row in result:
                mapping = row._mapping
                summaries.append(
                    {
                        "run_id": mapping["id"],
                        "started_at": mapping["started_at"],
                        "finished_at": mapping["finished_at"],
                        "status": mapping["status"],
                        "page_count": mapping["page_count"],
                    }
                )
            return summaries
