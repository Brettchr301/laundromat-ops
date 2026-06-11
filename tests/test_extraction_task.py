"""Tests for extraction task helper functions with mocked external services."""
import pytest
from datetime import date
from unittest.mock import patch, MagicMock

from app.tasks.extraction_tasks import _extraction_to_db, _create_normalized_readings
from app.extract.schemas import (
    ExtractionResult,
    UtilityBillExtraction,
    BankStatementExtraction,
    CardSystemExtraction,
    PayrollExtraction,
)
from app.db.models import (
    Document, Extraction, NormalizedReading, DocStatus,
    SourceType, MetricType, Granularity,
)
from tests.factories import make_customer, make_location, make_document


# ── Helpers ────────────────────────────────────────────────────

def _make_document_stub(location_id=1, doc_type="utility_bill", subtype="electric"):
    """Create a minimal Document-like object for testing helpers without DB."""
    doc = MagicMock(spec=Document)
    doc.id = 99
    doc.location_id = location_id
    doc.document_type = doc_type
    doc.document_subtype = subtype
    return doc


# ── _extraction_to_db tests ────────────────────────────────────

def test_extraction_to_db_utility_bill():
    data = UtilityBillExtraction(
        provider_name="PECO Energy",
        period_start=date(2026, 3, 1),
        period_end=date(2026, 3, 31),
        utility_type="electric",
        usage_amount=4200.0,
        usage_unit="kWh",
        total_charge=588.00,
    )
    result = ExtractionResult(
        document_type="utility_bill",
        data=data,
        extraction_method="llm",
        confidence_score=0.95,
    )
    doc = _make_document_stub(location_id=10, doc_type="utility_bill")
    ext = _extraction_to_db(result, doc)

    assert ext.electric_kwh == 4200.0
    assert ext.electric_cost == 588.00
    assert ext.period_start == date(2026, 3, 1)
    assert ext.period_end == date(2026, 3, 31)
    assert ext.document_id == 99
    assert ext.location_id == 10


def test_extraction_to_db_bank_statement():
    data = BankStatementExtraction(
        bank_name="PNC Bank",
        period_start=date(2026, 3, 1),
        period_end=date(2026, 3, 31),
        total_deposits=12250.0,
        deposit_count=22,
    )
    result = ExtractionResult(
        document_type="bank_statement",
        data=data,
        extraction_method="llm",
        confidence_score=0.9,
    )
    doc = _make_document_stub(doc_type="bank_statement")
    ext = _extraction_to_db(result, doc)

    assert ext.deposit_count == 22
    assert ext.deposit_total == 12250.0


def test_extraction_to_db_card_system():
    data = CardSystemExtraction(
        provider_name="FasCard",
        period_start=date(2026, 3, 1),
        period_end=date(2026, 3, 31),
        total_cycles=2500,
        gross_revenue=12250.0,
        net_revenue=11637.50,
        processing_fees=612.50,
    )
    result = ExtractionResult(
        document_type="card_system",
        data=data,
        extraction_method="llm",
        confidence_score=0.92,
    )
    doc = _make_document_stub(doc_type="card_system")
    ext = _extraction_to_db(result, doc)

    assert ext.transaction_count == 2500
    assert ext.transaction_gross == 12250.0
    assert ext.transaction_net == 11637.50
    assert ext.processor_fees == 612.50


def test_extraction_to_db_payroll():
    data = PayrollExtraction(
        provider_name="Gusto",
        period_start=date(2026, 3, 1),
        period_end=date(2026, 3, 31),
        total_hours=320.0,
        gross_pay=4640.0,
        net_pay=3712.0,
        employee_count=4,
    )
    result = ExtractionResult(
        document_type="payroll",
        data=data,
        extraction_method="llm",
        confidence_score=0.88,
    )
    doc = _make_document_stub(doc_type="payroll")
    ext = _extraction_to_db(result, doc)

    assert ext.payroll_hours == 320.0
    assert ext.payroll_gross == 4640.0
    assert ext.payroll_net == 3712.0
    assert ext.employee_count == 4


