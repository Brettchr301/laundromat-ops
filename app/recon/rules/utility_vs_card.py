from __future__ import annotations

from datetime import date

from sqlalchemy import select, func, and_
from sqlalchemy.orm import Session

from app.db.models import NormalizedReading, MetricType, SourceType
from app.recon.base import ReconciliationRule, RuleResult


class UtilityVsCardCycles(ReconciliationRule):
    """Rule 1: Water-implied cycles vs card-system cycles."""

    @property
    def name(self) -> str:
        return "utility_vs_card_cycles"

    def execute(
        self,
        db: Session,
        location_id: int,
        period_start: date,
        period_end: date,
        config: dict,
    ) -> RuleResult | None:
        # --- water gallons ---
        water_q = (
            select(
                func.sum(NormalizedReading.value).label("total"),
                func.array_agg(NormalizedReading.id).label("ids"),
            )
            .where(
                and_(
                    NormalizedReading.location_id == location_id,
                    NormalizedReading.metric == MetricType.water_gallons,
                    NormalizedReading.source_type == SourceType.utility_water,
                    NormalizedReading.period_start >= period_start,
                    NormalizedReading.period_end <= period_end,
                )
            )
        )
        water_row = db.execute(water_q).one()
        water_gallons = float(water_row.total) if water_row.total else None
        water_ids: list[int] = water_row.ids or []

        if water_gallons is None:
            return None

        # --- implied cycles ---
        gpc_config = config.get("avg_gallons_per_cycle", {})
        avg_gallons_per_cycle = (
            float(gpc_config.get("default", 18.5))
            if isinstance(gpc_config, dict)
            else float(gpc_config)
        )
        implied_cycles = water_gallons / avg_gallons_per_cycle

        # --- card cycles ---
        card_q = (
            select(
                func.sum(NormalizedReading.value).label("total"),
                func.array_agg(NormalizedReading.id).label("ids"),
            )
            .where(
                and_(
                    NormalizedReading.location_id == location_id,
                    NormalizedReading.metric == MetricType.card_cycles,
                    NormalizedReading.source_type == SourceType.card_system,
                    NormalizedReading.period_start >= period_start,
                    NormalizedReading.period_end <= period_end,
                )
            )
        )
        card_row = db.execute(card_q).one()
        card_cycles = float(card_row.total) if card_row.total else None
        card_ids: list[int] = card_row.ids or []

        if card_cycles is None:
            return None

        # --- variance ---
        variance = card_cycles - implied_cycles
        variance_pct = (variance / implied_cycles * 100) if implied_cycles else None

        # --- confidence band (+/- 15% of implied) ---
        band_pct = self._get_threshold(config, "cycle_confidence_band_pct", 15.0)
        band_low = implied_cycles * (1 - band_pct / 100)
        band_high = implied_cycles * (1 + band_pct / 100)

        # --- severity ---
        severity, is_anomaly = self._classify_severity(
            variance_pct or 0,
            {"warning": 15, "alert": 30, "critical": 50},
        )

        explanation = (
            f"Water usage implies {implied_cycles:,.0f} cycles but card system "
            f"logged {card_cycles:,.0f} ({variance_pct:+.1f}%)"
        )

        return RuleResult(
            rule_name=self.name,
            expected_value=implied_cycles,
            actual_value=card_cycles,
            variance=variance,
            variance_pct=variance_pct,
            confidence_band_low=band_low,
            confidence_band_high=band_high,
            confidence_score=0.85,
            severity=severity,
            is_anomaly=is_anomaly,
            contributing_reading_ids=water_ids + card_ids,
            drill_down={
                "water_gallons": water_gallons,
                "avg_gallons_per_cycle": avg_gallons_per_cycle,
                "implied_cycles": implied_cycles,
                "card_cycles": card_cycles,
            },
            explanation=explanation,
        )
