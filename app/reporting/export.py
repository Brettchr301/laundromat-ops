"""Data-room exports — CSV bundle (ZIP) and PDF report via WeasyPrint."""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import date

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import and_
from sqlalchemy.orm import Session
from weasyprint import HTML

from app.db.models import (
    NormalizedReading, ReconciliationRun, ReconciliationResult,
    AnomalyLog, LocationConfig, Location,
)


def _rows_to_csv(columns: list[str], rows: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns)
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buf.getvalue()


def export_csv_bundle(
    db: Session,
    location_id: int,
    period_start: date,
    period_end: date,
) -> bytes:
    """Return a ZIP file (as bytes) containing CSV exports for the period."""

    # readings.csv
    readings = (
        db.query(NormalizedReading)
        .filter(
            NormalizedReading.location_id == location_id,
            NormalizedReading.period_start >= period_start,
            NormalizedReading.period_end <= period_end,
        )
        .all()
    )
    readings_cols = [
        "id", "source_type", "metric", "value",
        "period_start", "period_end", "granularity", "confidence_score",
    ]
    readings_rows = [
        {c: getattr(r, c).value if hasattr(getattr(r, c), "value") else getattr(r, c) for c in readings_cols}
        for r in readings
    ]

    # reconciliation_results.csv
    runs = (
        db.query(ReconciliationRun)
        .filter(
            ReconciliationRun.location_id == location_id,
            ReconciliationRun.period_start >= period_start,
            ReconciliationRun.period_end <= period_end,
        )
        .all()
    )
    run_ids = [r.id for r in runs]
    recon_results = (
        db.query(ReconciliationResult)
        .filter(ReconciliationResult.run_id.in_(run_ids))
        .all()
    ) if run_ids else []
    recon_cols = [
        "id", "run_id", "rule_name", "expected_value", "actual_value",
        "variance", "variance_pct", "severity", "is_anomaly", "explanation",
    ]
    recon_rows = [
        {c: getattr(r, c).value if hasattr(getattr(r, c), "value") else getattr(r, c) for c in recon_cols}
        for r in recon_results
    ]

    # anomaly_log.csv
    anomalies = (
        db.query(AnomalyLog)
        .filter(
            AnomalyLog.location_id == location_id,
            AnomalyLog.period_start >= period_start,
            AnomalyLog.period_end <= period_end,
        )
        .all()
    )
    anomaly_cols = [
        "id", "rule_name", "severity", "variance_pct",
        "period_start", "period_end", "acknowledged", "notes",
    ]
    anomaly_rows = [
        {c: getattr(a, c).value if hasattr(getattr(a, c), "value") else getattr(a, c) for c in anomaly_cols}
        for a in anomalies
    ]

    # config_snapshot.csv
    configs = (
        db.query(LocationConfig)
        .filter(
            LocationConfig.location_id == location_id,
            LocationConfig.effective_to.is_(None),
        )
        .all()
    )
    config_cols = ["id", "config_key", "config_value", "effective_from", "notes"]
    config_rows = [
        {c: str(getattr(cfg, c)) for c in config_cols}
        for cfg in configs
    ]

    # Build ZIP
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("readings.csv", _rows_to_csv(readings_cols, readings_rows))
        zf.writestr("reconciliation_results.csv", _rows_to_csv(recon_cols, recon_rows))
        zf.writestr("anomaly_log.csv", _rows_to_csv(anomaly_cols, anomaly_rows))
        zf.writestr("config_snapshot.csv", _rows_to_csv(config_cols, config_rows))
    return zip_buf.getvalue()


