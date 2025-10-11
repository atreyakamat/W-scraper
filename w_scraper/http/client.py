from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

import httpx
from aiolimiter import AsyncLimiter
from tenacity import RetryError

from w_scraper.config import RateLimitSettings, RetrySettings
from w_scraper.http.auth import AuthStrategy
from w_scraper.logging_config import get_logger


logger = get_logger(__name__)


@dataclass(slots=True)
class RequestContext:
    method: str
    url: str
    params: Optional[Dict[str, Any]] = None
    headers: Dict[str, str] = field(default_factory=dict)
    data: Optional[Any] = None
    json: Optional[Any] = None
    timeout: Optional[float] = None
    allow_redirects: bool = True


class AsyncHttpClient:
    def __init__(
        self,
        *,
        base_headers: Optional[Dict[str, str]] = None,
        rate_limit: Optional[RateLimitSettings] = None,
        retries: Optional[RetrySettings] = None,
        auth_strategy: Optional[AuthStrategy] = None,
        timeout: float = 30.0,
        max_connections: int = 20,
    ) -> None:
        self._rate_limit = rate_limit or RateLimitSettings()
        self._retries = retries or RetrySettings()
        self._auth_strategy = auth_strategy
        self._timeout = timeout
        self._limiter = AsyncLimiter(self._rate_limit.requests_per_second, self._rate_limit.burst)
        self._semaphore = asyncio.Semaphore(max_connections)
        self._client = httpx.AsyncClient(headers=base_headers or {}, timeout=timeout)
        self._retry_statuses = set(self._retries.retry_statuses)

    async def __aenter__(self) -> "AsyncHttpClient":
        if self._auth_strategy:
            await self._auth_strategy.configure_client(self._client)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    @property
    def raw_client(self) -> httpx.AsyncClient:
        return self._client

    async def request(self, ctx: RequestContext) -> httpx.Response:
        attempts = 0
        backoff = self._retries.backoff_factor
        last_exc: Optional[Exception] = None
        while attempts < self._retries.max_attempts:
            attempts += 1
            try:
                async with self._semaphore:
                    async with self._limiter:
                        request = self._client.build_request(
                            ctx.method,
                            ctx.url,
                            params=ctx.params,
                            headers=ctx.headers,
                            data=ctx.data,
                            json=ctx.json,
                        )
                        if self._auth_strategy:
                            request = await self._auth_strategy.on_request(request)
                        response = await self._client.send(
                            request,
                            timeout=ctx.timeout or self._timeout,
                            allow_redirects=ctx.allow_redirects,
                        )
                        if response.status_code in self._retry_statuses:
                            raise httpx.HTTPStatusError(
                                "Retryable status",
                                request=request,
                                response=response,
                            )
                        return response
            except (httpx.HTTPError, RetryError) as exc:
                last_exc = exc
                if attempts >= self._retries.max_attempts:
                    logger.error(
                        "HTTP request failed",
                        url=ctx.url,
                        attempts=attempts,
                        error=str(exc),
                    )
                    raise
                sleep_for = backoff * (2 ** (attempts - 1))
                sleep_for += random.uniform(0, self._rate_limit.requests_per_second)
                logger.warning(
                    "HTTP request error; retrying",
                    url=ctx.url,
                    attempts=attempts,
                    sleep=sleep_for,
                    error=str(exc),
                )
                await asyncio.sleep(sleep_for)
        if last_exc:
            raise last_exc
        raise RuntimeError("Request failed without exception")

    async def get(self, url: str, **kwargs: Any) -> httpx.Response:
        ctx = RequestContext(method="GET", url=url, **kwargs)
        return await self.request(ctx)

    async def head(self, url: str, **kwargs: Any) -> httpx.Response:
        ctx = RequestContext(method="HEAD", url=url, **kwargs)
        return await self.request(ctx)

    async def post(self, url: str, **kwargs: Any) -> httpx.Response:
        ctx = RequestContext(method="POST", url=url, **kwargs)
        return await self.request(ctx)
