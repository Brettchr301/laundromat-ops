"""End-to-end operator workflow tests using direct function calls."""
import pytest
import zipfile
import io
from datetime import date
from unittest.mock import patch

from tests.conftest import requires_postgres
from tests.factories import (
    make_customer, make_location, seed_standard_config, seed_full_month,
    make_document, make_extraction, make_reading, make_recon_run,
    make_recon_result, make_anomaly, make_config,
)
from app.db.models import (
    SourceType, MetricType, Granularity, DocStatus, Severity,
    Customer, Location, LocationConfig, NormalizedReading,
    Document, Extraction, ReconciliationRun, ReconciliationResult, AnomalyLog,
)


def test_customer_onboarding(db):
    """Full onboarding: create customer -> location -> config -> verify."""
    customer = make_customer(db, name="Onboarding Test", company_name="Fresh Laundry LLC")
    loc = make_location(db, customer, name="Main Street Store")
    configs = seed_standard_config(db, loc)

    # Verify customer persists
    loaded = db.query(Customer).filter(Customer.id == customer.id).one()
    assert loaded.name == "Onboarding Test"
    assert loaded.company_name == "Fresh Laundry LLC"

    # Verify location links to customer
    loaded_loc = db.query(Location).filter(Location.id == loc.id).one()
    assert loaded_loc.customer_id == customer.id
    assert loaded_loc.name == "Main Street Store"

    # Verify config loaded correctly via thresholds module
    from app.recon.thresholds import load_location_config
    config = load_location_config(db, loc.id, date(2026, 3, 15))
    assert "machine_mix" in config
    assert config["machine_mix"]["washers"] == 14
    assert "anomaly_thresholds" in config
    assert config["anomaly_thresholds"]["revenue_variance_pct"] == 10


def test_document_extraction_flow(db):
    """Document ingestion -> extraction record -> normalized readings."""
    customer = make_customer(db)
    loc = make_location(db, customer)

    # Create document + extraction
    doc = make_document(db, location=loc, doc_type="utility_bill", subtype="electric",
                        status=DocStatus.completed)
    extraction = make_extraction(db, doc,
                                 period_start=date(2026, 3, 1),
                                 period_end=date(2026, 3, 31),
                                 electric_kwh=4200.0,
                                 electric_cost=588.0,
                                 confidence_score=0.92,
                                 extraction_method="llm")

    # Verify extraction record
    loaded_ext = db.query(Extraction).filter(Extraction.document_id == doc.id).one()
    assert float(loaded_ext.electric_kwh) == 4200.0
    assert float(loaded_ext.electric_cost) == 588.0
    assert loaded_ext.extraction_method == "llm"

    # Create normalized readings from extraction data
    r1 = make_reading(db, loc, SourceType.utility_electric, MetricType.electric_kwh, 4200.0)
    r2 = make_reading(db, loc, SourceType.utility_electric, MetricType.electric_cost, 588.0)

    readings = db.query(NormalizedReading).filter(
        NormalizedReading.location_id == loc.id
    ).all()
    assert len(readings) == 2
    values = {float(r.value) for r in readings}
    assert 4200.0 in values
    assert 588.0 in values


@requires_postgres
def test_reconciliation_cycle(db):
    """Run reconciliation engine with known shrinkage data — Postgres only."""
    customer = make_customer(db)
    loc = make_location(db, customer)
    seed_standard_config(db, loc)
    seed_full_month(db, loc)

    from app.recon.engine import ReconciliationEngine
    engine = ReconciliationEngine(db)
    run_id = engine.run(loc.id, date(2026, 3, 1), date(2026, 3, 31), triggered_by="test")

    run = db.query(ReconciliationRun).get(run_id)
    assert run is not None
    assert run.status.value == "completed"
    assert run.summary_json["total_anomalies"] >= 0


def test_digest_build_flow(db):
    """Build a digest payload and render HTML."""
    customer = make_customer(db, company_name="Digest Test LLC")
    loc = make_location(db, customer, name="Downtown Location")
    seed_full_month(db, loc)

    from app.reporting.digest import build_digest, render_digest_html

    digest = build_digest(db, customer.id, date(2026, 3, 1), date(2026, 3, 31))

    # Verify payload structure
    assert digest["customer_name"] == "Digest Test LLC"
    assert "period" in digest
    assert "locations" in digest
    assert len(digest["locations"]) == 1

    loc_data = digest["locations"][0]
    assert loc_data["name"] == "Downtown Location"
    assert loc_data["total_revenue"] > 0
    assert "estimated_shrinkage" in loc_data
    assert "shrinkage_pct" in loc_data
    assert "top_anomalies" in loc_data
    assert "trend" in loc_data
    assert loc_data["status"] in ("green", "yellow", "red")

    # Render HTML
    html = render_digest_html(digest)
    assert "Digest Test LLC" in html
    assert "Downtown Location" in html
    assert "LaundroMatOps Weekly Report" in html
    assert "Total Revenue" in html


def test_anomaly_lifecycle(db):
    """Create anomaly, verify unacknowledged, then acknowledge."""
    customer = make_customer(db)
    loc = make_location(db, customer)
    run = make_recon_run(db, loc)
    result = make_recon_result(db, run)
    anomaly = make_anomaly(db, loc, result)

    # Initially unacknowledged
    loaded = db.query(AnomalyLog).get(anomaly.id)
    assert loaded.acknowledged is False

    # Acknowledge
    loaded.acknowledged = True
    loaded.acknowledged_by = "operator@test.com"
    db.flush()

    # Verify persisted
    reloaded = db.query(AnomalyLog).get(anomaly.id)
    assert reloaded.acknowledged is True
    assert reloaded.acknowledged_by == "operator@test.com"


def test_export_csv_structure(db):
    """Export CSV bundle and verify ZIP contents."""
    customer = make_customer(db)
    loc = make_location(db, customer)
    seed_full_month(db, loc)
    seed_standard_config(db, loc)
    run = make_recon_run(db, loc)
    result = make_recon_result(db, run)
    anomaly = make_anomaly(db, loc, result)

    from app.reporting.export import export_csv_bundle
    zip_bytes = export_csv_bundle(db, loc.id, date(2026, 3, 1), date(2026, 3, 31))

    assert len(zip_bytes) > 0
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = zf.namelist()
        assert "readings.csv" in names
        assert "reconciliation_results.csv" in names
        assert "anomaly_log.csv" in names
        assert "config_snapshot.csv" in names

        # Verify readings CSV has data
        readings_csv = zf.read("readings.csv").decode("utf-8")
        assert "source_type" in readings_csv
        assert "metric" in readings_csv
        lines = readings_csv.strip().split("\n")
        assert len(lines) > 1  # header + at least one data row

        # Verify anomaly CSV has our anomaly
        anomaly_csv = zf.read("anomaly_log.csv").decode("utf-8")
        assert "test_rule" in anomaly_csv
