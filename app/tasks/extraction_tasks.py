"""Celery tasks for document extraction."""

import logging
import os
import tempfile

from app.tasks.celery_app import celery_app
from app.db.session import SyncSessionLocal
from app.db.models import (
    Document, Extraction, NormalizedReading, DocStatus,
    SourceType, MetricType, Granularity,
)
from app.ingest.archive import get_s3_client
from app.config import get_settings
from app.extract.dispatcher import dispatch_extraction
from app.extract.pdf_extractor import PDFExtractor
from app.extract.confidence import needs_review
from app.extract.schemas import (
    UtilityBillExtraction,
    BankStatementExtraction,
    CardSystemExtraction,
    PayrollExtraction,
)

logger = logging.getLogger(__name__)


def _download_from_s3(s3_key: str) -> bytes:
    """Download a file from S3 and return its contents."""
    settings = get_settings()
    client = get_s3_client()
    response = client.get_object(Bucket=settings.s3_bucket_name, Key=s3_key)
    return response["Body"].read()


def _extraction_to_db(result, document: Document) -> Extraction:
    """Map an ExtractionResult to an Extraction DB record."""
    ext = Extraction(
        document_id=document.id,
        location_id=document.location_id,
        document_type=document.document_type,
        confidence_score=result.confidence_score,
        extraction_method=result.extraction_method,
        extraction_errors={"errors": result.errors} if result.errors else None,
    )

    data = result.data
    if data is None:
        return ext

    # Common period fields
    if hasattr(data, "period_start"):
        ext.period_start = data.period_start
    if hasattr(data, "period_end"):
        ext.period_end = data.period_end

    if isinstance(data, UtilityBillExtraction):
        if data.utility_type == "electric":
            ext.electric_kwh = data.usage_amount
            ext.electric_cost = data.total_charge
        elif data.utility_type == "gas":
            ext.gas_therms = data.usage_amount
            ext.gas_cost = data.total_charge
        elif data.utility_type in ("water", "sewer"):
            ext.water_gallons = data.usage_amount
            ext.water_cost = data.total_charge
            if data.utility_type == "sewer":
                ext.sewer_cost = data.total_charge

    elif isinstance(data, BankStatementExtraction):
        ext.deposit_count = data.deposit_count
        ext.deposit_total = data.total_deposits

    elif isinstance(data, CardSystemExtraction):
        ext.transaction_count = data.total_cycles
        ext.transaction_gross = data.gross_revenue
        ext.transaction_net = data.net_revenue
        ext.processor_fees = data.processing_fees

    elif isinstance(data, PayrollExtraction):
        ext.payroll_hours = data.total_hours
        ext.payroll_gross = data.gross_pay
        ext.payroll_net = data.net_pay
        ext.employee_count = data.employee_count

    return ext


def _create_normalized_readings(extraction: Extraction, document: Document) -> list[NormalizedReading]:
    """Create NormalizedReading rows from an Extraction record."""
    readings = []
    if not extraction.period_start or not extraction.period_end or not document.location_id:
        return readings

    base = dict(
        location_id=document.location_id,
        period_start=extraction.period_start,
        period_end=extraction.period_end,
        granularity=Granularity.billing_cycle,
        confidence_score=extraction.confidence_score or 1.0,
    )

    metric_pairs = [
        (extraction.electric_kwh, SourceType.utility_electric, MetricType.electric_kwh),
        (extraction.electric_cost, SourceType.utility_electric, MetricType.electric_cost),
        (extraction.gas_therms, SourceType.utility_gas, MetricType.gas_therms),
        (extraction.gas_cost, SourceType.utility_gas, MetricType.gas_cost),
        (extraction.water_gallons, SourceType.utility_water, MetricType.water_gallons),
        (extraction.water_cost, SourceType.utility_water, MetricType.water_cost),
        (extraction.transaction_count, SourceType.card_system, MetricType.card_cycles),
        (extraction.transaction_gross, SourceType.card_system, MetricType.card_revenue),
        (extraction.deposit_total, SourceType.bank_deposit, MetricType.bank_deposit_total),
        (extraction.deposit_count, SourceType.bank_deposit, MetricType.bank_deposit_count),
        (extraction.payroll_hours, SourceType.payroll, MetricType.payroll_hours),
        (extraction.payroll_gross, SourceType.payroll, MetricType.payroll_cost),
        (extraction.employee_count, SourceType.payroll, MetricType.payroll_headcount),
    ]

    for value, source_type, metric in metric_pairs:
        if value is not None and float(value) != 0:
            readings.append(NormalizedReading(
                **base,
                source_type=source_type,
                metric=metric,
                value=float(value),
            ))

    return readings


@celery_app.task(
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=300,
)
def extract_document(self, document_id: int):
    """Extract structured data from a document.

    Downloads from S3 if needed, dispatches to the appropriate extractor,
    saves Extraction record, normalizes into NormalizedReading rows.
    On failure after retries, marks for manual review.
    """
    db = SyncSessionLocal()
    try:
        document = db.get(Document, document_id)
        if not document:
            logger.error("Document %d not found", document_id)
            return

        document.extraction_status = DocStatus.processing
        db.commit()

        # Download document content from S3
        content_bytes = _download_from_s3(document.s3_key)
        mime = (document.mime_type or "").lower()

        # For PDFs, extract text first
        if "pdf" in mime:
            tmp_path = None
            try:
                with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                    tmp_path = tmp.name
                    tmp.write(content_bytes)
                    tmp.flush()
                document_text = PDFExtractor.extract_text_from_pdf(tmp_path)
            finally:
                if tmp_path and os.path.exists(tmp_path):
                    os.unlink(tmp_path)
        else:
            document_text = content_bytes.decode("utf-8", errors="replace")

        # Dispatch to extractor
        result = dispatch_extraction(
            document_text=document_text,
            document_type=document.document_type,
            subtype=document.document_subtype or "",
            mime_type=document.mime_type,
        )

        # Save Extraction record
        extraction = _extraction_to_db(result, document)
        extraction.raw_llm_response = {"extraction_method": result.extraction_method}
        db.add(extraction)

        # Create NormalizedReading rows
        readings = _create_normalized_readings(extraction, document)
        for r in readings:
            db.add(r)

        # Update document status
        if needs_review(result):
            document.extraction_status = DocStatus.manual_review
        elif result.errors:
            document.extraction_status = DocStatus.failed
        else:
            document.extraction_status = DocStatus.completed

        db.commit()
        logger.info(
            "Document %d extracted: type=%s confidence=%.2f status=%s",
            document_id, document.document_type,
            result.confidence_score, document.extraction_status.value,
        )

    except Exception as exc:
        db.rollback()
        # On final retry failure, mark for manual review
        if self.request.retries >= self.max_retries:
            try:
                document = db.get(Document, document_id)
                if document:
                    document.extraction_status = DocStatus.manual_review
                    db.commit()
            except Exception:
                db.rollback()
            logger.error("Document %d failed after max retries", document_id)
        else:
            raise self.retry(exc=exc)
    finally:
        db.close()
