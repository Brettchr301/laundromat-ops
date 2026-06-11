"""Pydantic models for extraction output per document type."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class DepositLine(BaseModel):
    date: date
    description: str = ""
    amount: float


class UtilityBillExtraction(BaseModel):
    provider_name: str
    account_number: str | None = None
    period_start: date
    period_end: date
    utility_type: Literal["electric", "gas", "water", "sewer"]
    usage_amount: float | None = None
    usage_unit: str | None = None  # kWh, therms, gallons, ccf
    total_charge: float
    amount_due: float | None = None


class BankStatementExtraction(BaseModel):
    bank_name: str
    account_last4: str | None = None
    period_start: date
    period_end: date
    beginning_balance: float | None = None
    ending_balance: float | None = None
    total_deposits: float | None = None
    deposit_count: int | None = None
    deposits: list[DepositLine] = Field(default_factory=list)


class CardSystemExtraction(BaseModel):
    provider_name: str
    period_start: date
    period_end: date
    total_cycles: int | None = None
    gross_revenue: float | None = None
    net_revenue: float | None = None
    processing_fees: float | None = None


class PayrollExtraction(BaseModel):
    provider_name: str
    period_start: date
    period_end: date
    total_hours: float | None = None
    gross_pay: float | None = None
    net_pay: float | None = None
    employee_count: int | None = None


ExtractionData = UtilityBillExtraction | BankStatementExtraction | CardSystemExtraction | PayrollExtraction


class ExtractionResult(BaseModel):
    document_type: str
    data: ExtractionData | None = None
    confidence_score: float = 1.0
    extraction_method: str = "unknown"
    errors: list[str] = Field(default_factory=list)
