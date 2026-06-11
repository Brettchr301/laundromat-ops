from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import (
    ReconciliationRun, ReconciliationResult, AnomalyLog,
    ReconStatus, Severity,
)
from app.db.session import get_db, SyncSessionLocal
from app.recon.engine import ReconciliationEngine

router = APIRouter()


# ── Schemas ─────────────────────────────────────────────────────

class RunRequest(BaseModel):
    location_id: int
    period_start: date
    period_end: date
    triggered_by: str = "api"


class RunResponse(BaseModel):
    run_id: int
    status: str
    summary: dict | None = None

    model_config = {"from_attributes": True}


class ResultResponse(BaseModel):
    id: int
    rule_name: str
    expected_value: float | None
    actual_value: float | None
    variance: float
    variance_pct: float | None
    confidence_band_low: float | None
    confidence_band_high: float | None
    confidence_score: float
    severity: str
    is_anomaly: bool
    explanation: str | None
    drill_down_json: dict | None
    contributing_reading_ids: list[int] | None

    model_config = {"from_attributes": True}


class RunDetailResponse(BaseModel):
    id: int
    location_id: int
    period_start: date
    period_end: date
    status: str
    triggered_by: str
    started_at: datetime
    completed_at: datetime | None
    summary_json: dict | None
    results: list[ResultResponse]

    model_config = {"from_attributes": True}


class RunListItem(BaseModel):
    id: int
    location_id: int
    period_start: date
    period_end: date
    status: str
    triggered_by: str
    started_at: datetime
    completed_at: datetime | None
    summary_json: dict | None

    model_config = {"from_attributes": True}


class AnomalyResponse(BaseModel):
    id: int
    location_id: int
    result_id: int
    rule_name: str
    severity: str
    variance_pct: float | None
    period_start: date
    period_end: date
    acknowledged: bool
    acknowledged_by: str | None
    acknowledged_at: datetime | None
    notes: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class AcknowledgeRequest(BaseModel):
    acknowledged_by: str
    notes: str | None = None


# ── Routes ──────────────────────────────────────────────────────

@router.post("/run", response_model=RunResponse)
async def trigger_reconciliation(req: RunRequest):
    """Trigger a reconciliation run (executes synchronously in a sync session)."""
    db = SyncSessionLocal()
    try:
        engine = ReconciliationEngine(db)
        run_id = engine.run(
            location_id=req.location_id,
            period_start=req.period_start,
            period_end=req.period_end,
            triggered_by=req.triggered_by,
        )
        # Re-fetch summary
        run = db.get(ReconciliationRun, run_id)
        return RunResponse(
            run_id=run.id,
            status=run.status.value,
            summary=run.summary_json,
        )
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        db.close()


@router.get("/runs", response_model=list[RunListItem])
async def list_runs(
    location_id: Optional[int] = Query(None),
    status: Optional[str] = Query(None),
    period_start: Optional[date] = Query(None),
    period_end: Optional[date] = Query(None),
    limit: int = Query(50, le=200),
    offset: int = Query(0),
    db: AsyncSession = Depends(get_db),
):
    """List reconciliation runs with optional filters."""
    stmt = select(ReconciliationRun).order_by(desc(ReconciliationRun.started_at))

    if location_id is not None:
        stmt = stmt.where(ReconciliationRun.location_id == location_id)
    if status is not None:
        stmt = stmt.where(ReconciliationRun.status == ReconStatus(status))
    if period_start is not None:
        stmt = stmt.where(ReconciliationRun.period_start >= period_start)
    if period_end is not None:
        stmt = stmt.where(ReconciliationRun.period_end <= period_end)

    stmt = stmt.offset(offset).limit(limit)
    result = await db.execute(stmt)
    runs = result.scalars().all()
    return [RunListItem.model_validate(r) for r in runs]


@router.get("/runs/{run_id}", response_model=RunDetailResponse)
async def get_run_detail(run_id: int, db: AsyncSession = Depends(get_db)):
    """Get a reconciliation run with all its results."""
    stmt = (
        select(ReconciliationRun)
        .options(selectinload(ReconciliationRun.results))
        .where(ReconciliationRun.id == run_id)
    )
    result = await db.execute(stmt)
    run = result.scalars().first()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    return RunDetailResponse(
        id=run.id,
        location_id=run.location_id,
        period_start=run.period_start,
        period_end=run.period_end,
        status=run.status.value,
        triggered_by=run.triggered_by,
        started_at=run.started_at,
        completed_at=run.completed_at,
        summary_json=run.summary_json,
        results=[ResultResponse.model_validate(r) for r in run.results],
    )


@router.get("/runs/{run_id}/results", response_model=list[ResultResponse])
async def get_run_results(run_id: int, db: AsyncSession = Depends(get_db)):
    """Get just the results for a specific run."""
    stmt = select(ReconciliationResult).where(ReconciliationResult.run_id == run_id)
    result = await db.execute(stmt)
    rows = result.scalars().all()
    if not rows:
        # Check if run exists
        run = await db.get(ReconciliationRun, run_id)
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
    return [ResultResponse.model_validate(r) for r in rows]


@router.get("/anomalies", response_model=list[AnomalyResponse])
async def list_anomalies(
    location_id: Optional[int] = Query(None),
    severity: Optional[str] = Query(None),
    acknowledged: Optional[bool] = Query(None),
    limit: int = Query(50, le=200),
    offset: int = Query(0),
    db: AsyncSession = Depends(get_db),
):
    """List anomalies with optional filters."""
    stmt = select(AnomalyLog).order_by(desc(AnomalyLog.created_at))

    if location_id is not None:
        stmt = stmt.where(AnomalyLog.location_id == location_id)
    if severity is not None:
        stmt = stmt.where(AnomalyLog.severity == Severity(severity))
    if acknowledged is not None:
        stmt = stmt.where(AnomalyLog.acknowledged == acknowledged)

    stmt = stmt.offset(offset).limit(limit)
    result = await db.execute(stmt)
    anomalies = result.scalars().all()
    return [AnomalyResponse.model_validate(a) for a in anomalies]


@router.post("/anomalies/{anomaly_id}/acknowledge", response_model=AnomalyResponse)
async def acknowledge_anomaly(
    anomaly_id: int,
    req: AcknowledgeRequest,
    db: AsyncSession = Depends(get_db),
):
    """Mark an anomaly as reviewed."""
    anomaly = await db.get(AnomalyLog, anomaly_id)
    if not anomaly:
        raise HTTPException(status_code=404, detail="Anomaly not found")

    anomaly.acknowledged = True
    anomaly.acknowledged_by = req.acknowledged_by
    anomaly.acknowledged_at = datetime.now(timezone.utc)
    anomaly.notes = req.notes
    await db.commit()
    await db.refresh(anomaly)
    return AnomalyResponse.model_validate(anomaly)
