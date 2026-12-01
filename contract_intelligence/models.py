"""Release-scoped relational observations, never mutable compiled state."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Computed, DateTime, ForeignKey,
                        ForeignKeyConstraint, Identity, Index, Integer, Numeric,
                        String, Text, UniqueConstraint, text)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from pgvector.sqlalchemy import Vector
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Process(Base):
    __tablename__ = "procurement_process"
    ocid: Mapped[str] = mapped_column(Text, primary_key=True)
    __table_args__ = (CheckConstraint("length(ocid) > 0", name="process_ocid_nonempty"),)


class SourceResponse(Base):
    __tablename__ = "source_response"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source_url: Mapped[str] = mapped_column(Text)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    body_sha256: Mapped[str] = mapped_column(String(64))
    byte_count: Mapped[int] = mapped_column(BigInteger)
    raw_file: Mapped[str] = mapped_column(Text)
    __table_args__ = (
        UniqueConstraint("source_url", "retrieved_at", "body_sha256", name="source_capture_unique"),
        CheckConstraint("body_sha256 ~ '^[0-9a-f]{64}$'", name="source_hash_valid"),
        CheckConstraint("byte_count >= 0", name="source_size_nonnegative"),
        Index("ix_source_hash", "body_sha256"),
    )


class Release(Base):
    __tablename__ = "procurement_release"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    ocid: Mapped[str] = mapped_column(ForeignKey("procurement_process.ocid"))
    release_id: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    payload_sha256: Mapped[str] = mapped_column(String(64))
    __table_args__ = (
        UniqueConstraint("ocid", "release_id", name="release_identity_unique"),
        CheckConstraint("length(release_id) > 0", name="release_id_nonempty"),
        CheckConstraint("payload_sha256 ~ '^[0-9a-f]{64}$'", name="release_hash_valid"),
        Index("ix_release_process_date", "ocid", "published_at"),
        Index("ix_release_publication", "published_at"),
    )


class ReleaseSource(Base):
    __tablename__ = "release_source"
    release_pk: Mapped[int] = mapped_column(ForeignKey("procurement_release.id"), primary_key=True)
    response_id: Mapped[int] = mapped_column(ForeignKey("source_response.id"), primary_key=True)
    location: Mapped[str] = mapped_column(Text, primary_key=True)


class Party(Base):
    __tablename__ = "party"
    release_pk: Mapped[int] = mapped_column(ForeignKey("procurement_release.id"), primary_key=True)
    local_id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str | None] = mapped_column(Text)
    roles: Mapped[list[str]] = mapped_column(ARRAY(Text))
    reference_only: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    payload: Mapped[dict] = mapped_column(JSONB)


class PartyIdentifier(Base):
    __tablename__ = "party_identifier"
    release_pk: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    party_id: Mapped[str] = mapped_column(Text, primary_key=True)
    scheme: Mapped[str] = mapped_column(Text, primary_key=True)
    identifier: Mapped[str] = mapped_column(Text, primary_key=True)
    is_primary: Mapped[bool] = mapped_column(Boolean)
    __table_args__ = (
        ForeignKeyConstraint(["release_pk", "party_id"], ["party.release_pk", "party.local_id"]),
        CheckConstraint("length(scheme) > 0 AND length(identifier) > 0", name="party_identifier_nonempty"),
        Index("ix_party_identifier_lookup", "scheme", "identifier"),
    )


class Buyer(Base):
    __tablename__ = "buyer"
    release_pk: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    party_id: Mapped[str] = mapped_column(Text)
    __table_args__ = (ForeignKeyConstraint(["release_pk", "party_id"], ["party.release_pk", "party.local_id"]),)


class MoneyColumns:
    amount: Mapped[Decimal | None] = mapped_column(Numeric())
    amount_gross: Mapped[Decimal | None] = mapped_column(Numeric())
    currency: Mapped[str | None] = mapped_column(String(3))


class Tender(MoneyColumns, Base):
    __tablename__ = "tender"
    release_pk: Mapped[int] = mapped_column(ForeignKey("procurement_release.id"), primary_key=True)
    title: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (CheckConstraint("currency IS NULL OR currency ~ '^[A-Z]{3}$'", name="tender_currency_valid"),)


class Award(MoneyColumns, Base):
    __tablename__ = "award"
    release_pk: Mapped[int] = mapped_column(ForeignKey("procurement_release.id"), primary_key=True)
    local_id: Mapped[str] = mapped_column(Text, primary_key=True)
    status: Mapped[str | None] = mapped_column(Text)
    reference_only: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    payload: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (CheckConstraint("currency IS NULL OR currency ~ '^[A-Z]{3}$'", name="award_currency_valid"),)


class AwardSupplier(Base):
    __tablename__ = "award_supplier"
    release_pk: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    award_id: Mapped[str] = mapped_column(Text, primary_key=True)
    party_id: Mapped[str] = mapped_column(Text, primary_key=True)
    __table_args__ = (
        ForeignKeyConstraint(["release_pk", "award_id"], ["award.release_pk", "award.local_id"]),
        ForeignKeyConstraint(["release_pk", "party_id"], ["party.release_pk", "party.local_id"]),
        Index("ix_supplier_party", "release_pk", "party_id"),
    )


class Contract(MoneyColumns, Base):
    __tablename__ = "contract"
    release_pk: Mapped[int] = mapped_column(ForeignKey("procurement_release.id"), primary_key=True)
    local_id: Mapped[str] = mapped_column(Text, primary_key=True)
    award_id: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    date_signed: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(["release_pk", "award_id"], ["award.release_pk", "award.local_id"]),
        CheckConstraint("currency IS NULL OR currency ~ '^[A-Z]{3}$'", name="contract_currency_valid"),
        Index("ix_contract_end", "end_date"),
    )


class ReleaseConflict(Base):
    __tablename__ = "release_conflict"
    release_pk: Mapped[int] = mapped_column(ForeignKey("procurement_release.id"), primary_key=True)
    response_id: Mapped[int] = mapped_column(ForeignKey("source_response.id"), primary_key=True)
    location: Mapped[str] = mapped_column(Text, primary_key=True)
    incoming_sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    incoming_payload: Mapped[dict] = mapped_column(JSONB)


class SupplierEntity(Base):
    __tablename__ = 'supplier_entity'
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    company_number: Mapped[str] = mapped_column(String(8), unique=True)
    verified: Mapped[bool] = mapped_column(Boolean, server_default=text('false'))


class SupplierAlias(Base):
    __tablename__ = 'supplier_alias'
    release_pk: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    party_id: Mapped[str] = mapped_column(Text, primary_key=True)
    entity_id: Mapped[int | None] = mapped_column(ForeignKey('supplier_entity.id'))
    original_name: Mapped[str | None] = mapped_column(Text)
    method: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(['release_pk', 'party_id'], ['party.release_pk', 'party.local_id']),
        Index('ix_alias_entity', 'entity_id'),
    )


class SearchDocument(Base):
    __tablename__ = 'search_document'
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ocid: Mapped[str] = mapped_column(ForeignKey('procurement_process.ocid'))
    local_id: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    buyer_name: Mapped[str | None] = mapped_column(Text)
    supplier_names: Mapped[list[str]] = mapped_column(ARRAY(Text))
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text))
    amount: Mapped[Decimal | None] = mapped_column(Numeric())
    currency: Mapped[str | None] = mapped_column(String(3))
    start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSONB)
    evidence: Mapped[dict] = mapped_column(JSONB)
    release_ids: Mapped[list[str]] = mapped_column(ARRAY(Text))
    content_sha256: Mapped[str] = mapped_column(String(64))
    search_vector: Mapped[Any] = mapped_column(TSVECTOR, Computed("to_tsvector('english', body)", persisted=True))
    __table_args__ = (
        UniqueConstraint('ocid', 'kind', 'local_id', 'valid_from', name='document_version_unique'),
        Index('ix_document_fts', 'search_vector', postgresql_using='gin'),
        Index('ix_document_time', 'valid_from', 'valid_to'),
        Index('ix_document_expiry', 'end_date'),
        Index('ix_document_value', 'currency', 'amount'),
        CheckConstraint("kind IN ('contract', 'award', 'tender')", name='document_kind_valid'),
    )


class DocumentEmbedding(Base):
    __tablename__ = 'document_embedding'
    document_id: Mapped[str] = mapped_column(ForeignKey('search_document.id', ondelete='CASCADE'), primary_key=True)
    model_name: Mapped[str] = mapped_column(Text)
    model_revision: Mapped[str] = mapped_column(Text)
    content_sha256: Mapped[str] = mapped_column(String(64))
    embedding: Mapped[Any] = mapped_column(Vector(384))
