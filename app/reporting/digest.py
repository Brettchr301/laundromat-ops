"""Weekly digest builder — assembles per-customer summaries for email delivery."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import func, and_, desc
from sqlalchemy.orm import Session

from app.db.models import (
    Customer, Location, NormalizedReading, ReconciliationRun,
    ReconciliationResult, AnomalyLog, DigestLog, MetricType, Severity,
)

logger = logging.getLogger(__name__)

# Number of historical periods to include for trend sparkline
_TREND_PERIODS = 5


def _severity_rank(sev: str) -> int:
    return {"info": 0, "warning": 1, "alert": 2, "critical": 3}.get(sev, 0)


def _location_status(anomalies: list[dict]) -> str:
    """Return worst-case traffic-light status from a list of anomaly dicts."""
    if not anomalies:
        return "green"
    worst = max(anomalies, key=lambda a: _severity_rank(a["severity"]))
    sev = worst["severity"]
    if sev in ("alert", "critical"):
        return "red"
    if sev == "warning":
        return "yellow"
    return "green"


def _period_revenue(
    db: Session, location_id: int, p_start: date, p_end: date,
) -> float:
    """Sum card_revenue for a location within a date range."""
    val = (
        db.query(func.coalesce(func.sum(NormalizedReading.value), 0))
        .filter(
            NormalizedReading.location_id == location_id,
            NormalizedReading.metric == MetricType.card_revenue,
            NormalizedReading.period_start >= p_start,
            NormalizedReading.period_end <= p_end,
        )
        .scalar()
    )
    return float(val)


def _period_deposits(
    db: Session, location_id: int, p_start: date, p_end: date,
) -> float:
    val = (
        db.query(func.coalesce(func.sum(NormalizedReading.value), 0))
        .filter(
            NormalizedReading.location_id == location_id,
            NormalizedReading.metric == MetricType.bank_deposit_total,
            NormalizedReading.period_start >= p_start,
            NormalizedReading.period_end <= p_end,
        )
        .scalar()
    )
    return float(val)


def _latest_recon(
    db: Session, location_id: int, p_start: date, p_end: date,
) -> ReconciliationRun | None:
    return (
        db.query(ReconciliationRun)
        .filter(
            ReconciliationRun.location_id == location_id,
            ReconciliationRun.period_start >= p_start,
            ReconciliationRun.period_end <= p_end,
        )
        .order_by(desc(ReconciliationRun.started_at))
        .first()
    )


def _top_anomalies(
    db: Session, location_id: int, p_start: date, p_end: date, limit: int = 3,
) -> list[dict]:
    rows = (
        db.query(AnomalyLog)
        .filter(
            AnomalyLog.location_id == location_id,
            AnomalyLog.period_start >= p_start,
            AnomalyLog.period_end <= p_end,
        )
        .order_by(
            # critical first
            desc(AnomalyLog.severity),
            desc(AnomalyLog.created_at),
        )
        .limit(limit)
        .all()
    )
    result = []
    for row in rows:
        # Fetch the linked reconciliation result for explanation
        recon_result = db.query(ReconciliationResult).get(row.result_id)
        result.append({
            "rule_name": row.rule_name,
            "severity": row.severity.value if hasattr(row.severity, "value") else str(row.severity),
            "variance_pct": float(row.variance_pct) if row.variance_pct else None,
            "explanation": recon_result.explanation if recon_result else "",
        })
    return result


def _revenue_trend(
    db: Session, location_id: int, period_end: date, periods: int = _TREND_PERIODS, period_days: int = 7,
) -> list[float]:
    """Return a list of revenue totals for the last N periods, oldest first."""
    trend: list[float] = []
    for i in range(periods, 0, -1):
        p_end = period_end - timedelta(days=(i - 1) * period_days)
        p_start = p_end - timedelta(days=period_days)
        trend.append(_period_revenue(db, location_id, p_start, p_end))
    return trend


def build_digest(
    db: Session,
    customer_id: int,
    period_start: date,
    period_end: date,
) -> dict:
    """Build digest payload for a customer covering [period_start, period_end]."""
    customer = db.query(Customer).get(customer_id)
    if customer is None:
        raise ValueError(f"Customer {customer_id} not found")

    period_days = (period_end - period_start).days or 7
    prior_start = period_start - timedelta(days=period_days)
    prior_end = period_start

    locations_payload: list[dict] = []

    for loc in customer.locations:
        if not loc.is_active:
            continue

        revenue = _period_revenue(db, loc.id, period_start, period_end)
        prior_revenue = _period_revenue(db, loc.id, prior_start, prior_end)
        deposits = _period_deposits(db, loc.id, period_start, period_end)
        # Shrinkage = revenue minus deposits, accounting for card processing fees (~5%)
        expected_deposits = revenue * 0.95  # approximate after card fees
        shrinkage = max(expected_deposits - deposits, 0.0)
        shrinkage_pct = (shrinkage / revenue * 100) if revenue else 0.0

        wow_change = 0.0
        if prior_revenue:
            wow_change = round((revenue - prior_revenue) / prior_revenue * 100, 1)

        anomalies = _top_anomalies(db, loc.id, period_start, period_end)
        trend = _revenue_trend(db, loc.id, period_end, _TREND_PERIODS, period_days)

        locations_payload.append({
            "name": loc.name,
            "total_revenue": round(revenue, 2),
            "wow_revenue_change_pct": wow_change,
            "estimated_shrinkage": round(shrinkage, 2),
            "shrinkage_pct": round(shrinkage_pct, 1),
            "top_anomalies": anomalies,
            "trend": [round(v, 2) for v in trend],
            "status": _location_status(anomalies),
        })

    period_label = f"{period_start.strftime('%b %d')} - {period_end.strftime('%b %d, %Y')}"

    digest = {
        "customer_name": customer.company_name or customer.name,
        "period": period_label,
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "locations": locations_payload,
    }
    return digest


def render_digest_html(digest: dict) -> str:
    """Render the digest payload into an HTML email string."""
    env = Environment(
        loader=FileSystemLoader("templates/email"),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template("weekly_digest.html")
    return template.render(**digest)


def log_digest(
    db: Session,
    customer_id: int,
    period_start: date,
    period_end: date,
    email_to: str,
    digest: dict,
    html: str,
) -> DigestLog:
    """Persist a record of the sent digest."""
    entry = DigestLog(
        customer_id=customer_id,
        period_start=period_start,
        period_end=period_end,
        sent_at=datetime.utcnow(),
        email_to=email_to,
        digest_json=digest,
        html_snapshot=html,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry
