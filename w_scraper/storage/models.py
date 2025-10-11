from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(AsyncAttrs, DeclarativeBase):
    pass


JSONType = JSONB().with_variant(sa.JSON(), "sqlite").with_variant(sa.JSON(), "mysql")


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(sa.String(36), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    status: Mapped[str] = mapped_column(sa.String(32), default="running")

    pages: Mapped[list["Page"]] = relationship("Page", back_populates="run", cascade="all,delete")


class Page(Base):
    __tablename__ = "pages"
    __table_args__ = (UniqueConstraint("url", "checksum", name="uq_page_url_checksum"),)

    id: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(sa.String(36), ForeignKey("runs.id", ondelete="CASCADE"))
    url: Mapped[str] = mapped_column(sa.Text, nullable=False)
    status_code: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    title: Mapped[str | None] = mapped_column(sa.Text)
    company_name: Mapped[str | None] = mapped_column(sa.Text)
    published_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    file_type: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    file_size: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    checksum: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    crawl_timestamp: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    contact_points: Mapped[list[str] | None] = mapped_column(JSONType)
    addresses: Mapped[list[str] | None] = mapped_column(JSONType)
    raw_metadata: Mapped[dict[str, str] | None] = mapped_column(JSONType)
    extracted_text: Mapped[str | None] = mapped_column(sa.Text)
    referer: Mapped[str | None] = mapped_column(sa.Text)

    run: Mapped["Run"] = relationship("Run", back_populates="pages")
    file: Mapped["File"] = relationship("File", back_populates="page", uselist=False, cascade="all,delete")
    entities: Mapped[list["Entity"]] = relationship("Entity", back_populates="page", cascade="all,delete")


class File(Base):
    __tablename__ = "files"

    id: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True, autoincrement=True)
    page_id: Mapped[int] = mapped_column(sa.BigInteger, ForeignKey("pages.id", ondelete="CASCADE"))
    url: Mapped[str] = mapped_column(sa.Text, nullable=False)
    storage_path: Mapped[str] = mapped_column(sa.Text, nullable=False)
    content_type: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    extension: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    size: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    checksum: Mapped[str] = mapped_column(sa.String(128), nullable=False)

    page: Mapped["Page"] = relationship("Page", back_populates="file")


class Entity(Base):
    __tablename__ = "entities"

    id: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True, autoincrement=True)
    page_id: Mapped[int] = mapped_column(sa.BigInteger, ForeignKey("pages.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    value: Mapped[str] = mapped_column(sa.Text, nullable=False)
    context: Mapped[str | None] = mapped_column(sa.Text)

    page: Mapped["Page"] = relationship("Page", back_populates="entities")


class ConsentLog(Base):
    __tablename__ = "consent_logs"

    id: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    consent_source: Mapped[str | None] = mapped_column(sa.Text)
    document_path: Mapped[str | None] = mapped_column(sa.Text)
    recorded_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
```}