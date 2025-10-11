from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Callable, Iterator, Optional, Tuple

from prometheus_client import Counter, Gauge, Histogram, start_http_server


class MetricsRecorder:
    def __init__(self) -> None:
        self._server_started = False
        self._lock = threading.Lock()
        self.pages_crawled = Counter(
            "w_scraper_pages_crawled_total",
            "Total pages crawled grouped by HTTP status",
            labelnames=("status",),
        )
        self.bytes_downloaded = Counter(
            "w_scraper_bytes_downloaded_total",
            "Total bytes downloaded from target domain",
        )
        self.request_latency = Histogram(
            "w_scraper_request_latency_seconds",
            "Latency of HTTP requests",
            buckets=(0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0),
        )
        self.errors = Counter(
            "w_scraper_errors_total",
            "Error occurrences by type",
            labelnames=("type",),
        )
        self.active_workers = Gauge(
            "w_scraper_active_workers",
            "Number of active crawl workers",
        )

    def start_server(self, host: str, port: int) -> None:
        with self._lock:
            if self._server_started:
                return
            start_http_server(port, addr=host)
            self._server_started = True

    @contextmanager
    def track_request(
        self, status_callback: Callable[[], Tuple[Optional[int], Optional[int]]]
    ) -> Iterator[None]:
        start_time = time.perf_counter()
        try:
            yield
        finally:
            duration = time.perf_counter() - start_time
            status_code, content_length = status_callback()
            self.request_latency.observe(duration)
            if status_code:
                self.pages_crawled.labels(status=str(status_code)).inc()
            if content_length:
                self.bytes_downloaded.inc(content_length)

    def record_error(self, error_type: str) -> None:
        self.errors.labels(type=error_type).inc()

    def set_active_workers(self, count: int) -> None:
        self.active_workers.set(count)


_METRICS_RECORDER: Optional[MetricsRecorder] = None


def get_metrics() -> MetricsRecorder:
    global _METRICS_RECORDER
    if _METRICS_RECORDER is None:
        _METRICS_RECORDER = MetricsRecorder()
    return _METRICS_RECORDER
