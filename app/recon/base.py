from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy.orm import Session


@dataclass
class RuleResult:
    rule_name: str
    expected_value: float | None
    actual_value: float | None
    variance: float
    variance_pct: float | None
    confidence_band_low: float | None
    confidence_band_high: float | None
    confidence_score: float
    severity: str  # 'info' | 'warning' | 'alert' | 'critical'
    is_anomaly: bool
    contributing_reading_ids: list[int] = field(default_factory=list)
    drill_down: dict = field(default_factory=dict)
    explanation: str = ""


class ReconciliationRule(ABC):
    """Abstract base for all reconciliation rules."""

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @abstractmethod
    def execute(
        self,
        db: Session,
        location_id: int,
        period_start: date,
        period_end: date,
        config: dict,
    ) -> RuleResult | None:
        ...

    def _get_threshold(self, config: dict, key: str, default: float) -> float:
        """Pull a numeric threshold from location config, falling back to default."""
        raw = config.get(key)
        if raw is None:
            return default
        if isinstance(raw, dict) and "value" in raw:
            return float(raw["value"])
        return float(raw)

    def _classify_severity(
        self, variance_pct: float, thresholds: dict[str, float]
    ) -> tuple[str, bool]:
        """Return (severity_label, is_anomaly) based on absolute variance %.

        *thresholds* maps severity names to their lower-bound percentages,
        e.g. {"warning": 15, "alert": 30, "critical": 50}.
        Must be ordered loosely — we check from highest to lowest.
        """
        abs_pct = abs(variance_pct)
        for level in ("critical", "alert", "warning"):
            if level in thresholds and abs_pct >= thresholds[level]:
                return level, True  # any threshold breach is an anomaly
        return "info", False
