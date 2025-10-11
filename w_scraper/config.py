from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from pydantic import BaseModel, Field, HttpUrl, SecretStr, ValidationError, field_validator


class AuthMethod(str):
    NONE = "none"
    FORM = "form"
    BASIC = "basic"
    TOKEN = "token"
    OAUTH2 = "oauth2"


class ConsentSettings(BaseModel):
    consent_doc_url: Optional[HttpUrl] = Field(
        default=None,
        description="Link to a document granting permission to crawl non-public content.",
    )
    consent_doc_path: Optional[Path] = Field(
        default=None,
        description="Local path to stored consent documentation (PDF, email, contract).",
    )

    @field_validator("consent_doc_path")
    @classmethod
    def _validate_path(cls, value: Optional[Path]) -> Optional[Path]:
        if value is not None and not value.exists():
            raise ValueError(f"Consent document not found at {value}")
        return value


class AuthSettings(BaseModel):
    method: str = Field(default=AuthMethod.NONE, pattern="^(none|form|basic|token|oauth2)$")
    credentials_source: Optional[Path] = Field(
        default=None,
        description="Path to secure credentials bundle or .env file.",
    )
    username: Optional[str] = Field(default=None, description="Username for basic/form auth.")
    password: Optional[SecretStr] = Field(
        default=None,
        description="Password for basic/form auth (masked).",
    )
    token: Optional[SecretStr] = Field(default=None, description="API token for bearer auth.")
    token_header_name: str = Field(default="Authorization")
    token_prefix: str = Field(default="Bearer")
    login_url: Optional[HttpUrl] = Field(
        default=None,
        description="URL for form-based authentication submissions.",
    )
    login_payload: Dict[str, str] = Field(
        default_factory=dict,
        description="Additional static payload fields for form login.",
    )
    login_success_status: int = Field(default=200)
    login_success_url_contains: Optional[str] = None
    oauth_client_id: Optional[str] = None
    oauth_client_secret: Optional[SecretStr] = None
    oauth_token_url: Optional[HttpUrl] = None
    oauth_scopes: List[str] = Field(default_factory=list)
    oauth_authorize_url: Optional[HttpUrl] = None
    oauth_redirect_uri: Optional[HttpUrl] = None


class RateLimitSettings(BaseModel):
    requests_per_second: float = Field(default=1.0, ge=0.1)
    burst: int = Field(default=2, ge=1)


class RetrySettings(BaseModel):
    max_attempts: int = Field(default=3, ge=1)
    backoff_factor: float = Field(default=0.5, ge=0.0)
    retry_statuses: List[int] = Field(default_factory=lambda: [429, 500, 502, 503, 504])


class CrawlerSettings(BaseModel):
    target_domain: str
    start_urls: List[HttpUrl]
    allowed_file_types: List[str] = Field(
        default_factory=lambda: ["html", "pdf", "xls", "xlsx", "csv", "json", "xml", "jpg", "png"],
    )
    blocked_paths: List[str] = Field(default_factory=list)
    max_depth: int = Field(default=5, ge=0)
    concurrency: int = Field(default=2, ge=1)
    politeness_delay: float = Field(default=1.0, ge=0.0)
    user_agent: str = Field(
        default="W-ScraperBot/0.1 (+https://example.com/contact)",
        description="User-Agent header identifying the scraper.",
    )
    contact_email: Optional[str] = Field(
        default=None,
        description="Contact email for target site administrators.",
    )
    obey_robots_txt: bool = Field(default=True)
    include_subdomains: bool = Field(default=False)
    headless_enabled: bool = Field(default=False)
    authentication: AuthSettings = Field(default_factory=AuthSettings)
    rate_limit: RateLimitSettings = Field(default_factory=RateLimitSettings)
    retries: RetrySettings = Field(default_factory=RetrySettings)
    consent: ConsentSettings = Field(default_factory=ConsentSettings)

    @field_validator("start_urls")
    @classmethod
    def _validate_start_urls(cls, urls: List[HttpUrl], values: Dict[str, Any]) -> List[HttpUrl]:
        domain = values.get("target_domain")
        if domain:
            for url in urls:
                if domain not in url.host:
                    raise ValueError(
                        f"Start URL {url} does not belong to target domain {domain}; adjust configuration."
                    )
        return urls


class DatabaseSettings(BaseModel):
    dsn: str = Field(..., description="Database DSN, e.g., postgres+asyncpg://user:pass@host/db")
    echo: bool = Field(default=False)


class ObjectStoreSettings(BaseModel):
    bucket: str = Field(..., description="local:/path or s3://bucket/prefix")
    region: Optional[str] = None
    endpoint_url: Optional[HttpUrl] = None
    access_key_id: Optional[str] = None
    secret_access_key: Optional[SecretStr] = None
    profile_name: Optional[str] = None


