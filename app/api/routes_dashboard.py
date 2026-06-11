"""Dashboard API routes — overview, metrics, anomalies, config, drill-down."""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, desc, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.db.models import (
    Customer, Location, NormalizedReading, ReconciliationRun,
    ReconciliationResult, AnomalyLog, LocationConfig,
    MetricType, Granularity, Severity,
)

router = APIRouter()


# ── GET /overview ──────────────────────────────────────────────

@router.get("/overview")
async def overview(
    customer_id: int = Query(..., description="Customer to query"),
    db: AsyncSession = Depends(get_db),
):
    """All-locations summary for a customer."""
    result = await db.execute(
        Location.__table__.select().where(
            Location.customer_id == customer_id,
            Location.is_active.is_(True),
        )
    )
    locations = result.fetchall()

    payload = []
    for loc in locations:
        # Latest revenue (most recent normalized reading for card_revenue)
        rev_q = await db.execute(
            func.coalesce(func.sum(NormalizedReading.value), 0)
            .select()
            .where(
                NormalizedReading.location_id == loc.id,
                NormalizedReading.metric == MetricType.card_revenue,
            )
        )
        total_revenue = float(rev_q.scalar() or 0)

        dep_q = await db.execute(
            func.coalesce(func.sum(NormalizedReading.value), 0)
            .select()
            .where(
                NormalizedReading.location_id == loc.id,
                NormalizedReading.metric == MetricType.bank_deposit_total,
            )
        )
        total_deposits = float(dep_q.scalar() or 0)
        shrinkage = max(total_revenue - total_deposits, 0)

        anom_q = await db.execute(
            func.count(AnomalyLog.id)
            .select()
            .where(
                AnomalyLog.location_id == loc.id,
                AnomalyLog.acknowledged.is_(False),
            )
        )
        anomaly_count = int(anom_q.scalar() or 0)

        worst_sev = "green"
        if anomaly_count:
            sev_q = await db.execute(
                AnomalyLog.__table__.select()
                .where(
                    AnomalyLog.location_id == loc.id,
                    AnomalyLog.acknowledged.is_(False),
                )
                .order_by(desc(AnomalyLog.severity))
                .limit(1)
            )
            top = sev_q.fetchone()
            if top:
                s = top.severity if isinstance(top.severity, str) else top.severity.value
                worst_sev = "red" if s in ("alert", "critical") else ("yellow" if s == "warning" else "green")

        payload.append({
            "id": loc.id,
            "name": loc.name,
            "status": worst_sev,
            "total_revenue": round(total_revenue, 2),
            "estimated_shrinkage": round(shrinkage, 2),
            "anomaly_count": anomaly_count,
        })

    return {"locations": payload}


# ── GET /location/{id}/metrics ──────────────────────────────────

