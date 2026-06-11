from __future__ import annotations

import logging
from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from app.db.models import (
    ReconciliationRun, ReconciliationResult, AnomalyLog,
    ReconStatus, Severity,
)
from app.recon.base import RuleResult
from app.recon.thresholds import load_location_config
from app.recon.rules import ALL_RULES

logger = logging.getLogger(__name__)


class ReconciliationEngine:
    """Orchestrates all reconciliation rules for a location + period."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.rules = [cls() for cls in ALL_RULES]

    def run(
        self,
        location_id: int,
        period_start: date,
        period_end: date,
        triggered_by: str = "scheduler",
    ) -> int:
        """Execute all rules and persist results. Returns the run_id."""
        config = load_location_config(self.db, location_id, period_start)

        run = ReconciliationRun(
            location_id=location_id,
            period_start=period_start,
            period_end=period_end,
            status=ReconStatus.running,
            triggered_by=triggered_by,
        )
        self.db.add(run)
        self.db.flush()  # get run.id

        total_anomalies = 0
        worst_severity = "info"
        severity_order = {"info": 0, "warning": 1, "alert": 2, "critical": 3}
        results_summary: list[dict] = []

        for rule in self.rules:
            try:
                result = rule.execute(
                    self.db, location_id, period_start, period_end, config
                )
            except Exception:
                logger.exception("Rule %s failed for location %d", rule.name, location_id)
                results_summary.append({
                    "rule": rule.name,
                    "status": "error",
                })
                continue

            if result is None:
                results_summary.append({
                    "rule": rule.name,
                    "status": "skipped",
                })
                continue

            # Persist result
            recon_result = ReconciliationResult(
                run_id=run.id,
                rule_name=result.rule_name,
                expected_value=result.expected_value,
                actual_value=result.actual_value,
                variance=result.variance,
                variance_pct=result.variance_pct,
                confidence_band_low=result.confidence_band_low,
                confidence_band_high=result.confidence_band_high,
                confidence_score=result.confidence_score,
                severity=Severity(result.severity),
                is_anomaly=result.is_anomaly,
                contributing_reading_ids=result.contributing_reading_ids or None,
                drill_down_json=result.drill_down,
                explanation=result.explanation,
            )
            self.db.add(recon_result)
            self.db.flush()

            # Log anomaly if flagged
            if result.is_anomaly:
                total_anomalies += 1
                anomaly = AnomalyLog(
                    location_id=location_id,
                    result_id=recon_result.id,
                    rule_name=result.rule_name,
                    severity=Severity(result.severity),
                    variance_pct=result.variance_pct,
                    period_start=period_start,
                    period_end=period_end,
                )
                self.db.add(anomaly)

            if severity_order.get(result.severity, 0) > severity_order.get(worst_severity, 0):
                worst_severity = result.severity

            results_summary.append({
                "rule": result.rule_name,
                "status": "completed",
                "severity": result.severity,
                "is_anomaly": result.is_anomaly,
                "variance_pct": result.variance_pct,
            })

        # Finalize run
        run.status = ReconStatus.completed
        run.completed_at = datetime.now(timezone.utc)
        run.summary_json = {
            "total_rules": len(self.rules),
            "rules_executed": sum(1 for r in results_summary if r["status"] == "completed"),
            "rules_skipped": sum(1 for r in results_summary if r["status"] == "skipped"),
            "rules_errored": sum(1 for r in results_summary if r["status"] == "error"),
            "total_anomalies": total_anomalies,
            "worst_severity": worst_severity,
            "results": results_summary,
        }

        try:
            self.db.commit()
        except Exception:
            self.db.rollback()
            run.status = ReconStatus.failed
            run.completed_at = datetime.now(timezone.utc)
            self.db.commit()
            raise
        logger.info(
            "Reconciliation run %d completed for location %d: %d anomalies",
            run.id, location_id, total_anomalies,
        )
        return run.id