class SelectorSpec(BaseModel):
    css: str
    attr: Optional[str] = None


class HTMLExtractionSettings(BaseModel):
    title_selectors: List[SelectorSpec] = Field(
        default_factory=lambda: [
            SelectorSpec(css="title"),
            SelectorSpec(css="meta[property='og:title']", attr="content"),
        ]
    )
    company_name_selectors: List[SelectorSpec] = Field(
        default_factory=lambda: [
            SelectorSpec(css="meta[property='og:site_name']", attr="content"),
            SelectorSpec(css="meta[name='organization']", attr="content"),
            SelectorSpec(css=".company-name"),
            SelectorSpec(css="[itemprop='name']"),
        ]
    )
    contact_selectors: List[SelectorSpec] = Field(
        default_factory=lambda: [
            SelectorSpec(css="a[href^='mailto:']", attr="href"),
            SelectorSpec(css="a[href^='tel:']", attr="href"),
            SelectorSpec(css=".contact"),
        ]
    )
    address_selectors: List[SelectorSpec] = Field(
        default_factory=lambda: [
            SelectorSpec(css="address"),
            SelectorSpec(css="[itemprop='address']"),
        ]
    )


class PDFExtractionSettings(BaseModel):
    backend: str = Field(default="pdfminer", pattern="^(pdfminer|pymupdf)$")
    max_pages: Optional[int] = Field(default=None, ge=1)


class ExcelExtractionSettings(BaseModel):
    normalize_dates: bool = Field(default=True)
    include_index: bool = Field(default=False)


class EntityPattern(BaseModel):
    type: str
    pattern: str


class EntityExtractionSettings(BaseModel):
    enabled: bool = Field(default=True)
    patterns: List[EntityPattern] = Field(
        default_factory=lambda: [
            EntityPattern(type="email", pattern=r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}"),
            EntityPattern(type="phone", pattern=r"\\+?\d[\d\s().-]{7,}\d"),
            EntityPattern(type="company", pattern=r"[A-Z][A-Za-z0-9&'\-,. ]{3,}")
        ]
    )


class ExtractionSettings(BaseModel):
    html: HTMLExtractionSettings = Field(default_factory=HTMLExtractionSettings)
    pdf: PDFExtractionSettings = Field(default_factory=PDFExtractionSettings)
    excel: ExcelExtractionSettings = Field(default_factory=ExcelExtractionSettings)
    entity: EntityExtractionSettings = Field(default_factory=EntityExtractionSettings)


class MonitoringSettings(BaseModel):
    metrics_host: str = "0.0.0.0"
    metrics_port: int = Field(default=9000, ge=1024, le=65535)
    slack_webhook: Optional[HttpUrl] = None
    email_recipients: List[str] = Field(default_factory=list)
    error_threshold_403: int = Field(default=5, ge=1)
    error_threshold_429: int = Field(default=5, ge=1)
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = Field(default=587, ge=1, le=65535)
    smtp_username: Optional[str] = None
    smtp_password: Optional[SecretStr] = None
    smtp_sender: Optional[str] = None


class SecuritySettings(BaseModel):
    sandbox_work_dir: Path = Field(default=Path("sandbox"))
    enable_malware_scan: bool = Field(default=False)
    malware_scan_command: Optional[str] = None


class ExportSettings(BaseModel):
    output_dir: Path = Field(default=Path("exports"))
    manifest_filename: str = Field(default="manifest.json")


class AppConfig(BaseModel):
    crawler: CrawlerSettings
    database: DatabaseSettings
    object_store: ObjectStoreSettings
    monitoring: MonitoringSettings = Field(default_factory=MonitoringSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)
    export: ExportSettings = Field(default_factory=ExportSettings)
    extraction: ExtractionSettings = Field(default_factory=ExtractionSettings)


def load_config(config_path: Optional[Path] = None, overrides: Optional[Dict[str, Any]] = None) -> AppConfig:
    """Load application configuration from YAML/JSON + overrides."""

    data: Dict[str, Any] = {}
    if config_path:
        if not config_path.exists():
            raise FileNotFoundError(f"Config file not found at {config_path}")
        if config_path.suffix.lower() in {".yaml", ".yml", ".json"}:
            with config_path.open("r", encoding="utf-8") as handle:
                if config_path.suffix.lower() == ".json":
                    import json

                    data = json.load(handle)
                else:
                    data = yaml.safe_load(handle) or {}
        else:
            raise ValueError("Config file must be YAML or JSON")

    if overrides:
        data = {**data, **overrides}

    try:
        return AppConfig.model_validate(data)
    except ValidationError as exc:  # pragma: no cover - pydantic error messaging
        raise RuntimeError(f"Invalid configuration: {exc}") from exc
