from __future__ import annotations

import re
from typing import Iterable, List

from w_scraper.config import EntityPattern
from w_scraper.models import EntityType, ExtractedEntity


def extract_entities(text: str, patterns: Iterable[EntityPattern]) -> List[ExtractedEntity]:
    entities: List[ExtractedEntity] = []
    if not text:
        return entities
    for pattern in patterns:
        compiled = re.compile(pattern.pattern, flags=re.IGNORECASE)
        for match in compiled.findall(text):
            if isinstance(match, tuple):
                value = next((group for group in match if group), "")
            else:
                value = match
            entities.append(
                ExtractedEntity(
                    type=_to_entity_type(pattern.type),
                    value=value.strip(),
                    context=None,
                )
            )
    return entities


def _to_entity_type(name: str) -> EntityType:
    normalized = name.strip().lower()
    if normalized == "email":
        return EntityType.EMAIL
    if normalized == "phone":
        return EntityType.PHONE
    return EntityType.COMPANY
