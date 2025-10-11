from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from pathlib import Path
from urllib.parse import urlparse

import aiofiles
import boto3

from w_scraper.config import ObjectStoreSettings
from w_scraper.models import FileArtifact


class ObjectStore(ABC):
    @abstractmethod
    async def store(self, domain: str, artifact: FileArtifact, data: bytes) -> str:
        ...

    @abstractmethod
    async def fetch(self, stored_path: str) -> bytes:
        ...


class LocalObjectStore(ObjectStore):
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    async def store(self, domain: str, artifact: FileArtifact, data: bytes) -> str:
        path = self._build_path(domain, artifact)
        path.parent.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(path, "wb") as handle:
            await handle.write(data)
        return str(path)

    async def fetch(self, stored_path: str) -> bytes:
        async with aiofiles.open(stored_path, "rb") as handle:
            return await handle.read()

    def _build_path(self, domain: str, artifact: FileArtifact) -> Path:
        timestamp = artifact.downloaded_at
        ext = artifact.extension or "bin"
        return (
            self.root
            / domain
            / f"{timestamp:%Y}"
            / f"{timestamp:%m}"
            / f"{timestamp:%d}"
            / f"{artifact.checksum}.{ext}"
        )


class S3ObjectStore(ObjectStore):
    def __init__(self, bucket: str, prefix: str, settings: ObjectStoreSettings) -> None:
        session_kwargs = {}
        if settings.profile_name:
            session_kwargs["profile_name"] = settings.profile_name
        self._session = boto3.session.Session(**session_kwargs)
        client_kwargs = {}
        if settings.region:
            client_kwargs["region_name"] = settings.region
        if settings.endpoint_url:
            client_kwargs["endpoint_url"] = str(settings.endpoint_url)
        if settings.access_key_id and settings.secret_access_key:
            client_kwargs["aws_access_key_id"] = settings.access_key_id
            client_kwargs["aws_secret_access_key"] = settings.secret_access_key.get_secret_value()
        self._client = self._session.client("s3", **client_kwargs)
        self._bucket = bucket
        self._prefix = prefix.strip("/")

    async def store(self, domain: str, artifact: FileArtifact, data: bytes) -> str:
        key = self._build_key(domain, artifact)
        await asyncio.to_thread(
            self._client.put_object,
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=artifact.content_type,
        )
        return f"s3://{self._bucket}/{key}"

    async def fetch(self, stored_path: str) -> bytes:
        parsed = urlparse(stored_path)
        key = parsed.path.lstrip("/")
        response = await asyncio.to_thread(
            self._client.get_object,
            Bucket=parsed.netloc or self._bucket,
            Key=key,
        )
        body = response["Body"].read()
        if isinstance(body, bytes):
            return body
        return body.read()

    def _build_key(self, domain: str, artifact: FileArtifact) -> str:
        timestamp = artifact.downloaded_at
        ext = artifact.extension or "bin"
        parts = [
            self._prefix,
            domain,
            f"{timestamp:%Y}",
            f"{timestamp:%m}",
            f"{timestamp:%d}",
            f"{artifact.checksum}.{ext}",
        ]
        return "/".join(part.strip("/") for part in parts if part)


class ObjectStoreFactory:
    @staticmethod
    def from_settings(settings: ObjectStoreSettings) -> ObjectStore:
        if settings.bucket.startswith("local:"):
            path = settings.bucket.split(":", 1)[1]
            return LocalObjectStore(Path(path).expanduser().resolve())
        if settings.bucket.startswith("s3://"):
            parsed = urlparse(settings.bucket)
            bucket = parsed.netloc
            prefix = parsed.path.lstrip("/")
            return S3ObjectStore(bucket, prefix, settings)
        raise ValueError(f"Unsupported object store bucket: {settings.bucket}")
