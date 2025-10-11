from __future__ import annotations

import logging
from typing import Optional

import structlog

_logging_configured = False


def configure_logging(level: int = logging.INFO) -> None:
    global _logging_configured
    if _logging_configured:
        return
    logging.basicConfig(level=level, format="%(message)s")
    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.add_log_level,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    _logging_configured = True


def get_logger(name: Optional[str] = None) -> structlog.stdlib.BoundLogger:
    if not _logging_configured:
        configure_logging()
    return structlog.get_logger(name)
