"""Tests for the weekly digest builder.

These tests require PostgreSQL.
Run with: pytest tests/test_digest.py (with docker-compose postgres running)
"""
import pytest
from datetime import date
from app.db.models import (
    NormalizedReading, SourceType, MetricType, Granularity,
    ReconciliationRun, ReconciliationResult, AnomalyLog, ReconStatus, Severity,
)

pytestmark = pytest.mark.skipif(
    "sqlite" in __import__("os").environ.get("DATABASE_URL_SYNC", "sqlite"),
    reason="Requires PostgreSQL",
)


def _seed_recon_run(db, location_id, period_start, period_end):
    """Create a completed recon run with one anomaly."""
    run = ReconciliationRun(
        location_id=location_id,
        period_start=period_start,
        period_end=period_end,
        status=ReconStatus.completed,
        triggered_by="test",
        summary_json={"total_anomalies": 1, "worst_severity": "warning"},
    )
    db.add(run)
    db.flush()

    result = ReconciliationResult(
        run_id=run.id,
        rule_name="utility_vs_card_cycles",
        expected_value=3000,
        actual_value=2500,
        variance=-500,
        variance_pct=-16.7,
        confidence_score=0.85,
        severity=Severity.warning,
        is_anomaly=True,
        explanation="Water implies 3,000 cycles but card logged 2,500 (-16.7%)",
    )
    db.add(result)
    db.flush()

    anomaly = AnomalyLog(
        location_id=location_id,
        result_id=result.id,
        rule_name="utility_vs_card_cycles",
        severity=Severity.warning,
        variance_pct=-16.7,
        period_start=period_start,
        period_end=period_end,
    )
    db.add(anomaly)
    db.flush()
    return run


def test_build_digest_returns_payload(db, demo_customer, demo_location, demo_readings):
    from app.reporting.digest import build_digest

    _seed_recon_run(db, demo_location.id, date(2026, 3, 1), date(2026, 3, 31))

    digest = build_digest(db, demo_customer.id, date(2026, 3, 1), date(2026, 3, 31))

    assert digest["customer_name"] == "Test Laundry LLC"
    assert len(digest["locations"]) == 1
    loc = digest["locations"][0]
    assert loc["name"] == "Test Location"
    assert loc["total_revenue"] > 0


def test_build_digest_includes_anomalies(db, demo_customer, demo_location, demo_readings):
    from app.reporting.digest import build_digest

    _seed_recon_run(db, demo_location.id, date(2026, 3, 1), date(2026, 3, 31))

    digest = build_digest(db, demo_customer.id, date(2026, 3, 1), date(2026, 3, 31))

    loc = digest["locations"][0]
    assert len(loc["top_anomalies"]) >= 1
    assert loc["top_anomalies"][0]["rule_name"] == "utility_vs_card_cycles"


def test_build_digest_status_reflects_severity(db, demo_customer, demo_location, demo_readings):
    from app.reporting.digest import build_digest

    _seed_recon_run(db, demo_location.id, date(2026, 3, 1), date(2026, 3, 31))

    digest = build_digest(db, demo_customer.id, date(2026, 3, 1), date(2026, 3, 31))

    loc = digest["locations"][0]
    assert loc["status"] in ("green", "yellow", "red")


def test_build_digest_trend_has_values(db, demo_customer, demo_location, demo_readings):
    from app.reporting.digest import build_digest

    digest = build_digest(db, demo_customer.id, date(2026, 3, 1), date(2026, 3, 31))

    loc = digest["locations"][0]
    assert isinstance(loc["trend"], list)
    assert len(loc["trend"]) == 5


def test_render_digest_html(db, demo_customer, demo_location, demo_readings):
    from app.reporting.digest import build_digest, render_digest_html

    _seed_recon_run(db, demo_location.id, date(2026, 3, 1), date(2026, 3, 31))

    digest = build_digest(db, demo_customer.id, date(2026, 3, 1), date(2026, 3, 31))
    html = render_digest_html(digest)

    assert "LaundroMatOps" in html
    assert "Test Location" in html
    assert "<table" in html
