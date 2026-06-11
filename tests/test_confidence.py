"""Tests for confidence scoring."""
from datetime import date
from app.extract.schemas import (
    ExtractionResult, UtilityBillExtraction, CardSystemExtraction,
)
from app.extract.confidence import score_extraction, needs_review


def _make_result(data=None, errors=None):
    return ExtractionResult(
        document_type="utility_bill",
        data=data,
        extraction_method="llm",
        errors=errors or [],
    )


def test_perfect_extraction():
    data = UtilityBillExtraction(
        provider_name="PECO",
        period_start=date(2026, 3, 1),
        period_end=date(2026, 3, 31),
        utility_type="electric",
        usage_amount=4200.0,
        usage_unit="kWh",
        total_charge=588.00,
        amount_due=588.00,
    )
    result = _make_result(data=data)
    score = score_extraction(result)
    assert score >= 0.9


def test_no_data_low_confidence():
    result = _make_result(data=None, errors=["parse failed"])
    score = score_extraction(result)
    assert score < 0.3


def test_needs_review_threshold():
    result = _make_result(data=None, errors=["failed"])
    result.confidence_score = score_extraction(result)
    assert needs_review(result) is True


def test_good_extraction_no_review():
    data = UtilityBillExtraction(
        provider_name="PECO",
        period_start=date(2026, 3, 1),
        period_end=date(2026, 3, 31),
        utility_type="electric",
        usage_amount=4200.0,
        usage_unit="kWh",
        total_charge=588.00,
        amount_due=588.00,
    )
    result = _make_result(data=data)
    result.confidence_score = score_extraction(result)
    assert needs_review(result) is False
