from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import orjson


@dataclass(slots=True)
class ConsentRecord:
    domain: str
    consent_source: Optional[str]
    document_path: Optional[Path]
    recorded_at: datetime

    def to_dict(self) -> dict[str, str | None]:
        return {
            "domain": self.domain,
            "consent_source": self.consent_source,
            "document_path": str(self.document_path) if self.document_path else None,
            "recorded_at": self.recorded_at.isoformat(),
        }


class ConsentRegistry:
    def __init__(self, consent_dir: Path | None = None) -> None:
        self.consent_dir = consent_dir or Path("consent")
        self.consent_dir.mkdir(parents=True, exist_ok=True)
        self._records: list[ConsentRecord] = []

    def record(self, domain: str, consent_source: Optional[str], document_path: Optional[Path]) -> ConsentRecord:
        record = ConsentRecord(
            domain=domain,
            consent_source=consent_source,
            document_path=document_path,
            recorded_at=datetime.now(timezone.utc),
        )
        self._records.append(record)
        self._persist(record)
        return record

    def _persist(self, record: ConsentRecord) -> None:
        payload = orjson.dumps(record.to_dict(), option=orjson.OPT_INDENT_2)
        filename = self.consent_dir / f"consent_{record.recorded_at:%Y%m%dT%H%M%SZ}.json"
        filename.write_bytes(payload)

    def latest(self) -> Optional[ConsentRecord]:
        return self._records[-1] if self._records else None
