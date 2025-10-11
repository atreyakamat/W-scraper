from __future__ import annotations

import asyncio
import time
from typing import Awaitable, Callable, Optional

import httpx

from w_scraper.crawler.scheduler import CrawlScheduler
from w_scraper.crawler.state import CrawlState, CrawlTask
from w_scraper.http.client import AsyncHttpClient
from w_scraper.legal.policy import AccessDecision, AccessPolicy, AccessRequest
from w_scraper.logging_config import get_logger
from w_scraper.models import ExtractionResult
from w_scraper.observability.alerts import AlertManager
from w_scraper.observability.metrics import MetricsRecorder


logger = get_logger(__name__)

CrawlResultHandler = Callable[[CrawlTask, httpx.Response], Awaitable[ExtractionResult]]


class CrawlWorker:
    def __init__(
        self,
        name: str,
        scheduler: CrawlScheduler,
        state: CrawlState,
        http_client: AsyncHttpClient,
        access_policy: AccessPolicy,
        result_handler: CrawlResultHandler,
        enqueue_callback: Optional[Callable[[str, int, str], Awaitable[None]]] = None,
        politeness_delay: float = 1.0,
        limit: Optional[int] = None,
        user_agent: str = "w-scraper",
        metrics: Optional[MetricsRecorder] = None,
        alerts: Optional[AlertManager] = None,
    ) -> None:
        self.name = name
        self._scheduler = scheduler
        self._state = state
        self._http_client = http_client
        self._access_policy = access_policy
        self._result_handler = result_handler
        self._enqueue_callback = enqueue_callback
        self._politeness_delay = politeness_delay
        self._limit = limit
        self._processed = 0
        self._user_agent = user_agent
        self._metrics = metrics
        self._alerts = alerts

    async def run(self) -> None:
        while True:
            if self._limit and self._processed >= self._limit:
                logger.info("Worker limit reached", worker=self.name, processed=self._processed)
                return
            try:
                task = await asyncio.wait_for(self._scheduler.get(), timeout=5)
            except asyncio.TimeoutError:
                if self._scheduler.empty():
                    return
                continue

            decision: AccessDecision = self._access_policy.evaluate(
                AccessRequest(url=task.url, user_agent=self._user_agent)
            )
            if not decision.allowed:
                logger.warning("URL blocked by policy", url=task.url, reason=decision.reason)
                if self._metrics:
                    self._metrics.record_error("policy_blocked")
                self._scheduler.task_done()
                continue

            if self._state.has_visited(task.url):
                self._scheduler.task_done()
                continue

            try:
                start = time.perf_counter()
                response = await self._http_client.get(task.url)
                duration = time.perf_counter() - start
            except Exception as exc:  # pragma: no cover - network errors
                logger.error("Fetch failed", url=task.url, error=str(exc))
                if self._metrics:
                    self._metrics.record_error("http_request_failure")
                self._scheduler.task_done()
                continue

            if response.status_code >= 400:
                logger.warning(
                    "Skipping due to HTTP error",
                    url=task.url,
                    status=response.status_code,
                )
                if self._metrics:
                    self._metrics.record_error(f"http_{response.status_code}")
                if self._alerts:
                    await self._alerts.record_http_status(response.status_code, task.url)
                self._scheduler.task_done()
                continue

            self._state.mark_visited(task.url)
            result = await self._result_handler(task, response)
            self._processed += 1
            logger.info(
                "Fetched URL",
                url=task.url,
                status=response.status_code,
                size=result.artifact.size,
                checksum=result.artifact.checksum,
            )
            if self._metrics:
                self._metrics.request_latency.observe(duration)
                self._metrics.pages_crawled.labels(status=str(response.status_code)).inc()
                self._metrics.bytes_downloaded.inc(result.artifact.size)
            if self._alerts:
                await self._alerts.record_http_status(response.status_code, task.url)

            if self._enqueue_callback:
                for url in result.outlinks:
                    await self._enqueue_callback(url, task.depth + 1, task.url)

            await asyncio.sleep(self._politeness_delay)
            self._scheduler.task_done()
