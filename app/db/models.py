import enum
from datetime import datetime, date
from uuid import uuid4

from sqlalchemy import (
    String, Text, Integer, BigInteger, Numeric, Boolean, Date, DateTime,
    ForeignKey, Index, JSON, ARRAY, CheckConstraint, UniqueConstraint,
    func, text
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB


class Base(DeclarativeBase):
    pass


# ── Enums ──────────────────────────────────────────────────────

class SourceType(str, enum.Enum):
    utility_water = "utility_water"
    utility_gas = "utility_gas"
    utility_electric = "utility_electric"
    card_system = "card_system"
    bank_deposit = "bank_deposit"
    payroll = "payroll"
    soap_inventory = "soap_inventory"
    manual_entry = "manual_entry"


class MachineType(str, enum.Enum):
    washer = "washer"
    dryer = "dryer"
    soap_vend = "soap_vend"
    other = "other"


class DocStatus(str, enum.Enum):
    pending = "pending"
    processing = "processing"
    completed = "completed"
    failed = "failed"
    manual_review = "manual_review"


class ReconStatus(str, enum.Enum):
    running = "running"
    completed = "completed"
    failed = "failed"


class Severity(str, enum.Enum):
    info = "info"
    warning = "warning"
    alert = "alert"
    critical = "critical"


class MetricType(str, enum.Enum):
    # Utility
    water_gallons = "water_gallons"
    water_cost = "water_cost"
    gas_therms = "gas_therms"
    gas_cost = "gas_cost"
    electric_kwh = "electric_kwh"
    electric_cost = "electric_cost"
    # Card system
    card_cycles = "card_cycles"
    card_revenue = "card_revenue"
    card_avg_vend = "card_avg_vend"
    # Bank
    bank_deposit_total = "bank_deposit_total"
    bank_deposit_count = "bank_deposit_count"
    # Payroll
    payroll_hours = "payroll_hours"
    payroll_cost = "payroll_cost"
    payroll_headcount = "payroll_headcount"
    # Soap/vending
    soap_units_sold = "soap_units_sold"
    soap_revenue = "soap_revenue"
    soap_inventory_units = "soap_inventory_units"
    # Derived
    implied_cycles_water = "implied_cycles_water"
    implied_revenue_water = "implied_revenue_water"
    revenue_variance = "revenue_variance"
    cycle_variance = "cycle_variance"


class Granularity(str, enum.Enum):
    daily = "daily"
    weekly = "weekly"
    monthly = "monthly"
    billing_cycle = "billing_cycle"


# ── Core Tables ────────────────────────────────────────────────

class Customer(Base):
    __tablename__ = "customer"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    uuid: Mapped[str] = mapped_column(UUID(as_uuid=False), default=lambda: str(uuid4()), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    phone: Mapped[str | None] = mapped_column(Text)
    company_name: Mapped[str | None] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(Text, default="America/New_York", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    locations: Mapped[list["Location"]] = relationship(back_populates="customer", cascade="all, delete-orphan")
    digest_logs: Mapped[list["DigestLog"]] = relationship(back_populates="customer")


class Location(Base):
    __tablename__ = "location"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    uuid: Mapped[str] = mapped_column(UUID(as_uuid=False), default=lambda: str(uuid4()), unique=True, nullable=False)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customer.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    address: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str | None] = mapped_column(Text)
    zip_code: Mapped[str | None] = mapped_column(Text)
    inbound_email: Mapped[str | None] = mapped_column(Text, unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    customer: Mapped["Customer"] = relationship(back_populates="locations")
    machines: Mapped[list["Machine"]] = relationship(back_populates="location", cascade="all, delete-orphan")
    data_sources: Mapped[list["DataSource"]] = relationship(back_populates="location", cascade="all, delete-orphan")
    configs: Mapped[list["LocationConfig"]] = relationship(back_populates="location", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_location_customer", "customer_id"),
    )


class Machine(Base):
    __tablename__ = "machine"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("location.id", ondelete="CASCADE"), nullable=False)
    machine_type: Mapped[MachineType] = mapped_column(nullable=False)
    label: Mapped[str | None] = mapped_column(Text)
    manufacturer: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    gallons_per_cycle: Mapped[float | None] = mapped_column(Numeric(6, 2))
    avg_cycle_price: Mapped[float | None] = mapped_column(Numeric(8, 2))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    location: Mapped["Location"] = relationship(back_populates="machines")

    __table_args__ = (
        Index("idx_machine_location", "location_id"),
    )


class DataSource(Base):
    __tablename__ = "data_source"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("location.id", ondelete="CASCADE"), nullable=False)
    source_type: Mapped[SourceType] = mapped_column(nullable=False)
    provider_name: Mapped[str | None] = mapped_column(Text)
    config_json: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    location: Mapped["Location"] = relationship(back_populates="data_sources")
    raw_documents: Mapped[list["RawDocument"]] = relationship(back_populates="data_source")

    __table_args__ = (
        Index("idx_data_source_location", "location_id"),
        UniqueConstraint("location_id", "source_type", "provider_name", name="idx_data_source_unique"),
    )


# ── Ingestion Tables ──────────────────────────────────────────

class InboundEmail(Base):
    __tablename__ = "inbound_email"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    uuid: Mapped[str] = mapped_column(UUID(as_uuid=False), default=lambda: str(uuid4()), unique=True, nullable=False)
    location_id: Mapped[int | None] = mapped_column(ForeignKey("location.id"))
    sender_email: Mapped[str] = mapped_column(Text, nullable=False)
    sender_domain: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    raw_s3_key: Mapped[str] = mapped_column(Text, nullable=False)
    mailgun_message_id: Mapped[str | None] = mapped_column(Text, unique=True)
    processed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    documents: Mapped[list["Document"]] = relationship(back_populates="inbound_email")

    __table_args__ = (
        Index("idx_inbound_sender_domain", "sender_domain"),
        Index("idx_inbound_location", "location_id"),
    )


class Document(Base):
    __tablename__ = "document"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    uuid: Mapped[str] = mapped_column(UUID(as_uuid=False), default=lambda: str(uuid4()), unique=True, nullable=False)
    inbound_email_id: Mapped[int | None] = mapped_column(ForeignKey("inbound_email.id"))
    location_id: Mapped[int | None] = mapped_column(ForeignKey("location.id"))
    document_type: Mapped[str] = mapped_column(Text, nullable=False)
    document_subtype: Mapped[str | None] = mapped_column(Text)
    source_filename: Mapped[str | None] = mapped_column(Text)
    mime_type: Mapped[str | None] = mapped_column(Text)
    s3_key: Mapped[str] = mapped_column(Text, nullable=False)
    extraction_status: Mapped[DocStatus] = mapped_column(default=DocStatus.pending, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    inbound_email: Mapped["InboundEmail | None"] = relationship(back_populates="documents")
    extraction: Mapped["Extraction | None"] = relationship(back_populates="document", uselist=False)

    __table_args__ = (
        Index("idx_doc_status", "extraction_status"),
        Index("idx_doc_type", "document_type"),
        Index("idx_doc_location", "location_id"),
    )


class Extraction(Base):
    __tablename__ = "extraction"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("document.id"), nullable=False)
    location_id: Mapped[int | None] = mapped_column(ForeignKey("location.id"))
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    document_type: Mapped[str] = mapped_column(Text, nullable=False)

    # Utility metrics
    electric_kwh: Mapped[float | None] = mapped_column(Numeric)
    electric_cost: Mapped[float | None] = mapped_column(Numeric)
    gas_therms: Mapped[float | None] = mapped_column(Numeric)
    gas_cost: Mapped[float | None] = mapped_column(Numeric)
    water_gallons: Mapped[float | None] = mapped_column(Numeric)
    water_cost: Mapped[float | None] = mapped_column(Numeric)
    sewer_cost: Mapped[float | None] = mapped_column(Numeric)

    # Card system metrics
    transaction_count: Mapped[int | None] = mapped_column(Integer)
    transaction_gross: Mapped[float | None] = mapped_column(Numeric)
    transaction_net: Mapped[float | None] = mapped_column(Numeric)
    processor_fees: Mapped[float | None] = mapped_column(Numeric)

    # Bank metrics
    deposit_count: Mapped[int | None] = mapped_column(Integer)
    deposit_total: Mapped[float | None] = mapped_column(Numeric)

    # Payroll metrics
    payroll_hours: Mapped[float | None] = mapped_column(Numeric)
    payroll_gross: Mapped[float | None] = mapped_column(Numeric)
    payroll_net: Mapped[float | None] = mapped_column(Numeric)
    employee_count: Mapped[int | None] = mapped_column(Integer)

    # Extraction metadata
    confidence_score: Mapped[float | None] = mapped_column(Numeric)
    extraction_method: Mapped[str | None] = mapped_column(Text)
    llm_model: Mapped[str | None] = mapped_column(Text)
    raw_llm_response: Mapped[dict | None] = mapped_column(JSONB)
    extraction_errors: Mapped[dict | None] = mapped_column(JSONB)
    reviewed_by: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    document: Mapped["Document"] = relationship(back_populates="extraction")

    __table_args__ = (
        Index("idx_ext_location_period", "location_id", "period_start"),
        Index("idx_ext_type", "document_type"),
    )


# ── Normalization & Reconciliation ─────────────────────────────

class NormalizedReading(Base):
    __tablename__ = "normalized_reading"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("location.id", ondelete="CASCADE"), nullable=False)
    source_type: Mapped[SourceType] = mapped_column(nullable=False)
    metric: Mapped[MetricType] = mapped_column(nullable=False)
    value: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    granularity: Mapped[Granularity] = mapped_column(default=Granularity.monthly, nullable=False)
    confidence_score: Mapped[float] = mapped_column(Numeric(3, 2), default=1.0, nullable=False)
    raw_document_id: Mapped[int | None] = mapped_column(ForeignKey("raw_document.id"))
    machine_id: Mapped[int | None] = mapped_column(ForeignKey("machine.id"))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("idx_nr_location_period", "location_id", "period_start", "period_end"),
        Index("idx_nr_location_metric", "location_id", "metric", "period_start"),
        Index("idx_nr_source_type", "source_type", "location_id", "period_start"),
    )


