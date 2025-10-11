from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

import typer

from w_scraper.config import AppConfig, load_config
from w_scraper.crawler.orchestrator import CrawlerOrchestrator
from w_scraper.logging_config import configure_logging
from w_scraper.storage.exporter import Exporter
from w_scraper.storage.repository import StorageManager

app = typer.Typer(help="Production-ready website data harvester")


def _load_app_config(config_path: Path) -> AppConfig:
    overrides = {}
    return load_config(config_path=config_path, overrides=overrides)


@app.command()
def crawl(
    config: Path = typer.Option(Path("config/default.yaml"), exists=True, help="Path to config file"),
    limit: Optional[int] = typer.Option(None, help="Limit number of pages to crawl"),
    resume: bool = typer.Option(False, help="Resume from last checkpoint"),
) -> None:
    """Start a crawl using the provided configuration."""

    configure_logging()
    app_config = _load_app_config(config)

    orchestrator = CrawlerOrchestrator(app_config)
    asyncio.run(orchestrator.crawl(limit=limit, resume=resume))


@app.command()
def resume(
    config: Path = typer.Option(Path("config/default.yaml"), exists=True, help="Path to config file"),
    limit: Optional[int] = typer.Option(None, help="Limit number of pages to crawl"),
) -> None:
    """Resume a crawl from the last checkpoint."""

    crawl(config=config, limit=limit, resume=True)


@app.command()
def export(
    run_id: Optional[str] = typer.Option(None, help="Run identifier to export; defaults to latest"),
    config: Path = typer.Option(Path("config/default.yaml"), exists=True, help="Path to config file"),
    output: Optional[Path] = typer.Option(None, help="Destination directory for export zip"),
) -> None:
    """Export crawl artifacts (files + metadata) into a zip bundle."""

    configure_logging()
    app_config = _load_app_config(config)
    storage = StorageManager(app_config)
    exporter = Exporter(app_config, storage)

    async def _run() -> None:
        await storage.initialize()
        target_run = run_id or await storage.latest_run_id()
        if not target_run:
            typer.echo("No runs available to export.")
            return
        zip_path = await exporter.export_run(target_run, destination=output)
        typer.echo(f"Export created at {zip_path}")

    asyncio.run(_run())


@app.command()
def report(
    config: Path = typer.Option(Path("config/default.yaml"), exists=True, help="Path to config file"),
    limit: int = typer.Option(5, min=1, max=50, help="Number of recent runs to display"),
) -> None:
    """Print a summary report of recent crawl runs."""

    configure_logging()
    app_config = _load_app_config(config)
    storage = StorageManager(app_config)

    async def _run() -> None:
        await storage.initialize()
        summaries = await storage.run_summaries(limit=limit)
        if not summaries:
            typer.echo("No runs recorded yet.")
            return
        typer.echo("Run ID | Status | Started | Finished | Pages")
        for summary in summaries:
            typer.echo(
                f"{summary['run_id']} | {summary['status']} | "
                f"{summary['started_at']} | {summary['finished_at']} | {summary['page_count']}"
            )

    asyncio.run(_run())


if __name__ == "__main__":
    app()
