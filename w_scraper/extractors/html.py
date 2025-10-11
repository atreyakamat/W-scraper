from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from w_scraper.config import HTMLExtractionSettings, SelectorSpec


@dataclass
class HTMLExtraction:
    title: Optional[str]
    company_name: Optional[str]
    contact_points: List[str]
    addresses: List[str]
    outlinks: List[str]
    text_content: str
    raw_metadata: dict[str, str]


class HTMLExtractor:
    def __init__(self, settings: HTMLExtractionSettings) -> None:
        self.settings = settings

    def extract(self, url: str, html: str) -> HTMLExtraction:
        soup = BeautifulSoup(html, "lxml")
        title = self._first_match(soup, self.settings.title_selectors)
        company_name = self._first_match(soup, self.settings.company_name_selectors)
        contact_points = self._all_matches(soup, self.settings.contact_selectors)
        addresses = self._all_matches(soup, self.settings.address_selectors)
        text_content = soup.get_text("\n", strip=True)
        metadata = self._parse_jsonld(soup)
        if not company_name and metadata.get("name"):
            company_name = metadata.get("name")
        addresses = list(set(addresses or []) | set(metadata.get("addresses", [])))
        emails = metadata.get("emails", [])
        if emails:
            contact_points.extend(emails)
        outlinks = self._discover_links(soup, url)
        return HTMLExtraction(
            title=title,
            company_name=company_name,
            contact_points=self._deduplicate(contact_points),
            addresses=self._deduplicate(addresses),
            outlinks=outlinks,
            text_content=text_content,
            raw_metadata=metadata.get("raw", {}),
        )

    def _first_match(self, soup: BeautifulSoup, selectors: List[SelectorSpec]) -> Optional[str]:
        for selector in selectors:
            element = soup.select_one(selector.css)
            if not element:
                continue
            if selector.attr:
                value = element.get(selector.attr)
            else:
                value = element.get_text(strip=True)
            if value:
                return value.strip()
        return None

    def _all_matches(self, soup: BeautifulSoup, selectors: List[SelectorSpec]) -> List[str]:
        results: List[str] = []
        for selector in selectors:
            for element in soup.select(selector.css):
                if selector.attr:
                    value = element.get(selector.attr)
                else:
                    value = element.get_text(strip=True)
                if value:
                    results.append(value.strip())
        return results

    def _deduplicate(self, items: List[str]) -> List[str]:
        seen = set()
        unique: List[str] = []
        for item in items:
            if item not in seen:
                seen.add(item)
                unique.append(item)
        return unique

    def _discover_links(self, soup: BeautifulSoup, base_url: str) -> List[str]:
        links: List[str] = []
        for anchor in soup.find_all("a", href=True):
            href = anchor.get("href")
            if href:
                links.append(urljoin(base_url, href))
        for tag in soup.find_all("img", src=True):
            src = tag.get("src")
            if src:
                links.append(urljoin(base_url, src))
        for tag in soup.find_all("link", href=True):
            href = tag.get("href")
            if href:
                links.append(urljoin(base_url, href))
        return links

    def _parse_jsonld(self, soup: BeautifulSoup) -> dict[str, Any]:
        metadata: dict[str, Any] = {"raw": {}}
        for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
            try:
                data = json.loads(script.string or "{}")
            except (json.JSONDecodeError, TypeError):
                continue
            metadata["raw"].update(self._flatten_jsonld(data))
            if isinstance(data, dict):
                if data.get("@type") in {"Organization", "LocalBusiness"}:
                    metadata["name"] = data.get("name")
                    contact = data.get("contactPoint") or []
                    if isinstance(contact, dict):
                        contact = [contact]
                    emails = [c.get("email") for c in contact if c.get("email")]
                    if emails:
                        metadata.setdefault("emails", []).extend(emails)
                    addresses = []
                    address = data.get("address")
                    if isinstance(address, dict):
                        addresses.append(" ".join(str(v) for v in address.values() if v))
                    elif isinstance(address, list):
                        for addr in address:
                            if isinstance(addr, dict):
                                addresses.append(" ".join(str(v) for v in addr.values() if v))
                    if addresses:
                        metadata.setdefault("addresses", []).extend(addresses)
        return metadata

    def _flatten_jsonld(self, data: Any, prefix: str = "") -> dict[str, str]:
        flattened: dict[str, str] = {}
        if isinstance(data, dict):
            for key, value in data.items():
                new_prefix = f"{prefix}.{key}" if prefix else key
                flattened.update(self._flatten_jsonld(value, new_prefix))
        elif isinstance(data, list):
            for idx, item in enumerate(data):
                new_prefix = f"{prefix}[{idx}]" if prefix else str(idx)
                flattened.update(self._flatten_jsonld(item, new_prefix))
        else:
            flattened[prefix] = str(data)
        return flattened
