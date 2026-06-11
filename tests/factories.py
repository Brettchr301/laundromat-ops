"""Test data factories for creating model instances with sane defaults."""
from datetime import date
from uuid import uuid4

from app.db.models import (
    Customer, Location, Machine, DataSource, LocationConfig,
    NormalizedReading, Document, Extraction, InboundEmail,
    ReconciliationRun, ReconciliationResult, AnomalyLog, DigestLog,
    SourceType, MetricType, MachineType, Granularity, DocStatus,
    ReconStatus, Severity,
)


def make_customer(db, **overrides):
    defaults = dict(
        name="Test Owner",
        email=f"test-{uuid4().hex[:8]}@example.com",
        company_name="Test Laundry LLC",
        timezone="America/New_York",
    )
    defaults.update(overrides)
    obj = Customer(**defaults)
    db.add(obj)
    db.flush()
    return obj


def make_location(db, customer, **overrides):
    defaults = dict(
        customer_id=customer.id,
        name="Test Location",
        address="123 Test St",
        city="Springfield",
        state="IL",
        zip_code="62701",
        inbound_email=f"test-{uuid4().hex[:8]}@ingest.laundromatops.com",
    )
    defaults.update(overrides)
    obj = Location(**defaults)
    db.add(obj)
    db.flush()
    return obj


def make_reading(db, location, source_type, metric, value,
                 period_start=date(2026, 3, 1), period_end=date(2026, 3, 31),
                 granularity=Granularity.monthly, confidence=0.95):
    obj = NormalizedReading(
        location_id=location.id,
        source_type=source_type,
        metric=metric,
        value=value,
        period_start=period_start,
        period_end=period_end,
        granularity=granularity,
        confidence_score=confidence,
    )
    db.add(obj)
    db.flush()
    return obj


def make_config(db, location, key, value, effective_from=date(2025, 1, 1)):
    obj = LocationConfig(
        location_id=location.id,
        config_key=key,
        config_value=value,
        effective_from=effective_from,
    )
    db.add(obj)
    db.flush()
    return obj


def make_document(db, location=None, doc_type="utility_bill", subtype="electric",
                  status=DocStatus.pending, **overrides):
    defaults = dict(
        location_id=location.id if location else None,
        document_type=doc_type,
        document_subtype=subtype,
        source_filename="test_doc.pdf",
        mime_type="application/pdf",
        s3_key=f"raw-emails/test/{uuid4().hex}.pdf",
        extraction_status=status,
    )
    defaults.update(overrides)
    obj = Document(**defaults)
    db.add(obj)
    db.flush()
    return obj


def make_extraction(db, document, **overrides):
    defaults = dict(
        document_id=document.id,
        location_id=document.location_id,
        document_type=document.document_type,
        confidence_score=0.9,
        extraction_method="llm",
    )
    defaults.update(overrides)
    obj = Extraction(**defaults)
    db.add(obj)
    db.flush()
    return obj


def make_recon_run(db, location, period_start=date(2026, 3, 1),
                   period_end=date(2026, 3, 31), **overrides):
    defaults = dict(
        location_id=location.id,
        period_start=period_start,
        period_end=period_end,
        status=ReconStatus.completed,
        triggered_by="test",
        summary_json={"total_anomalies": 0, "worst_severity": "info"},
    )
    defaults.update(overrides)
    obj = ReconciliationRun(**defaults)
    db.add(obj)
    db.flush()
    return obj


def make_recon_result(db, run, **overrides):
    defaults = dict(
        run_id=run.id,
        rule_name="test_rule",
        expected_value=1000.0,
        actual_value=900.0,
        variance=-100.0,
        variance_pct=-10.0,
        confidence_score=0.9,
        severity=Severity.warning,
        is_anomaly=True,
        explanation="Test variance detected",
    )
    defaults.update(overrides)
    obj = ReconciliationResult(**defaults)
    db.add(obj)
    db.flush()
    return obj


def make_anomaly(db, location, result, **overrides):
    defaults = dict(
        location_id=location.id,
        result_id=result.id,
        rule_name=result.rule_name,
        severity=result.severity,
        variance_pct=result.variance_pct,
        period_start=date(2026, 3, 1),
        period_end=date(2026, 3, 31),
    )
    defaults.update(overrides)
    obj = AnomalyLog(**defaults)
    db.add(obj)
    db.flush()
    return obj


def seed_standard_config(db, location):
    """Seed the standard location config for reconciliation tests."""
    configs = [
        ("machine_mix", {"washers": 14, "dryers": 10, "soap_vend": 2}),
        ("avg_gallons_per_cycle", {"default": 18.5}),
        ("avg_cycle_price", {"washer_avg": 3.50, "dryer_avg": 2.00}),
        ("bank_deposit_lag_days", {"typical": 1, "max": 3}),
        ("card_system_fee_pct", {"processing_fee": 0.05}),
        ("anomaly_thresholds", {"cycle_variance_pct": 15, "revenue_variance_pct": 10, "pattern_zscore": 2.5}),
    ]
    for key, value in configs:
        make_config(db, location, key, value)
    return configs


def seed_full_month(db, location, period_start=date(2026, 3, 1), period_end=date(2026, 3, 31),
                    card_cycles=2500, water_gallons=55500.0):
    """Seed a complete set of readings with known values.

    Defaults: 55500 gallons / 18.5 = 3000 implied cycles, 2500 card cycles = 16.7% shrinkage.
    """
    readings = [
        (SourceType.utility_water, MetricType.water_gallons, water_gallons),
        (SourceType.utility_water, MetricType.water_cost, water_gallons * 0.012),
        (SourceType.utility_electric, MetricType.electric_kwh, 4200.0),
        (SourceType.utility_electric, MetricType.electric_cost, 588.0),
        (SourceType.utility_gas, MetricType.gas_therms, 180.0),
        (SourceType.utility_gas, MetricType.gas_cost, 207.0),
        (SourceType.card_system, MetricType.card_cycles, float(card_cycles)),
        (SourceType.card_system, MetricType.card_revenue, card_cycles * 3.50 + int(card_cycles * 0.7) * 2.00),
        (SourceType.bank_deposit, MetricType.bank_deposit_total, (card_cycles * 3.50 + int(card_cycles * 0.7) * 2.00) * 0.95),
        (SourceType.bank_deposit, MetricType.bank_deposit_count, 22.0),
        (SourceType.payroll, MetricType.payroll_hours, 320.0),
        (SourceType.payroll, MetricType.payroll_cost, 4640.0),
        (SourceType.payroll, MetricType.payroll_headcount, 4.0),
    ]
    result = []
    for source, metric, value in readings:
        r = make_reading(db, location, source, metric, value, period_start, period_end)
        result.append(r)
    return result
