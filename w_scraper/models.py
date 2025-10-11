from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional


class EntityType(str, Enum):
    COMPANY = "company"
    EMAIL = "email"
    PHONE = "phone"


@dataclass(slots=True)
class ExtractedEntity:
    type: EntityType
    value: str
    context: Optional[str] = None


@dataclass(slots=True)
class FileArtifact:
    url: str
    content_type: str
    extension: str
    size: int
    checksum: str
    filename: str
    downloaded_at: datetime
    storage_path: Optional[str] = None


@dataclass(slots=True)
class PageMetadata:
    url: str
    title: Optional[str]
    company_name: Optional[str]
    published_at: Optional[datetime]
    file_type: str
    file_size: int
    checksum: str
    crawl_timestamp: datetime
    extracted_text: Optional[str] = None
    raw_metadata: dict[str, str] = field(default_factory=dict)
    contact_points: List[str] = field(default_factory=list)
    addresses: List[str] = field(default_factory=list)


@dataclass(slots=True)
class ExtractionResult:
    metadata: PageMetadata
    artifact: FileArtifact
    outlinks: List[str]
    entities: List[ExtractedEntity]
    raw_bytes: bytes
