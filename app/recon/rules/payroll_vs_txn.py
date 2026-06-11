from __future__ import annotations

from datetime import date
from dateutil.relativedelta import relativedelta

from sqlalchemy import select, func, and_
from sqlalchemy.orm import Session

from app.db.models import NormalizedReading, MetricType, SourceType
from app.recon.base import ReconciliationRule, RuleResult


class PayrollVsTxnProductivity(ReconciliationRule):
    """Rule 3: Payroll hours vs transaction productivity."""

    @property
    def name(self) -> str:
        return "payroll_vs_txn_productivity"

    def _sum_metric(
        self,
        db: Session,
        location_id: int,
        metric: MetricType,
        source_type: SourceType,
        start: date,
        end: date,
    ) -> tuple[float | None, list[int]]:
        q = (
            select(
                func.sum(NormalizedReading.value).label("total"),
                func.array_agg(NormalizedReading.id).label("ids"),
            )
            .where(
                and_(
                    NormalizedReading.location_id == location_id,
                    NormalizedReading.metric == metric,
                    NormalizedReading.source_type == source_type,
                    NormalizedReading.period_start >= start,
                    NormalizedReading.period_end <= end,
                )
            )
        )
        row = db.execute(q).one()
        val = float(row.total) if row.total else None
        return val, row.ids or []

    def execute(
        self,
        db: Session,
        location_id: int,
        period_start: date,
        period_end: date,
        config: dict,
    ) -> RuleResult | None:
        # --- current period ---
        payroll_hours, pay_ids = self._sum_metric(
            db, location_id, MetricType.payroll_hours, SourceType.payroll,
            period_start, period_end,
        )
        card_cycles, card_ids = self._sum_metric(
            db, location_id, MetricType.card_cycles, SourceType.card_system,
            period_start, period_end,
        )

        if payroll_hours is None or card_cycles is None or payroll_hours == 0:
            return None

        current_tph = card_cycles / payroll_hours

        # --- historical baseline (previous 3 months) ---
        hist_start = period_start - relativedelta(months=3)
        hist_end = period_start

        hist_hours, _ = self._sum_metric(
            db, location_id, MetricType.payroll_hours, SourceType.payroll,
            hist_start, hist_end,
        )
        hist_cycles, _ = self._sum_metric(
            db, location_id, MetricType.card_cycles, SourceType.card_system,
            hist_start, hist_end,
        )

        if not hist_hours or not hist_cycles or hist_hours == 0:
            return None  # insufficient historical data

        baseline_tph = hist_cycles / hist_hours
        variance = current_tph - baseline_tph
        variance_pct = (variance / baseline_tph * 100) if baseline_tph else None

        severity, is_anomaly = self._classify_severity(
            variance_pct or 0,
            {"warning": 25, "alert": 40, "critical": 60},
        )

        explanation = (
            f"Current transactions/hour: {current_tph:.1f} vs "
            f"3-month baseline: {baseline_tph:.1f} ({variance_pct:+.1f}%)"
        )

        return RuleResult(
            rule_name=self.name,
            expected_value=baseline_tph,
            actual_value=current_tph,
            variance=variance,
            variance_pct=variance_pct,
            confidence_band_low=baseline_tph * 0.75,
            confidence_band_high=baseline_tph * 1.25,
            confidence_score=0.70,
            severity=severity,
            is_anomaly=is_anomaly,
            contributing_reading_ids=pay_ids + card_ids,
            drill_down={
                "payroll_hours": payroll_hours,
                "card_cycles": card_cycles,
                "current_tph": current_tph,
                "baseline_tph": baseline_tph,
                "baseline_months": 3,
            },
            explanation=explanation,
        )
