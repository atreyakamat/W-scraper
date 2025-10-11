from __future__ import annotations

import asyncio
from typing import Iterable, Optional

from w_scraper.crawler.state import CrawlState, CrawlTask


class CrawlScheduler:
    def __init__(self, state: CrawlState, max_depth: int) -> None:
        self._state = state
        self._max_depth = max_depth
    self._queue = asyncio.Queue()
    self._pending_tasks = {}

    async def seed(self, urls: Iterable[str]) -> None:
        for url in urls:
            await self.enqueue(url, depth=0, referer=None)

    async def enqueue(self, url: str, depth: int, referer: Optional[str]) -> None:
        if depth > self._max_depth:
            return
        if self._state.has_visited(url):
            return
        task = CrawlTask(url=url, depth=depth, referer=referer)
        await self._queue.put(task)
        self._state.pending += 1
        self._pending_tasks[url] = task

    async def get(self) -> CrawlTask:
        task = await self._queue.get()
        self._pending_tasks.pop(task.url, None)
        return task

    def task_done(self) -> None:
        self._queue.task_done()
        self._state.pending -= 1

    def empty(self) -> bool:
        return self._queue.empty()

    def snapshot(self) -> list[CrawlTask]:
        return list(self._pending_tasks.values())
