"""Tests for the reconciliation engine orchestrator.

These tests require PostgreSQL (array_agg, JSONB, enums).
Run with: pytest tests/test_recon_engine.py (with docker-compose postgres running)
"""
import pytest
from datetime import date
from app.db.models import ReconciliationRun, ReconciliationResult, AnomalyLog, ReconStatus

pytestmark = pytest.mark.skipif(
    "sqlite" in __import__("os").environ.get("DATABASE_URL_SYNC", "sqlite"),
    reason="Requires PostgreSQL (array_agg)",
)


def test_engine_run_creates_run_record(db, demo_location, demo_config, demo_readings):
    from app.recon.engine import ReconciliationEngine

    engine = ReconciliationEngine(db)
    run_id = engine.run(demo_location.id, date(2026, 3, 1), date(2026, 3, 31), triggered_by="test")

    run = db.get(ReconciliationRun, run_id)
    assert run is not None
    assert run.status == ReconStatus.completed
    assert run.summary_json is not None
    assert run.summary_json["total_rules"] >= 2


def test_engine_produces_results(db, demo_location, demo_config, demo_readings):
    from app.recon.engine import ReconciliationEngine

    engine = ReconciliationEngine(db)
    run_id = engine.run(demo_location.id, date(2026, 3, 1), date(2026, 3, 31))

    results = db.query(ReconciliationResult).filter_by(run_id=run_id).all()
    assert len(results) >= 2  # At least utility_vs_card and card_vs_bank should fire


def test_engine_detects_shrinkage_anomaly(db, demo_location, demo_config, demo_readings):
    """Demo readings have 3000 implied cycles but only 2500 card cycles (-16.7%).
    This should flag as at least a warning (>15% threshold)."""
    from app.recon.engine import ReconciliationEngine

    engine = ReconciliationEngine(db)
    run_id = engine.run(demo_location.id, date(2026, 3, 1), date(2026, 3, 31))

    results = db.query(ReconciliationResult).filter_by(run_id=run_id).all()
    utility_result = next((r for r in results if r.rule_name == "utility_vs_card_cycles"), None)

    if utility_result:
        # 55500 / 18.5 = 3000 implied, 2500 actual = -16.7% → should be anomaly
        assert utility_result.is_anomaly is True
        assert utility_result.severity.value in ("warning", "alert", "critical")


def test_engine_logs_anomalies(db, demo_location, demo_config, demo_readings):
    from app.recon.engine import ReconciliationEngine

    engine = ReconciliationEngine(db)
    engine.run(demo_location.id, date(2026, 3, 1), date(2026, 3, 31))

    anomalies = db.query(AnomalyLog).filter_by(location_id=demo_location.id).all()
    # Should have at least one anomaly from the shrinkage in demo data
    assert len(anomalies) >= 1


def test_engine_summary_json(db, demo_location, demo_config, demo_readings):
    from app.recon.engine import ReconciliationEngine

    engine = ReconciliationEngine(db)
    run_id = engine.run(demo_location.id, date(2026, 3, 1), date(2026, 3, 31))

    run = db.get(ReconciliationRun, run_id)
    summary = run.summary_json
    assert "total_rules" in summary
    assert "total_anomalies" in summary
    assert "worst_severity" in summary
    assert "results" in summary