class RawDocument(Base):
    __tablename__ = "raw_document"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    data_source_id: Mapped[int] = mapped_column(ForeignKey("data_source.id", ondelete="CASCADE"), nullable=False)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    file_hash: Mapped[str] = mapped_column(Text, nullable=False)
    file_size_bytes: Mapped[int | None] = mapped_column(Integer)
    mime_type: Mapped[str | None] = mapped_column(Text)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    status: Mapped[DocStatus] = mapped_column(default=DocStatus.pending, nullable=False)
    parse_errors: Mapped[dict | None] = mapped_column(JSONB)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    parsed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    data_source: Mapped["DataSource"] = relationship(back_populates="raw_documents")

    __table_args__ = (
        Index("idx_raw_doc_source", "data_source_id"),
        UniqueConstraint("data_source_id", "file_hash", name="idx_raw_doc_hash"),
    )


class LocationConfig(Base):
    __tablename__ = "location_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("location.id", ondelete="CASCADE"), nullable=False)
    config_key: Mapped[str] = mapped_column(Text, nullable=False)
    config_value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, server_default=text("CURRENT_DATE"), nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    location: Mapped["Location"] = relationship(back_populates="configs")

    __table_args__ = (
        Index("idx_loc_config_lookup", "location_id", "config_key", "effective_from"),
    )


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_run"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("location.id", ondelete="CASCADE"), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[ReconStatus] = mapped_column(default=ReconStatus.running, nullable=False)
    triggered_by: Mapped[str] = mapped_column(Text, default="scheduler", nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary_json: Mapped[dict | None] = mapped_column(JSONB)

    results: Mapped[list["ReconciliationResult"]] = relationship(back_populates="run", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_recon_run_location", "location_id", "period_start"),
    )


class ReconciliationResult(Base):
    __tablename__ = "reconciliation_result"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("reconciliation_run.id", ondelete="CASCADE"), nullable=False)
    rule_name: Mapped[str] = mapped_column(Text, nullable=False)

    expected_value: Mapped[float | None] = mapped_column(Numeric(14, 4))
    actual_value: Mapped[float | None] = mapped_column(Numeric(14, 4))
    variance: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    variance_pct: Mapped[float | None] = mapped_column(Numeric(8, 4))

    confidence_band_low: Mapped[float | None] = mapped_column(Numeric(14, 4))
    confidence_band_high: Mapped[float | None] = mapped_column(Numeric(14, 4))
    confidence_score: Mapped[float] = mapped_column(Numeric(3, 2), default=1.0, nullable=False)

    severity: Mapped[Severity] = mapped_column(default=Severity.info, nullable=False)
    is_anomaly: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    contributing_reading_ids: Mapped[list | None] = mapped_column(ARRAY(Integer))
    drill_down_json: Mapped[dict | None] = mapped_column(JSONB)
    explanation: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    run: Mapped["ReconciliationRun"] = relationship(back_populates="results")
    anomaly_logs: Mapped[list["AnomalyLog"]] = relationship(back_populates="result")

    __table_args__ = (
        Index("idx_recon_result_run", "run_id"),
    )


class AnomalyLog(Base):
    __tablename__ = "anomaly_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("location.id", ondelete="CASCADE"), nullable=False)
    result_id: Mapped[int] = mapped_column(ForeignKey("reconciliation_result.id", ondelete="CASCADE"), nullable=False)
    rule_name: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[Severity] = mapped_column(nullable=False)
    variance_pct: Mapped[float | None] = mapped_column(Numeric(8, 4))
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    acknowledged_by: Mapped[str | None] = mapped_column(Text)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    result: Mapped["ReconciliationResult"] = relationship(back_populates="anomaly_logs")

    __table_args__ = (
        Index("idx_anomaly_location_period", "location_id", "period_start"),
    )


class DigestLog(Base):
    __tablename__ = "digest_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customer.id", ondelete="CASCADE"), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_to: Mapped[str] = mapped_column(Text, nullable=False)
    digest_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    html_snapshot: Mapped[str | None] = mapped_column(Text)

    customer: Mapped["Customer"] = relationship(back_populates="digest_logs")

    __table_args__ = (
        Index("idx_digest_customer", "customer_id", "period_start"),
    )
