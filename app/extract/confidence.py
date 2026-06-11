"""Confidence scoring for extraction results."""

from datetime import date, timedelta

from app.extract.schemas import (
    ExtractionResult,
    UtilityBillExtraction,
    BankStatementExtraction,
    CardSystemExtraction,
    PayrollExtraction,
)

REVIEW_THRESHOLD = 0.6


def score_extraction(result: ExtractionResult) -> float:
    """Score an extraction result. Start at 1.0, deduct for issues."""
    score = 1.0

    if result.errors:
        score -= 0.1 * len(result.errors)

    if result.data is None:
        return max(score - 0.5, 0.0)

    data = result.data
    today = date.today()
    cutoff_old = today - timedelta(days=90)

    # Check required fields per type
    if isinstance(data, UtilityBillExtraction):
        if not data.provider_name:
            score -= 0.3
        if data.total_charge is not None and data.total_charge <= 0:
            score -= 0.2
        if data.usage_amount is not None and data.usage_amount <= 0:
            score -= 0.2
        if data.period_start and (data.period_start > today or data.period_start < cutoff_old):
            score -= 0.1
        if data.period_end and data.period_end > today:
            score -= 0.1

    elif isinstance(data, BankStatementExtraction):
        if not data.bank_name:
            score -= 0.3
        if data.total_deposits is not None and data.total_deposits < 0:
            score -= 0.2
        if data.period_start and (data.period_start > today or data.period_start < cutoff_old):
            score -= 0.1

    elif isinstance(data, CardSystemExtraction):
        if not data.provider_name:
            score -= 0.3
        if data.gross_revenue is not None and data.gross_revenue <= 0:
            score -= 0.2
        if data.total_cycles is not None and data.total_cycles <= 0:
            score -= 0.2
        if data.period_start and (data.period_start > today or data.period_start < cutoff_old):
            score -= 0.1

    elif isinstance(data, PayrollExtraction):
        if not data.provider_name:
            score -= 0.3
        if data.gross_pay is not None and data.gross_pay <= 0:
            score -= 0.2
        if data.period_start and (data.period_start > today or data.period_start < cutoff_old):
            score -= 0.1

    return max(round(score, 2), 0.0)


def needs_review(result: ExtractionResult) -> bool:
    """Return True if this result should be flagged for manual review."""
    return result.confidence_score < REVIEW_THRESHOLD