@router.get("/location/{location_id}/metrics")
async def location_metrics(
    location_id: int,
    metric: str = Query("card_revenue"),
    granularity: str = Query("monthly"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """Time-series data for charts."""
    filters = [
        NormalizedReading.location_id == location_id,
        NormalizedReading.metric == metric,
    ]
    if granularity:
        filters.append(NormalizedReading.granularity == granularity)
    if start_date:
        filters.append(NormalizedReading.period_start >= start_date)
    if end_date:
        filters.append(NormalizedReading.period_end <= end_date)

    result = await db.execute(
        NormalizedReading.__table__.select()
        .where(*filters)
        .order_by(NormalizedReading.period_start)
    )
    rows = result.fetchall()

    return {
        "metric": metric,
        "data": [
            {
                "period_start": str(r.period_start),
                "period_end": str(r.period_end),
                "value": float(r.value),
            }
            for r in rows
        ],
    }


# ── GET /location/{id}/anomalies ──────────────────────────────

@router.get("/location/{location_id}/anomalies")
async def location_anomalies(
    location_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Anomaly timeline for a location."""
    result = await db.execute(
        AnomalyLog.__table__.select()
        .where(AnomalyLog.location_id == location_id)
        .order_by(desc(AnomalyLog.created_at))
    )
    rows = result.fetchall()

    return {
        "anomalies": [
            {
                "id": r.id,
                "rule_name": r.rule_name,
                "severity": r.severity if isinstance(r.severity, str) else r.severity.value,
                "variance_pct": float(r.variance_pct) if r.variance_pct else None,
                "period_start": str(r.period_start),
                "period_end": str(r.period_end),
                "acknowledged": r.acknowledged,
                "notes": r.notes,
                "created_at": str(r.created_at),
            }
            for r in rows
        ],
    }


# ── POST /anomaly/{id}/acknowledge ──────────────────────────────

@router.post("/anomaly/{anomaly_id}/acknowledge")
async def acknowledge_anomaly(
    anomaly_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Mark an anomaly as acknowledged."""
    result = await db.execute(
        AnomalyLog.__table__.select().where(AnomalyLog.id == anomaly_id)
    )
    row = result.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Anomaly not found")

    await db.execute(
        AnomalyLog.__table__.update()
        .where(AnomalyLog.id == anomaly_id)
        .values(acknowledged=True, acknowledged_at=datetime.utcnow())
    )
    await db.commit()
    return {"status": "acknowledged", "id": anomaly_id}


# ── GET /location/{id}/config ──────────────────────────────────

@router.get("/location/{location_id}/config")
async def location_config(
    location_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Current active configuration for a location."""
    result = await db.execute(
        LocationConfig.__table__.select()
        .where(
            LocationConfig.location_id == location_id,
            LocationConfig.effective_to.is_(None),
        )
        .order_by(LocationConfig.config_key)
    )
    rows = result.fetchall()

    return {
        "configs": [
            {
                "id": r.id,
                "config_key": r.config_key,
                "config_value": r.config_value,
                "effective_from": str(r.effective_from),
                "notes": r.notes,
            }
            for r in rows
        ],
    }


# ── PUT /location/{id}/config ──────────────────────────────────

@router.put("/location/{location_id}/config")
async def update_location_config(
    location_id: int,
    body: dict,
    db: AsyncSession = Depends(get_db),
):
    """Update config — expire old entry, create new."""
    config_key = body.get("config_key")
    config_value = body.get("config_value")
    notes = body.get("notes")
    if not config_key or config_value is None:
        raise HTTPException(status_code=422, detail="config_key and config_value required")

    today = date.today()

    # Expire current entry
    await db.execute(
        LocationConfig.__table__.update()
        .where(
            LocationConfig.location_id == location_id,
            LocationConfig.config_key == config_key,
            LocationConfig.effective_to.is_(None),
        )
        .values(effective_to=today)
    )

    # Insert new
    await db.execute(
        LocationConfig.__table__.insert().values(
            location_id=location_id,
            config_key=config_key,
            config_value=config_value,
            effective_from=today,
            notes=notes,
        )
    )
    await db.commit()
    return {"status": "updated", "config_key": config_key}


# ── GET /recon/{run_id}/drill-down ──────────────────────────────

@router.get("/recon/{run_id}/drill-down")
async def recon_drill_down(
    run_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Detailed drill-down for a reconciliation run."""
    run_result = await db.execute(
        ReconciliationRun.__table__.select().where(ReconciliationRun.id == run_id)
    )
    run = run_result.fetchone()
    if not run:
        raise HTTPException(status_code=404, detail="Reconciliation run not found")

    results_q = await db.execute(
        ReconciliationResult.__table__.select()
        .where(ReconciliationResult.run_id == run_id)
        .order_by(desc(ReconciliationResult.severity))
    )
    results = results_q.fetchall()

    return {
        "run": {
            "id": run.id,
            "location_id": run.location_id,
            "period_start": str(run.period_start),
            "period_end": str(run.period_end),
            "status": run.status if isinstance(run.status, str) else run.status.value,
            "started_at": str(run.started_at),
            "completed_at": str(run.completed_at) if run.completed_at else None,
            "summary": run.summary_json,
        },
        "results": [
            {
                "id": r.id,
                "rule_name": r.rule_name,
                "expected_value": float(r.expected_value) if r.expected_value is not None else None,
                "actual_value": float(r.actual_value) if r.actual_value is not None else None,
                "variance": float(r.variance),
                "variance_pct": float(r.variance_pct) if r.variance_pct is not None else None,
                "severity": r.severity if isinstance(r.severity, str) else r.severity.value,
                "is_anomaly": r.is_anomaly,
                "explanation": r.explanation,
                "drill_down": r.drill_down_json,
            }
            for r in results
        ],
    }
