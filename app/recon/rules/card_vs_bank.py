from __future__ import annotations

from datetime import date

from sqlalchemy import select, func, and_
from sqlalchemy.orm import Session

from app.db.models import NormalizedReading, MetricType, SourceType
from app.recon.base import ReconciliationRule, RuleResult


class CardVsBankRevenue(ReconciliationRule):
    """Rule 2: Card revenue vs bank deposits."""

    @property
    def name(self) -> str:
        return "card_vs_bank_revenue"

    def execute(
        self,
        db: Session,
        location_id: int,
        period_start: date,
        period_end: date,
        config: dict,
    ) -> RuleResult | None:
        # --- card revenue ---
        card_q = (
            select(
                func.sum(NormalizedReading.value).label("total"),
                func.array_agg(NormalizedReading.id).label("ids"),
            )
            .where(
                and_(
                    NormalizedReading.location_id == location_id,
                    NormalizedReading.metric == MetricType.card_revenue,
                    NormalizedReading.source_type == SourceType.card_system,
                    NormalizedReading.period_start >= period_start,
                    NormalizedReading.period_end <= period_end,
                )
            )
        )
        card_row = db.execute(card_q).one()
        card_revenue = float(card_row.total) if card_row.total else None
        card_ids: list[int] = card_row.ids or []

        if card_revenue is None:
            return None

        # --- bank deposits ---
        bank_q = (
            select(
                func.sum(NormalizedReading.value).label("total"),
                func.array_agg(NormalizedReading.id).label("ids"),
            )
            .where(
                and_(
                    NormalizedReading.location_id == location_id,
                    NormalizedReading.metric == MetricType.bank_deposit_total,
                    NormalizedReading.source_type == SourceType.bank_deposit,
                    NormalizedReading.period_start >= period_start,
                    NormalizedReading.period_end <= period_end,
                )
            )
        )
        bank_row = db.execute(bank_q).one()
        bank_deposits = float(bank_row.total) if bank_row.total else None
        bank_ids: list[int] = bank_row.ids or []

        if bank_deposits is None:
            return None

        # --- expected deposits after processing fees ---
        fee_config = config.get("card_system_fee_pct", {})
        if isinstance(fee_config, dict):
            fee_decimal = float(fee_config.get("processing_fee", 0.05))
        else:
            fee_decimal = float(fee_config)
        # fee_decimal is 0.05 = 5%. If someone stored it as 5, normalize.
        if fee_decimal > 1:
            fee_decimal = fee_decimal / 100
        fee_pct = fee_decimal * 100  # for display
        expected_deposits = card_revenue * (1 - fee_decimal)

        variance = bank_deposits - expected_deposits
        variance_pct = (variance / expected_deposits * 100) if expected_deposits else None

        # --- severity ---
        severity, is_anomaly = self._classify_severity(
            variance_pct or 0,
            {"warning": 5, "alert": 10, "critical": 20},
        )

        direction = "over" if variance > 0 else "under"
        explanation = (
            f"Card revenue ${card_revenue:,.2f} less {fee_pct:.1f}% fees = "
            f"${expected_deposits:,.2f} expected deposits. "
            f"Bank shows ${bank_deposits:,.2f} ({direction} by ${abs(variance):,.2f}, "
            f"{variance_pct:+.1f}%)"
        )

        return RuleResult(
            rule_name=self.name,
            expected_value=expected_deposits,
            actual_value=bank_deposits,
            variance=variance,
            variance_pct=variance_pct,
            confidence_band_low=expected_deposits * 0.95,
            confidence_band_high=expected_deposits * 1.05,
            confidence_score=0.90,
            severity=severity,
            is_anomaly=is_anomaly,
            contributing_reading_ids=card_ids + bank_ids,
            drill_down={
                "card_revenue": card_revenue,
                "card_system_fee_pct": fee_pct,
                "expected_deposits": expected_deposits,
                "bank_deposits": bank_deposits,
            },
            explanation=explanation,
        )
