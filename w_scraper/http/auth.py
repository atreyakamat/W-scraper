from __future__ import annotations

import abc
from typing import Any, Dict, Optional

import httpx
from pydantic import HttpUrl

from w_scraper.config import AuthSettings


class AuthStrategy(abc.ABC):
    @abc.abstractmethod
    async def configure_client(self, client: httpx.AsyncClient) -> None:
        """Perform any one-time client configuration (login, token exchange)."""

    @abc.abstractmethod
    async def on_request(self, request: httpx.Request) -> httpx.Request:
        """Mutate or sign the outgoing request as needed."""


class NoAuthStrategy(AuthStrategy):
    async def configure_client(self, client: httpx.AsyncClient) -> None:  # pragma: no cover - trivial
        return

    async def on_request(self, request: httpx.Request) -> httpx.Request:  # pragma: no cover - trivial
        return request


class BasicAuthStrategy(AuthStrategy):
    def __init__(self, username: str, password: str) -> None:
        self.username = username
        self.password = password

    async def configure_client(self, client: httpx.AsyncClient) -> None:
        client.auth = httpx.BasicAuth(self.username, self.password)

    async def on_request(self, request: httpx.Request) -> httpx.Request:
        return request


class TokenAuthStrategy(AuthStrategy):
    def __init__(self, header_name: str, token_prefix: str, token: str) -> None:
        self.header_name = header_name
        self.token_prefix = token_prefix
        self.token = token

    async def configure_client(self, client: httpx.AsyncClient) -> None:  # pragma: no cover - simple header
        client.headers[self.header_name] = self._header_value

    async def on_request(self, request: httpx.Request) -> httpx.Request:
        request.headers[self.header_name] = self._header_value
        return request

    @property
    def _header_value(self) -> str:
        return f"{self.token_prefix} {self.token}".strip()


class FormAuthStrategy(AuthStrategy):
    def __init__(
        self,
        login_url: HttpUrl,
        username: str,
        password: str,
        payload: Optional[Dict[str, str]] = None,
        success_status: int = 200,
        success_url_contains: Optional[str] = None,
    ) -> None:
        self.login_url = str(login_url)
        self.username = username
        self.password = password
        self.payload = payload or {}
        self.success_status = success_status
        self.success_url_contains = success_url_contains
        self._performed = False

    async def configure_client(self, client: httpx.AsyncClient) -> None:
        if self._performed:
            return
        data = {**self.payload}
        data.setdefault("username", self.username)
        data.setdefault("password", self.password)
        response = await client.post(self.login_url, data=data)
        if response.status_code != self.success_status:
            raise PermissionError(
                f"Login failed: status={response.status_code} expected={self.success_status}"
            )
        if self.success_url_contains and self.success_url_contains not in str(response.url):
            raise PermissionError(
                "Login response URL does not match expected success indicator"
            )
        self._performed = True

    async def on_request(self, request: httpx.Request) -> httpx.Request:
        return request


class OAuth2ClientCredentialsStrategy(AuthStrategy):
    def __init__(
        self,
        token_url: HttpUrl,
        client_id: str,
        client_secret: str,
        scopes: Optional[list[str]] = None,
    ) -> None:
        self.token_url = str(token_url)
        self.client_id = client_id
        self.client_secret = client_secret
        self.scopes = scopes or []
        self._token: Optional[str] = None

    async def configure_client(self, client: httpx.AsyncClient) -> None:
        if not self._token:
            await self._refresh_token(client)
        client.headers["Authorization"] = f"Bearer {self._token}"

    async def on_request(self, request: httpx.Request) -> httpx.Request:
        if self._token:
            request.headers["Authorization"] = f"Bearer {self._token}"
        return request

    async def _refresh_token(self, client: httpx.AsyncClient) -> None:
        data = {
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }
        if self.scopes:
            data["scope"] = " ".join(self.scopes)
        response = await client.post(self.token_url, data=data)
        response.raise_for_status()
        payload: Dict[str, Any] = response.json()
        token = payload.get("access_token")
        if not token:
            raise PermissionError("OAuth2 token endpoint did not return access_token")
        self._token = token


class AuthFactory:
    @staticmethod
    def from_settings(settings: AuthSettings) -> AuthStrategy:
        method = settings.method
        if method == "none":
            return NoAuthStrategy()
        if method in {"basic", "form"} and not settings.username:
            raise ValueError("Username required for basic/form authentication.")
        if method == "basic":
            if not settings.password:
                raise ValueError("Password required for basic authentication.")
            return BasicAuthStrategy(settings.username or "", settings.password.get_secret_value())
        if method == "form":
            if not settings.password:
                raise ValueError("Password required for form authentication.")
            if not settings.login_url:
                raise ValueError("login_url must be set for form authentication.")
            return FormAuthStrategy(
                login_url=settings.login_url,
                username=settings.username or "",
                password=settings.password.get_secret_value(),
                payload=settings.login_payload,
                success_status=settings.login_success_status,
                success_url_contains=settings.login_success_url_contains,
            )
        if method == "token":
            if not settings.token:
                raise ValueError("Token required for token authentication.")
            return TokenAuthStrategy(
                header_name=settings.token_header_name,
                token_prefix=settings.token_prefix,
                token=settings.token.get_secret_value(),
            )
        if method == "oauth2":
            if not settings.oauth_token_url:
                raise ValueError("oauth_token_url required for oauth2 authentication.")
            if not settings.oauth_client_id or not settings.oauth_client_secret:
                raise ValueError("Client ID/secret required for oauth2 authentication.")
            return OAuth2ClientCredentialsStrategy(
                token_url=settings.oauth_token_url,
                client_id=settings.oauth_client_id,
                client_secret=settings.oauth_client_secret.get_secret_value(),
                scopes=settings.oauth_scopes,
            )
        raise ValueError(f"Unsupported authentication method: {method}")