def test_extraction_to_db_no_data_returns_empty():
    result = ExtractionResult(
        document_type="utility_bill",
        data=None,
        extraction_method="llm",
        confidence_score=0.0,
        errors=["No tool_use block found"],
    )
    doc = _make_document_stub()
    ext = _extraction_to_db(result, doc)

    assert ext.electric_kwh is None
    assert ext.electric_cost is None
    assert ext.deposit_count is None
    assert ext.transaction_count is None


def test_extraction_to_db_confidence_preserved():
    data = UtilityBillExtraction(
        provider_name="Test",
        period_start=date(2026, 3, 1),
        period_end=date(2026, 3, 31),
        utility_type="electric",
        total_charge=100.0,
    )
    result = ExtractionResult(
        document_type="utility_bill",
        data=data,
        extraction_method="llm",
        confidence_score=0.73,
    )
    doc = _make_document_stub()
    ext = _extraction_to_db(result, doc)

    assert ext.confidence_score == 0.73
    assert ext.extraction_method == "llm"


def test_extraction_to_db_errors_stored_as_json():
    result = ExtractionResult(
        document_type="utility_bill",
        data=None,
        extraction_method="llm",
        confidence_score=0.0,
        errors=["API error: 500", "Timeout"],
    )
    doc = _make_document_stub()
    ext = _extraction_to_db(result, doc)

    assert ext.extraction_errors is not None
    assert ext.extraction_errors["errors"] == ["API error: 500", "Timeout"]


# ── _create_normalized_readings tests ──────────────────────────

def _make_extraction_stub(**kwargs):
    """Create a minimal Extraction-like object for testing normalized readings."""
    defaults = dict(
        period_start=date(2026, 3, 1),
        period_end=date(2026, 3, 31),
        confidence_score=0.95,
        electric_kwh=None,
        electric_cost=None,
        gas_therms=None,
        gas_cost=None,
        water_gallons=None,
        water_cost=None,
        transaction_count=None,
        transaction_gross=None,
        deposit_total=None,
        deposit_count=None,
        payroll_hours=None,
        payroll_gross=None,
        employee_count=None,
    )
    defaults.update(kwargs)
    return MagicMock(**defaults)


def test_create_normalized_readings_utility():
    ext = _make_extraction_stub(electric_kwh=4200.0, electric_cost=588.0)
    doc = _make_document_stub(location_id=10)
    readings = _create_normalized_readings(ext, doc)

    metrics = [(r.source_type, r.metric) for r in readings]
    assert (SourceType.utility_electric, MetricType.electric_kwh) in metrics
    assert (SourceType.utility_electric, MetricType.electric_cost) in metrics

    kwh_reading = next(r for r in readings if r.metric == MetricType.electric_kwh)
    assert float(kwh_reading.value) == 4200.0


def test_create_normalized_readings_card():
    ext = _make_extraction_stub(transaction_count=2500, transaction_gross=12250.0)
    doc = _make_document_stub(location_id=10)
    readings = _create_normalized_readings(ext, doc)

    metrics = [(r.source_type, r.metric) for r in readings]
    assert (SourceType.card_system, MetricType.card_cycles) in metrics
    assert (SourceType.card_system, MetricType.card_revenue) in metrics


def test_create_normalized_readings_skips_zero_values():
    ext = _make_extraction_stub(electric_kwh=0, electric_cost=0.0)
    doc = _make_document_stub(location_id=10)
    readings = _create_normalized_readings(ext, doc)

    metrics = [r.metric for r in readings]
    assert MetricType.electric_kwh not in metrics
    assert MetricType.electric_cost not in metrics


def test_create_normalized_readings_skips_none_values():
    ext = _make_extraction_stub()  # all None by default
    doc = _make_document_stub(location_id=10)
    readings = _create_normalized_readings(ext, doc)
    assert readings == []


def test_create_normalized_readings_no_period_returns_empty():
    ext = _make_extraction_stub(
        period_start=None,
        period_end=None,
        electric_kwh=4200.0,
    )
    doc = _make_document_stub(location_id=10)
    readings = _create_normalized_readings(ext, doc)
    assert readings == []
