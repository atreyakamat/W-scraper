from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Set


@dataclass
class CrawlTask:
    url: str
    depth: int
    referer: Optional[str] = None


@dataclass
class CrawlState:
    visited: Set[str] = field(default_factory=set)
    pending: int = 0

    def mark_visited(self, url: str) -> None:
        self.visited.add(url)

    def has_visited(self, url: str) -> bool:
        return url in self.visited
