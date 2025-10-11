from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional
from urllib.parse import urlparse


@dataclass(slots=True)
class AccessRequest:
    url: str
    user_agent: str
    method: str = "GET"


@dataclass(slots=True)
class AccessDecision:
    allowed: bool
    reason: str


class AccessPolicy:
    """Encapsulates domain access rules derived from robots.txt, config, and consent."""

    def __init__(
        self,
        domain: str,
        robots_parser,
        allowed_schemes: Optional[Iterable[str]] = None,
        blocked_paths: Optional[Iterable[str]] = None,
    ) -> None:
        self.domain = domain
        self._robots = robots_parser
        self.allowed_schemes = set(allowed_schemes or {"http", "https"})
        self.blocked_paths = tuple(blocked_paths or ())

    def evaluate(self, request: AccessRequest) -> AccessDecision:
        parsed = urlparse(request.url)
        if parsed.scheme not in self.allowed_schemes:
            return AccessDecision(False, f"Scheme {parsed.scheme} not permitted")

        if not parsed.netloc.endswith(self.domain):
            return AccessDecision(False, f"Host {parsed.netloc} outside target domain {self.domain}")

        if any(parsed.path.startswith(path) for path in self.blocked_paths):
            return AccessDecision(False, f"Path {parsed.path} explicitly blocked by configuration")

        if self._robots is not None:
            allowed = self._robots.can_fetch(request.user_agent, request.url)
            if not allowed:
                return AccessDecision(False, "robots.txt disallows this URL")

        return AccessDecision(True, "Allowed")

    def assert_allowed(self, request: AccessRequest) -> None:
        decision = self.evaluate(request)
        if not decision.allowed:
            raise PermissionError(decision.reason)
