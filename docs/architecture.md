# W-scraper Architecture Overview

## Objectives
- Respect legal and ethical constraints (robots.txt, consent logging, auth with valid credentials).
- Crawl, download, and parse diverse asset types (HTML, PDF, Excel, images) with optional headless rendering.
- Persist raw artifacts and normalized metadata for analytics and export workflows.
- Provide resilient, observable, and secure operations fit for production workloads.

## System Components

### 1. Configuration Layer
- **Module:** `w_scraper.config`
- **Tech:** [pydantic-settings](https://docs.pydantic.dev/latest/usage/pydantic_settings/)
- **Purpose:** Load configuration from YAML/JSON/ENV. Validates required fields (domain, start URLs, consent, storage settings, auth strategy).
- **Deliverables:**
  - `CrawlerSettings` (rate limits, concurrency, retries, headless mode, user agent, contact email).
  - `AuthSettings` (method selection + credentials source location, tokens, OAuth parameters).
  - `StorageSettings` (Postgres DSN, S3/local bucket config, checkpoint path).
  - CLI-driven override support via `typer.Option`.

### 2. Legal Compliance Layer
- **Module:** `w_scraper.legal`
- **Responsibilities:**
  - Fetch and parse `robots.txt` using `urllib.robotparser` plus caching.
  - Maintain `AccessPolicy` objects with allowed/disallowed paths per user-agent.
  - Validate each URL before scheduling; abort crawl if disallowed or consent missing.
  - Persist consent proofs in `consent/` folder; log metadata to DB.
  - Provide `AccessEnforcer` used by crawler to gate requests at runtime.

### 3. HTTP & Browser Clients
- **Module:** `w_scraper.http`
- **Components:**
  - `AsyncHttpClient` built on `httpx.AsyncClient` with middleware for retries, rate limiting (`aiolimiter`), header injection, structured logging hooks.
  - `BrowserRenderer` wrapper around Playwright (lazily loaded) enabling JS rendering when flagged per URL or when heuristics detect dynamic content.
  - Authentication handlers (Basic/Form login, token, OAuth2) attach to sessions.

### 4. Crawl Orchestrator
- **Module:** `w_scraper.crawler`
- **Submodules:**
  - `scheduler.py`: Async priority queue handling breadth-first crawl, deduplication via canonicalized URLs + SHA256.
  - `workers.py`: Concurrent workers (default 2) performing fetch → parse → extract pipeline.
  - `checkpoint.py`: Stores crawl state, visited URLs, and downloaded assets using Postgres tables + optional local snapshot for fast resume.
  - `robots_guard.py`: Integration with legal layer.

### 5. Parsing & Extraction
- **Module:** `w_scraper.extractors`
- **HTML:** `BeautifulSoup` + `lxml` selectors configured via YAML; fallback heuristics for company data, microdata JSON-LD.
- **PDF:** `pdfminer.six` (default) with optional `PyMuPDF` backend; collect text, metadata.
- **Excel:** `pandas` + `openpyxl`; iterate worksheets → normalized CSV/JSON persisted.
- **Entity extraction:** Regex + spaCy-lite optional pipeline for emails/phones; default uses compiled regex for deterministic performance.
- **Checksum:** All files hashed with SHA256 before storage; dedupe via DB unique constraint.

### 6. Storage & Persistence
- **Module:** `w_scraper.storage`
- **Database:** SQLAlchemy ORM/async with Alembic migrations; tables for `pages`, `files`, `entities`, `consent_logs`, `checksums`, `runs`.
- **Object Store:** Abstraction supporting `local://` paths and `s3://` (via `boto3`); ensures sanitized filenames and deterministic folder structure (`{domain}/{YYYY}/{MM}/{DD}/{sha256}.{ext}`).
- **Exports:** `exporter.py` builds zipped archives containing raw files, CSV metadata, manifest JSON.

### 7. Observability & Alerts
- **Logging:** `structlog` emitting JSON with request_id, latency, status, bytes.
- **Metrics:** `prometheus_client` `CollectorRegistry`, served via aiohttp app on configurable port.
- **Alerting:** Severity-based hooks; Slack via webhook, Email via SMTP; triggered when HTTP 403/429 thresholds crossed or fatal exceptions occur.

### 8. Security Controls
- **Filename Sanitization:** `pathlib` normalization + allowlist extensions; rejects suspicious names.
- **Isolation:** File downloads processed in worker subprocess using `multiprocessing.Process` for parsing (PDF/Excel) to mitigate crashes.
- **Malware Scanning Stub:** Interface ready for ClamAV/others; default logs a warning for manual scans.

### 9. CLI Interface
- **Module:** `w_scraper.cli`
- **Framework:** [Typer](https://typer.tiangolo.com/)
- **Commands:**
  - `crawl` — start new crawl run; respects config, persists run metadata.
  - `resume` — resume from checkpoint.
  - `export` — produce zipped artifact + CSV/JSON.
  - `report` — summarize metrics, compliance checklist.
- **Flags:** `--config`, `--limit`, `--headless`, `--consent-doc`, `--dry-run`.

### 10. Testing Strategy
- **Unit Tests:** Coverage for robots parsing, rate limiter, parsers, storage interfaces (70% target via `pytest-cov`).
- **Integration Tests:** Use local fixtures (sample HTML/PDF/XLSX) served via `pytest_localserver` or `aiohttp` test server; Postgres test container (or sqlite fallback for CI) using `pytest-asyncio`.
- **Acceptance Tests:** Validate requirements (robots compliance, metadata extraction).

## Data Flow
1. CLI loads config → instantiates `CrawlerOrchestrator`.
2. AccessEnforcer fetches robots.txt, verifies consent; scheduler seeds queue with start URLs allowed by policy.
3. Workers fetch content (HTTP or Browser) with rate limiting and auth session.
4. Downloader stores raw bytes to object store, computes checksum, logs run event.
5. Parser extracts metadata/entities; results persisted to Postgres.
6. Metrics/logs emitted continuously; alerts triggered on thresholds.
7. Resume uses checkpoint tables to continue from last state.
8. Export command reads DB + object store to produce zipped package + manifest.

## Configuration & Secrets
- Default `config/default.yaml` with placeholders; environment overrides supported.
- Secrets loaded from `.env` or external vault path; CLI warns if missing.
- Consent documentation path required for non-public targets; recorded in DB.

## Deployment Footprint
- `Dockerfile` builds image with Poetry-managed dependencies and Playwright browsers (optional download toggle).
- `docker-compose.yaml` orchestrates services: crawler app, Postgres, optional MinIO (S3-compatible), Mailhog (email testing), Prometheus.
- CI pipeline (GitHub Actions) runs lint (`ruff`), type check (`mypy`), tests, security scan (`bandit`).

## Next Steps
1. Scaffold Python package with modules above and dependency management via Poetry (or pip-tools).
2. Implement core legal compliance and crawler orchestrator.
3. Build parsers, storage, CLI, and observability features iteratively with tests.
