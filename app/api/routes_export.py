"""Export API routes — CSV bundle and PDF report downloads."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db, SyncSessionLocal
from app.reporting.export import export_csv_bundle, export_pdf_report

router = APIRouter()


def _run_sync_export(func, location_id: int, period_start: date, period_end: date) -> bytes:
    """Run a sync export function using a sync session."""
    db = SyncSessionLocal()
    try:
        return func(db, location_id, period_start, period_end)
    finally:
        db.close()


@router.get("/{location_id}/csv")
async def download_csv(
    location_id: int,
    period_start: date = Query(...),
    period_end: date = Query(...),
):
    """Download CSV bundle as ZIP."""
    data = _run_sync_export(export_csv_bundle, location_id, period_start, period_end)
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=export_{location_id}_{period_start}_{period_end}.zip"},
    )


@router.get("/{location_id}/pdf")
async def download_pdf(
    location_id: int,
    period_start: date = Query(...),
    period_end: date = Query(...),
):
    """Download PDF report."""
    data = _run_sync_export(export_pdf_report, location_id, period_start, period_end)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=report_{location_id}_{period_start}_{period_end}.pdf"},
    )
