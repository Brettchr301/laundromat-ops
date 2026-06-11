from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.db.models import NormalizedReading, MetricType, SourceType, Granularity
from app.recon.base import ReconciliationRule, RuleResult


class PatternAnomaly(ReconciliationRule):
    """Rule 5: Day-of-week pattern anomaly detection using Z-scores."""

    @property
    def name(self) -> str:
        return "pattern_anomaly"

    def execute(
        self,
        db: Session,
        location_id: int,
        period_start: date,
        period_end: date,
        config: dict,
    ) -> RuleResult | None:
        z_threshold = self._get_threshold(config, "pattern_z_threshold", 2.5)
        baseline_weeks = int(self._get_threshold(config, "pattern_baseline_weeks", 12))

        # Use card_revenue for pattern analysis; fall back to card_cycles
        for metric in (MetricType.card_revenue, MetricType.card_cycles):
            current, baseline = self._load_daily_data(
                db, location_id, metric, period_start, period_end, baseline_weeks
            )
            if current and baseline:
                break
        else:
            return None

        # --- build DOW baselines ---
        dow_values: dict[int, list[float]] = defaultdict(list)
        for d, v in baseline:
            dow_values[d.weekday()].append(v)

        # Need at least 4 data points per DOW for meaningful stats
        if any(len(vals) < 4 for vals in dow_values.values() if vals):
            return None

        # --- compute Z-scores for current period days ---
        flagged_days: list[dict] = []
        all_reading_ids: list[int] = []
        max_z = 0.0

        for reading_date, value, reading_id in current:
            dow = reading_date.weekday()
            vals = dow_values.get(dow)
            if not vals or len(vals) < 4:
                continue
            mean = statistics.mean(vals)
            stdev = statistics.stdev(vals)
            if stdev == 0:
                continue
            z = (value - mean) / stdev
            all_reading_ids.append(reading_id)

            if abs(z) > z_threshold:
                flagged_days.append({
                    "date": reading_date.isoformat(),
                    "dow": reading_date.strftime("%A"),
                    "value": value,
                    "baseline_mean": round(mean, 2),
                    "baseline_stdev": round(stdev, 2),
                    "z_score": round(z, 2),
                })
                max_z = max(max_z, abs(z))

        if not flagged_days:
            return RuleResult(
                rule_name=self.name,
                expected_value=None,
                actual_value=None,
                variance=0,
                variance_pct=0,
                confidence_band_low=None,
                confidence_band_high=None,
                confidence_score=0.80,
                severity="info",
                is_anomaly=False,
                contributing_reading_ids=all_reading_ids,
                drill_down={"flagged_days": [], "z_threshold": z_threshold},
                explanation="No day-of-week pattern anomalies detected.",
            )

        # severity by max Z-score
        if max_z >= 3.5:
            severity, is_anomaly = "alert", True
        elif max_z >= z_threshold:
            severity, is_anomaly = "warning", True
        else:
            severity, is_anomaly = "info", False

        explanation = (
            f"{len(flagged_days)} day(s) with abnormal patterns "
            f"(max |Z|={max_z:.1f}, threshold={z_threshold})"
        )

        return RuleResult(
            rule_name=self.name,
            expected_value=None,
            actual_value=None,
            variance=max_z,
            variance_pct=None,
            confidence_band_low=None,
            confidence_band_high=None,
            confidence_score=0.80,
            severity=severity,
            is_anomaly=is_anomaly,
            contributing_reading_ids=all_reading_ids,
            drill_down={
                "flagged_days": flagged_days,
                "z_threshold": z_threshold,
                "baseline_weeks": baseline_weeks,
            },
            explanation=explanation,
        )

    def _load_daily_data(
        self,
        db: Session,
        location_id: int,
        metric: MetricType,
        period_start: date,
        period_end: date,
        baseline_weeks: int,
    ) -> tuple[list[tuple[date, float, int]], list[tuple[date, float]]]:
        """Load daily-granularity readings for current + baseline periods.

        Returns (current_data, baseline_data).
        current_data items: (date, value, reading_id)
        baseline_data items: (date, value)
        """
        baseline_start = period_start - timedelta(weeks=baseline_weeks)

        stmt = (
            select(NormalizedReading)
            .where(
                and_(
                    NormalizedReading.location_id == location_id,
                    NormalizedReading.metric == metric,
                    NormalizedReading.granularity == Granularity.daily,
                    NormalizedReading.period_start >= baseline_start,
                    NormalizedReading.period_end <= period_end,
                )
            )
            .order_by(NormalizedReading.period_start.asc())
        )
        rows = db.execute(stmt).scalars().all()

        current: list[tuple[date, float, int]] = []
        baseline: list[tuple[date, float]] = []

        for r in rows:
            if r.period_start >= period_start:
                current.append((r.period_start, float(r.value), r.id))
            else:
                baseline.append((r.period_start, float(r.value)))

        return current, baseline
