"""Ingest API routes: upload, document listing, review queue."""

from uuid import uuid4

from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.db.models import Document, Extraction, DocStatus
from app.ingest.archive import upload_attachment
from app.tasks.extraction_tasks import extract_document

router = APIRouter()


@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    document_type: str = Form("unknown"),
    document_subtype: str = Form(""),
    location_id: int | None = Form(None),
    db: AsyncSession = Depends(get_db),
):
    """Manual file upload endpoint for testing without Mailgun."""
    content = await file.read()
    email_uuid = str(uuid4())

    s3_key = await upload_attachment(
        email_uuid=email_uuid,
        index=0,
        filename=file.filename or "upload",
        content=content,
    )

    doc = Document(
        location_id=location_id,
        document_type=document_type,
        document_subtype=document_subtype or None,
        source_filename=file.filename,
        mime_type=file.content_type,
        s3_key=s3_key,
        extraction_status=DocStatus.pending,
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)

    extract_document.delay(doc.id)

    return {
        "id": doc.id,
        "uuid": doc.uuid,
        "status": doc.extraction_status.value,
        "s3_key": doc.s3_key,
    }


@router.get("/documents")
async def list_documents(
    status: DocStatus | None = Query(None),
    document_type: str | None = Query(None),
    location_id: int | None = Query(None),
    limit: int = Query(50, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """List documents with optional status/type/location filter."""
    stmt = select(Document).order_by(Document.created_at.desc())
    if status:
        stmt = stmt.where(Document.extraction_status == status)
    if document_type:
        stmt = stmt.where(Document.document_type == document_type)
    if location_id:
        stmt = stmt.where(Document.location_id == location_id)
    stmt = stmt.limit(limit).offset(offset)

    count_stmt = select(func.count(Document.id))
    if status:
        count_stmt = count_stmt.where(Document.extraction_status == status)
    if document_type:
        count_stmt = count_stmt.where(Document.document_type == document_type)
    if location_id:
        count_stmt = count_stmt.where(Document.location_id == location_id)

    result = await db.execute(stmt)
    total = await db.execute(count_stmt)

    docs = result.scalars().all()
    return {
        "total": total.scalar(),
        "documents": [
            {
                "id": d.id,
                "uuid": d.uuid,
                "document_type": d.document_type,
                "document_subtype": d.document_subtype,
                "source_filename": d.source_filename,
                "mime_type": d.mime_type,
                "status": d.extraction_status.value,
                "location_id": d.location_id,
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
            for d in docs
        ],
    }


@router.get("/documents/{document_id}")
async def get_document(
    document_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Get document detail with extraction data."""
    stmt = (
        select(Document)
        .options(selectinload(Document.extraction))
        .where(Document.id == document_id)
    )
    result = await db.execute(stmt)
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    extraction = None
    if doc.extraction:
        ext = doc.extraction
        extraction = {
            "id": ext.id,
            "document_type": ext.document_type,
            "period_start": ext.period_start.isoformat() if ext.period_start else None,
            "period_end": ext.period_end.isoformat() if ext.period_end else None,
            "confidence_score": float(ext.confidence_score) if ext.confidence_score else None,
            "extraction_method": ext.extraction_method,
            "extraction_errors": ext.extraction_errors,
            "electric_kwh": float(ext.electric_kwh) if ext.electric_kwh else None,
            "electric_cost": float(ext.electric_cost) if ext.electric_cost else None,
            "gas_therms": float(ext.gas_therms) if ext.gas_therms else None,
            "gas_cost": float(ext.gas_cost) if ext.gas_cost else None,
            "water_gallons": float(ext.water_gallons) if ext.water_gallons else None,
            "water_cost": float(ext.water_cost) if ext.water_cost else None,
            "transaction_count": ext.transaction_count,
            "transaction_gross": float(ext.transaction_gross) if ext.transaction_gross else None,
            "transaction_net": float(ext.transaction_net) if ext.transaction_net else None,
            "deposit_count": ext.deposit_count,
            "deposit_total": float(ext.deposit_total) if ext.deposit_total else None,
            "payroll_hours": float(ext.payroll_hours) if ext.payroll_hours else None,
            "payroll_gross": float(ext.payroll_gross) if ext.payroll_gross else None,
            "employee_count": ext.employee_count,
            "reviewed_by": ext.reviewed_by,
            "reviewed_at": ext.reviewed_at.isoformat() if ext.reviewed_at else None,
        }

    return {
        "id": doc.id,
        "uuid": doc.uuid,
        "document_type": doc.document_type,
        "document_subtype": doc.document_subtype,
        "source_filename": doc.source_filename,
        "mime_type": doc.mime_type,
        "status": doc.extraction_status.value,
        "s3_key": doc.s3_key,
        "location_id": doc.location_id,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "extraction": extraction,
    }


@router.get("/review-queue")
async def review_queue(
    location_id: int | None = Query(None),
    limit: int = Query(50, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Get documents needing manual review."""
    stmt = (
        select(Document)
        .options(selectinload(Document.extraction))
        .where(Document.extraction_status == DocStatus.manual_review)
        .order_by(Document.created_at.desc())
    )
    if location_id:
        stmt = stmt.where(Document.location_id == location_id)
    stmt = stmt.limit(limit).offset(offset)

    result = await db.execute(stmt)
    docs = result.scalars().all()

    return {
        "total": len(docs),
        "documents": [
            {
                "id": d.id,
                "uuid": d.uuid,
                "document_type": d.document_type,
                "source_filename": d.source_filename,
                "status": d.extraction_status.value,
                "location_id": d.location_id,
                "created_at": d.created_at.isoformat() if d.created_at else None,
                "confidence_score": (
                    float(d.extraction.confidence_score)
                    if d.extraction and d.extraction.confidence_score
                    else None
                ),
                "extraction_errors": (
                    d.extraction.extraction_errors
                    if d.extraction
                    else None
                ),
            }
            for d in docs
        ],
    }


@router.post("/documents/{document_id}/review")
async def submit_review(
    document_id: int,
    corrections: dict,
    reviewer: str = "manual",
    db: AsyncSession = Depends(get_db),
):
    """Submit manual correction for a document extraction."""
    from datetime import datetime, timezone

    stmt = (
        select(Document)
        .options(selectinload(Document.extraction))
        .where(Document.id == document_id)
    )
    result = await db.execute(stmt)
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    if not doc.extraction:
        raise HTTPException(status_code=400, detail="No extraction to review")

    ext = doc.extraction

    # Apply corrections to extraction fields
    allowed_fields = {
        "period_start", "period_end",
        "electric_kwh", "electric_cost", "gas_therms", "gas_cost",
        "water_gallons", "water_cost", "sewer_cost",
        "transaction_count", "transaction_gross", "transaction_net", "processor_fees",
        "deposit_count", "deposit_total",
        "payroll_hours", "payroll_gross", "payroll_net", "employee_count",
    }
    for field, value in corrections.items():
        if field in allowed_fields and hasattr(ext, field):
            setattr(ext, field, value)

    ext.reviewed_by = reviewer
    ext.reviewed_at = datetime.now(timezone.utc)
    ext.confidence_score = 1.0  # Manual review = full confidence
    doc.extraction_status = DocStatus.completed

    await db.commit()

    return {"status": "reviewed", "document_id": document_id}
