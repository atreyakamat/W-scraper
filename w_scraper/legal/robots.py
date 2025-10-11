from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from .policy import AccessPolicy


@dataclass
class CachedPolicy:
    policy: AccessPolicy
    expires_at: float


class RobotsFetcher:
    """Fetches and parses robots.txt respecting network timeouts and errors."""

    def __init__(self, timeout: float = 10.0) -> None:
        self.timeout = timeout
        self._lock = asyncio.Lock()

    async def fetch(self, client: httpx.AsyncClient, base_url: str, user_agent: str) -> Optional[RobotFileParser]:
        parsed = urlparse(base_url)
        robots_url = urljoin(f"{parsed.scheme}://{parsed.netloc}", "/robots.txt")

        try:
            response = await client.get(robots_url, headers={"User-Agent": user_agent}, timeout=self.timeout)
        except httpx.HTTPError:
            return None

        if response.status_code >= 400:
            return None

        parser = RobotFileParser()
        parser.set_url(robots_url)
        parser.parse(response.text.splitlines())
        return parser


class RobotsCache:
    def __init__(self, ttl_seconds: int = 3600) -> None:
        self.ttl_seconds = ttl_seconds
        self._cache: dict[str, CachedPolicy] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def get_policy(
        self,
        domain: str,
        base_url: str,
        user_agent: str,
        client: httpx.AsyncClient,
        fetcher: Optional[RobotsFetcher] = None,
        blocked_paths: Optional[list[str]] = None,
    ) -> AccessPolicy:
        now = time.time()
        cached = self._cache.get(domain)
        if cached and cached.expires_at > now:
            return cached.policy

        lock = self._locks.setdefault(domain, asyncio.Lock())
        async with lock:
            cached = self._cache.get(domain)
            if cached and cached.expires_at > now:
                return cached.policy

            fetcher = fetcher or RobotsFetcher()
            parser = await fetcher.fetch(client, base_url, user_agent)
            policy = AccessPolicy(domain=domain, robots_parser=parser, blocked_paths=blocked_paths)
            self._cache[domain] = CachedPolicy(policy=policy, expires_at=now + self.ttl_seconds)
            return policy
