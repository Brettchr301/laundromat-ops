from __future__ import annotations

from datetime import date

from sqlalchemy import select, func, and_
from sqlalchemy.orm import Session

from app.db.models import NormalizedReading, MetricType, SourceType
from app.recon.base import ReconciliationRule, RuleResult


class SoapInventoryDrawdown(ReconciliationRule):
    """Rule 4: Soap inventory drawdown vs vending revenue."""

    @property
    def name(self) -> str:
        return "soap_inventory_drawdown"

    def _get_boundary_inventory(
        self,
        db: Session,
        location_id: int,
        target_date: date,
        direction: str,
    ) -> tuple[float | None, list[int]]:
        """Get the inventory reading closest to target_date.

        direction='before' → latest reading on or before target_date
        direction='after'  → earliest reading on or after target_date
        """
        if direction == "before":
            q = (
                select(NormalizedReading)
                .where(
                    and_(
                        NormalizedReading.location_id == location_id,
                        NormalizedReading.metric == MetricType.soap_inventory_units,
                        NormalizedReading.source_type == SourceType.soap_inventory,
                        NormalizedReading.period_start <= target_date,
                    )
                )
                .order_by(NormalizedReading.period_start.desc())
                .limit(1)
            )
        else:
            q = (
                select(NormalizedReading)
                .where(
                    and_(
                        NormalizedReading.location_id == location_id,
                        NormalizedReading.metric == MetricType.soap_inventory_units,
                        NormalizedReading.source_type == SourceType.soap_inventory,
                        NormalizedReading.period_start >= target_date,
                    )
                )
                .order_by(NormalizedReading.period_start.asc())
                .limit(1)
            )
        row = db.execute(q).scalars().first()
        if row is None:
            return None, []
        return float(row.value), [row.id]

    def execute(
        self,
        db: Session,
        location_id: int,
        period_start: date,
        period_end: date,
        config: dict,
    ) -> RuleResult | None:
        # --- inventory at boundaries ---
        start_inv, start_ids = self._get_boundary_inventory(
            db, location_id, period_start, "before"
        )
        end_inv, end_ids = self._get_boundary_inventory(
            db, location_id, period_end, "after"
        )

        if start_inv is None or end_inv is None:
            return None

        units_consumed = start_inv - end_inv

        # --- soap units sold ---
        sold_q = (
            select(
                func.sum(NormalizedReading.value).label("total"),
                func.array_agg(NormalizedReading.id).label("ids"),
            )
            .where(
                and_(
                    NormalizedReading.location_id == location_id,
                    NormalizedReading.metric == MetricType.soap_units_sold,
                    NormalizedReading.source_type == SourceType.soap_inventory,
                    NormalizedReading.period_start >= period_start,
                    NormalizedReading.period_end <= period_end,
                )
            )
        )
        sold_row = db.execute(sold_q).one()
        units_sold = float(sold_row.total) if sold_row.total else None
        sold_ids: list[int] = sold_row.ids or []

        if units_sold is None:
            return None

        variance = units_consumed - units_sold
        variance_pct = (variance / units_sold * 100) if units_sold else None

        severity, is_anomaly = self._classify_severity(
            variance_pct or 0,
            {"warning": 10, "alert": 25, "critical": 50},
        )

        explanation = (
            f"Inventory dropped by {units_consumed:.0f} units but only "
            f"{units_sold:.0f} were sold (variance: {variance:+.0f}, "
            f"{variance_pct:+.1f}%)"
        )

        return RuleResult(
            rule_name=self.name,
            expected_value=units_sold,
            actual_value=units_consumed,
            variance=variance,
            variance_pct=variance_pct,
            confidence_band_low=None,
            confidence_band_high=None,
            confidence_score=0.75,
            severity=severity,
            is_anomaly=is_anomaly,
            contributing_reading_ids=start_ids + end_ids + sold_ids,
            drill_down={
                "start_inventory": start_inv,
                "end_inventory": end_inv,
                "units_consumed": units_consumed,
                "units_sold": units_sold,
            },
            explanation=explanation,
        )
