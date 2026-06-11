"""Tests for app.extract.schemas — Pydantic extraction models."""
import pytest
from datetime import date
from pydantic import ValidationError

from app.extract.schemas import (
    UtilityBillExtraction,
    BankStatementExtraction,
    CardSystemExtraction,
    PayrollExtraction,
    ExtractionResult,
    DepositLine,
)


class TestUtilityBillExtraction:
    def test_valid(self):
        bill = UtilityBillExtraction(
            provider_name="PECO",
            period_start=date(2026, 3, 1),
            period_end=date(2026, 3, 31),
            utility_type="electric",
            total_charge=150.00,
        )
        assert bill.provider_name == "PECO"
        assert bill.total_charge == 150.00

    def test_requires_provider_name(self):
        with pytest.raises(ValidationError):
            UtilityBillExtraction(
                period_start=date(2026, 3, 1),
                period_end=date(2026, 3, 31),
                utility_type="electric",
                total_charge=100.0,
            )

    def test_requires_period_dates(self):
        with pytest.raises(ValidationError):
            UtilityBillExtraction(
                provider_name="PECO",
                utility_type="electric",
                total_charge=100.0,
            )

    @pytest.mark.parametrize("utype", ["electric", "gas", "water", "sewer"])
    def test_utility_type_enum(self, utype):
        bill = UtilityBillExtraction(
            provider_name="Test",
            period_start=date(2026, 1, 1),
            period_end=date(2026, 1, 31),
            utility_type=utype,
            total_charge=50.0,
        )
        assert bill.utility_type == utype

    def test_utility_type_invalid(self):
        with pytest.raises(ValidationError):
            UtilityBillExtraction(
                provider_name="Test",
                period_start=date(2026, 1, 1),
                period_end=date(2026, 1, 31),
                utility_type="nuclear",
                total_charge=50.0,
            )


class TestBankStatementExtraction:
    def test_valid(self):
        stmt = BankStatementExtraction(
            bank_name="Chase",
            period_start=date(2026, 3, 1),
            period_end=date(2026, 3, 31),
            total_deposits=5000.0,
        )
        assert stmt.bank_name == "Chase"

    def test_deposits_default_empty_list(self):
        stmt = BankStatementExtraction(
            bank_name="Chase",
            period_start=date(2026, 3, 1),
            period_end=date(2026, 3, 31),
        )
        assert stmt.deposits == []


class TestCardSystemExtraction:
    def test_valid(self):
        cs = CardSystemExtraction(
            provider_name="FasCard",
            period_start=date(2026, 3, 1),
            period_end=date(2026, 3, 31),
            total_cycles=2500,
            gross_revenue=8750.0,
        )
        assert cs.total_cycles == 2500

    def test_optional_fields(self):
        cs = CardSystemExtraction(
            provider_name="FasCard",
            period_start=date(2026, 3, 1),
            period_end=date(2026, 3, 31),
        )
        assert cs.total_cycles is None
        assert cs.gross_revenue is None
        assert cs.net_revenue is None
        assert cs.processing_fees is None


class TestPayrollExtraction:
    def test_valid(self):
        pr = PayrollExtraction(
            provider_name="Gusto",
            period_start=date(2026, 3, 1),
            period_end=date(2026, 3, 15),
            gross_pay=4000.0,
            net_pay=3200.0,
            employee_count=4,
        )
        assert pr.gross_pay == 4000.0

    def test_optional_fields(self):
        pr = PayrollExtraction(
            provider_name="Gusto",
            period_start=date(2026, 3, 1),
            period_end=date(2026, 3, 15),
        )
        assert pr.total_hours is None
        assert pr.gross_pay is None
        assert pr.net_pay is None
        assert pr.employee_count is None


class TestDepositLine:
    def test_valid(self):
        dl = DepositLine(date=date(2026, 3, 5), description="ATM Deposit", amount=500.0)
        assert dl.amount == 500.0
        assert dl.description == "ATM Deposit"


class TestExtractionResult:
    def test_with_data(self):
        data = UtilityBillExtraction(
            provider_name="PECO",
            period_start=date(2026, 3, 1),
            period_end=date(2026, 3, 31),
            utility_type="electric",
            total_charge=150.0,
        )
        result = ExtractionResult(document_type="utility_bill", data=data)
        assert result.data is not None
        assert result.document_type == "utility_bill"

    def test_without_data(self):
        result = ExtractionResult(document_type="utility_bill")
        assert result.data is None

    def test_with_errors(self):
        result = ExtractionResult(
            document_type="utility_bill",
            errors=["Missing provider", "Bad date"],
        )
        assert len(result.errors) == 2

    def test_default_confidence(self):
        result = ExtractionResult(document_type="utility_bill")
        assert result.confidence_score == 1.0

    def test_default_extraction_method(self):
        result = ExtractionResult(document_type="utility_bill")
        assert result.extraction_method == "unknown"
