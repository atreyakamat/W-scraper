from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Awaitable, Callable, Optional
from urllib.parse import urlparse

import httpx

from w_scraper.config import AppConfig
from w_scraper.crawler.checkpoint import CheckpointStore
from w_scraper.crawler.scheduler import CrawlScheduler
from w_scraper.crawler.state import CrawlState, CrawlTask
from w_scraper.crawler.workers import CrawlResultHandler, CrawlWorker
from w_scraper.extractors.pipeline import ExtractionPipeline
from w_scraper.http.auth import AuthFactory
from w_scraper.http.client import AsyncHttpClient
from w_scraper.legal import ConsentRegistry, RobotsCache, RobotsFetcher
from w_scraper.legal.policy import AccessDecision, AccessPolicy, AccessRequest
from w_scraper.logging_config import get_logger
from w_scraper.models import ExtractionResult
from w_scraper.observability.alerts import AlertManager
from w_scraper.observability.metrics import get_metrics
from w_scraper.storage.repository import StorageManager


logger = get_logger(__name__)


class CrawlerOrchestrator:
    def __init__(
        self,
        config: AppConfig,
        *,
        result_handler: Optional[CrawlResultHandler] = None,
        checkpoint_store: Optional[CheckpointStore] = None,
        robots_cache: Optional[RobotsCache] = None,
    ) -> None:
        self.config = config
        self._pipeline = ExtractionPipeline(config)
        self._storage = StorageManager(config)
        self._storage_initialized = False
        self._current_run_id = None
        self._result_handler = result_handler or self._handle_result
        self._checkpoint_store = checkpoint_store or CheckpointStore()
        self._robots_cache = robots_cache or RobotsCache()
        self._consent_registry = ConsentRegistry()
        self._metrics = get_metrics()
        self._alerts = AlertManager(config.monitoring)

    async def crawl(self, *, limit: Optional[int] = None, resume: bool = False) -> None:
        crawler_config = self.config.crawler
        state, pending = self._checkpoint_store.load()
        scheduler = CrawlScheduler(state=state, max_depth=crawler_config.max_depth)

        if not self._storage_initialized:
            await self._storage.initialize()
            self._storage_initialized = True
    self._current_run_id = await self._storage.start_run()
    logger.info("Started crawl run", run_id=self._current_run_id)

        if resume and pending:
            for task in pending:
                await scheduler.enqueue(task.url, depth=task.depth, referer=task.referer)
        else:
            await self._seed_start_urls(scheduler)

        await self._record_consent()
        self._metrics.start_server(
            self.config.monitoring.metrics_host,
            self.config.monitoring.metrics_port,
        )

        async with AsyncHttpClient(
            base_headers={
                "User-Agent": crawler_config.user_agent,
                "From": crawler_config.contact_email or "",
            },
            rate_limit=crawler_config.rate_limit,
            retries=crawler_config.retries,
            auth_strategy=AuthFactory.from_settings(crawler_config.authentication),
            timeout=30.0,
            max_connections=crawler_config.concurrency * 2,
        ) as http_client:
            policy = await self._build_access_policy(http_client)

            stop_event = asyncio.Event()
            checkpoint_task = asyncio.create_task(
                self._checkpoint_loop(scheduler, state, stop_event)
            )
            self._metrics.set_active_workers(crawler_config.concurrency)
            workers = [
                asyncio.create_task(
                    CrawlWorker(
                        name=f"worker-{idx}",
                        scheduler=scheduler,
                        state=state,
                        http_client=http_client,
                        access_policy=policy,
                        result_handler=self._result_handler,
                        enqueue_callback=lambda url, depth, referer: self._enqueue_if_allowed(
                            scheduler, policy, url, depth, referer
                        ),
                        politeness_delay=crawler_config.politeness_delay,
                        limit=limit,
                        user_agent=crawler_config.user_agent,
                        metrics=self._metrics,
                        alerts=self._alerts,
                    ).run()
                )
                for idx in range(crawler_config.concurrency)
            ]

            run_failed = False
            try:
                await asyncio.gather(*workers)
            except Exception as exc:
                run_failed = True
                await self._alerts.fatal_error(f"Crawler crashed: {exc}")
                raise
            finally:
                stop_event.set()
                await checkpoint_task
                self._checkpoint_store.save(state, scheduler.snapshot())
                self._metrics.set_active_workers(0)
                if self._current_run_id:
                    await self._storage.complete_run(
                        self._current_run_id,
                        status="failed" if run_failed else "completed",
                    )
                    logger.info(
                        "Completed crawl run",
                        run_id=self._current_run_id,
                        status="failed" if run_failed else "completed",
                    )
                await self._alerts.shutdown()

    async def _build_access_policy(self, http_client: AsyncHttpClient) -> AccessPolicy:
        crawler_config = self.config.crawler
        robots_policy = await self._robots_cache.get_policy(
            domain=crawler_config.target_domain,
            base_url=str(crawler_config.start_urls[0]),
            user_agent=crawler_config.user_agent,
            client=http_client.raw_client,
            blocked_paths=crawler_config.blocked_paths,
        )
        self._validate_start_urls(robots_policy)
        return robots_policy

    async def _seed_start_urls(self, scheduler: CrawlScheduler) -> None:
        crawler_config = self.config.crawler
        for url in crawler_config.start_urls:
            decision = self._preflight_decision(str(url))
            if not decision.allowed:
                raise PermissionError(
                    f"Start URL {url!s} blocked: {decision.reason}; aborting crawl."
                )
            await scheduler.enqueue(str(url), depth=0, referer=None)

    async def _enqueue_if_allowed(
        self,
        scheduler: CrawlScheduler,
        policy: AccessPolicy,
        url: str,
        depth: int,
        referer: str,
    ) -> None:
        decision = policy.evaluate(AccessRequest(url=url, user_agent=self.config.crawler.user_agent))
        if not decision.allowed:
            logger.debug("Skipping URL", url=url, reason=decision.reason)
            return
        if not self._is_same_domain(url):
            logger.debug("Skipping external domain", url=url)
            return
        if not self._is_allowed_file_type(url):
            logger.debug("Skipping disallowed file type", url=url)
            return
        await scheduler.enqueue(url, depth=depth, referer=referer)

    async def _record_consent(self) -> None:
        consent = self.config.crawler.consent
        if not consent.consent_doc_url and not consent.consent_doc_path:
            logger.info("No consent document provided; assuming public content only")
            return
        document_path = consent.consent_doc_path
        if document_path and document_path.is_file():
            target_path = Path("consent") / document_path.name
            target_path.parent.mkdir(parents=True, exist_ok=True)
            if document_path.resolve() != target_path.resolve():
                target_path.write_bytes(document_path.read_bytes())
            document_path = target_path
        record = self._consent_registry.record(
            domain=self.config.crawler.target_domain,
            consent_source=str(consent.consent_doc_url) if consent.consent_doc_url else None,
            document_path=document_path,
        )
        await self._storage.log_consent(record)
        logger.info(
            "Recorded consent",
            domain=record.domain,
            document_path=str(record.document_path) if record.document_path else None,
            source=record.consent_source,
        )

    def _validate_start_urls(self, policy: AccessPolicy) -> None:
        for url in self.config.crawler.start_urls:
            decision = policy.evaluate(AccessRequest(url=str(url), user_agent=self.config.crawler.user_agent))
            if not decision.allowed:
                raise PermissionError(
                    f"robots.txt disallows start URL {url}; reason: {decision.reason}"
                )

    def _preflight_decision(self, url: str) -> AccessDecision:
        policy = AccessPolicy(
            domain=self.config.crawler.target_domain,
            robots_parser=None,
            blocked_paths=self.config.crawler.blocked_paths,
        )
        return policy.evaluate(AccessRequest(url=url, user_agent=self.config.crawler.user_agent))

    def _is_same_domain(self, url: str) -> bool:
        host = urlparse(url).netloc
        return host.endswith(self.config.crawler.target_domain)

    def _is_allowed_file_type(self, url: str) -> bool:
        path = urlparse(url).path
        if "." not in path:
            return True
        extension = path.rsplit(".", 1)[-1].lower()
        return extension in {ext.lower() for ext in self.config.crawler.allowed_file_types}

    async def _handle_result(self, task: CrawlTask, response: httpx.Response) -> ExtractionResult:
        extraction = await self._pipeline.process(task, response)
        if self._current_run_id:
            await self._storage.persist_extraction(
                self._current_run_id,
                task,
                response_status=response.status_code,
                result=extraction,
            )
        return extraction

    async def _checkpoint_loop(
        self,
        scheduler: CrawlScheduler,
        state: CrawlState,
        stop_event: asyncio.Event,
        interval: float = 30.0,
    ) -> None:
        while True:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval)
                break
            except asyncio.TimeoutError:
                self._checkpoint_store.save(state, scheduler.snapshot())
        self._checkpoint_store.save(state, scheduler.snapshot())
