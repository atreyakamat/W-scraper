# W-scraper

A Python website crawler that follows `robots.txt`, asks for proof of consent, and keeps what it finds in a tidy form.

## What it does

- Crawls a site within the speed and size limits you set, and carries on from where it stopped.
- Checks `robots.txt` and your consent settings before it fetches a page.
- Pulls text and data from web pages, PDFs and Excel files.
- Saves the original files and their details to a database and to local or S3 storage.
- Exports a run as one zip file.

## Install

You need Python 3.10 or later and [Poetry](https://python-poetry.org).

```bash
poetry install
poetry run playwright install chromium
```

## Use it

Set the site, limits, consent and storage in `config/default.yaml`, then:

```bash
poetry run w-scraper crawl --limit 50
poetry run w-scraper resume
poetry run w-scraper export --output exports/
```

Add `--config path/to/file.yaml` to use another settings file.

## More detail

How the parts fit together is in [docs/architecture.md](docs/architecture.md). The repo has no tests yet.
