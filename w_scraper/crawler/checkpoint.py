from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, List

import orjson

from w_scraper.crawler.state import CrawlState, CrawlTask


@dataclass
class CheckpointPayload:
    visited: List[str]
    pending: List[dict]
    saved_at: str


class CheckpointStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or Path(".w_scraper_checkpoint.json")

    def load(self) -> tuple[CrawlState, list[CrawlTask]]:
        if not self.path.exists():
            return CrawlState(), []
        payload = orjson.loads(self.path.read_bytes())
        state = CrawlState(visited=set(payload.get("visited", [])))
        pending = [CrawlTask(**task) for task in payload.get("pending", [])]
        return state, pending

    def save(self, state: CrawlState, tasks: Iterable[CrawlTask]) -> None:
        data = CheckpointPayload(
            visited=list(state.visited),
            pending=[asdict(task) for task in tasks],
            saved_at=datetime.now(timezone.utc).isoformat(),
        )
        self.path.write_bytes(orjson.dumps(asdict(data), option=orjson.OPT_INDENT_2))