def export_pdf_report(
    db: Session,
    location_id: int,
    period_start: date,
    period_end: date,
) -> bytes:
    """Render an HTML report and convert to PDF via WeasyPrint."""
    location = db.query(Location).get(location_id)
    if location is None:
        raise ValueError(f"Location {location_id} not found")

    # Gather data
    readings = (
        db.query(NormalizedReading)
        .filter(
            NormalizedReading.location_id == location_id,
            NormalizedReading.period_start >= period_start,
            NormalizedReading.period_end <= period_end,
        )
        .all()
    )

    runs = (
        db.query(ReconciliationRun)
        .filter(
            ReconciliationRun.location_id == location_id,
            ReconciliationRun.period_start >= period_start,
            ReconciliationRun.period_end <= period_end,
        )
        .all()
    )
    run_ids = [r.id for r in runs]
    recon_results = (
        db.query(ReconciliationResult)
        .filter(ReconciliationResult.run_id.in_(run_ids))
        .all()
    ) if run_ids else []

    anomalies = (
        db.query(AnomalyLog)
        .filter(
            AnomalyLog.location_id == location_id,
            AnomalyLog.period_start >= period_start,
            AnomalyLog.period_end <= period_end,
        )
        .all()
    )

    # Revenue summary
    revenue_by_metric: dict[str, float] = {}
    for r in readings:
        key = r.metric.value if hasattr(r.metric, "value") else str(r.metric)
        revenue_by_metric[key] = revenue_by_metric.get(key, 0) + float(r.value)

    period_label = f"{period_start.strftime('%b %d, %Y')} - {period_end.strftime('%b %d, %Y')}"

    html_str = f"""
    <!DOCTYPE html>
    <html><head><meta charset="utf-8">
    <style>
      body {{ font-family: Arial, sans-serif; font-size: 12px; color: #333; margin: 40px; }}
      h1 {{ color: #1a365d; font-size: 24px; }}
      h2 {{ color: #1a365d; font-size: 16px; margin-top: 28px; border-bottom: 2px solid #1a365d; padding-bottom: 4px; }}
      table {{ width: 100%; border-collapse: collapse; margin-top: 10px; }}
      th {{ background: #1a365d; color: #fff; padding: 8px; text-align: left; font-size: 11px; }}
      td {{ padding: 6px 8px; border-bottom: 1px solid #e2e8f0; font-size: 11px; }}
      .cover {{ text-align: center; padding: 80px 0; }}
      .cover h1 {{ font-size: 32px; margin-bottom: 8px; }}
      .cover p {{ font-size: 16px; color: #555; }}
      .severity-critical {{ color: #ef4444; font-weight: bold; }}
      .severity-alert {{ color: #f97316; font-weight: bold; }}
      .severity-warning {{ color: #eab308; }}
      .severity-info {{ color: #22c55e; }}
    </style>
    </head><body>

    <div class="cover">
      <h1>LaundroMatOps Report</h1>
      <p>{location.name}</p>
      <p>{period_label}</p>
    </div>

    <h2>Revenue Summary</h2>
    <table>
      <tr><th>Metric</th><th>Total</th></tr>
    """
    for metric, total in sorted(revenue_by_metric.items()):
        html_str += f"<tr><td>{metric}</td><td>${total:,.2f}</td></tr>\n"

    html_str += """
    </table>
    <h2>Reconciliation Results</h2>
    <table>
      <tr><th>Run</th><th>Rule</th><th>Expected</th><th>Actual</th><th>Variance</th><th>Severity</th></tr>
    """
    for rr in recon_results:
        sev = rr.severity.value if hasattr(rr.severity, "value") else str(rr.severity)
        exp = f"${float(rr.expected_value):,.2f}" if rr.expected_value is not None else "N/A"
        act = f"${float(rr.actual_value):,.2f}" if rr.actual_value is not None else "N/A"
        var_str = f"${float(rr.variance):,.2f}"
        html_str += f'<tr><td>{rr.run_id}</td><td>{rr.rule_name}</td><td>{exp}</td><td>{act}</td><td>{var_str}</td><td class="severity-{sev}">{sev.upper()}</td></tr>\n'

    html_str += """
    </table>
    <h2>Anomaly History</h2>
    <table>
      <tr><th>Date</th><th>Rule</th><th>Severity</th><th>Variance %</th><th>Acknowledged</th></tr>
    """
    for a in anomalies:
        sev = a.severity.value if hasattr(a.severity, "value") else str(a.severity)
        var_pct = f"{float(a.variance_pct):.1f}%" if a.variance_pct is not None else "N/A"
        ack = "Yes" if a.acknowledged else "No"
        html_str += f'<tr><td>{a.period_start}</td><td>{a.rule_name}</td><td class="severity-{sev}">{sev.upper()}</td><td>{var_pct}</td><td>{ack}</td></tr>\n'

    html_str += """
    </table>
    <p style="margin-top:40px;text-align:center;font-size:10px;color:#aaa;">
      Generated by LaundroMatOps
    </p>
    </body></html>
    """

    pdf_bytes = HTML(string=html_str).write_pdf()
    return pdf_bytes
