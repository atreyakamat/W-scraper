from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage
from typing import Dict

import httpx

from w_scraper.config import MonitoringSettings

logger = logging.getLogger(__name__)


class AlertManager:
    def __init__(self, settings: MonitoringSettings) -> None:
        self.settings = settings
        self._status_counts: Dict[int, int] = {}
        self._http_client = httpx.AsyncClient(timeout=10.0)

    async def shutdown(self) -> None:
        await self._http_client.aclose()

    async def record_http_status(self, status_code: int, url: str) -> None:
        if status_code not in {403, 429}:
            return
        self._status_counts[status_code] = self._status_counts.get(status_code, 0) + 1
        threshold = (
            self.settings.error_threshold_403 if status_code == 403 else self.settings.error_threshold_429
        )
        if self._status_counts[status_code] >= threshold:
            message = f"Threshold exceeded for status {status_code} at {url}; count={self._status_counts[status_code]}"
            logger.warning(message)
            await self._send_alert(
                subject=f"W-scraper alert: {status_code} threshold reached",
                body=message,
            )
            self._status_counts[status_code] = 0

    async def fatal_error(self, message: str) -> None:
        logger.error("Fatal error: %s", message)
        await self._send_alert("W-scraper fatal error", message)

    async def _send_alert(self, subject: str, body: str) -> None:
        tasks = []
        if self.settings.slack_webhook:
            tasks.append(self._send_slack(body))
        if self.settings.email_recipients and self.settings.smtp_host and self.settings.smtp_sender:
            tasks.append(self._send_email(subject, body))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _send_slack(self, body: str) -> None:
        try:
            await self._http_client.post(str(self.settings.slack_webhook), json={"text": body})
        except Exception as exc:  # pragma: no cover - network errors
            logger.error("Failed to send Slack alert: %s", exc)

    async def _send_email(self, subject: str, body: str) -> None:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.settings.smtp_sender
        message["To"] = ", ".join(self.settings.email_recipients)
        message.set_content(body)

        def _send() -> None:
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port or 25) as client:
                client.starttls()
                if self.settings.smtp_username and self.settings.smtp_password:
                    client.login(
                        self.settings.smtp_username,
                        self.settings.smtp_password.get_secret_value(),
                    )
                client.send_message(message)

        try:
            await asyncio.to_thread(_send)
        except Exception as exc:  # pragma: no cover - SMTP errors
            logger.error("Failed to send email alert: %s", exc)
