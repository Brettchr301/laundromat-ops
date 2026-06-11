"""Routes documents to the correct extractor based on type + mime_type."""

from app.extract.schemas import ExtractionResult
from app.extract.llm_extractor import LLMExtractor
from app.extract.csv_extractor import CSVExtractor
from app.extract.pdf_extractor import PDFExtractor

CSV_MIME_TYPES = {"text/csv", "application/csv", "application/vnd.ms-excel"}
PDF_MIME_TYPES = {"application/pdf"}
TEXT_MIME_TYPES = {"text/plain", "text/html", "message/rfc822"}

# Document types that support CSV extraction
CSV_DOC_TYPES = {"card_system", "payroll"}


class ManualReviewExtractor:
    """Stub extractor that marks documents for manual review."""

    def extract(
        self, document_text: str, document_type: str, subtype: str
    ) -> ExtractionResult:
        return ExtractionResult(
            document_type=document_type,
            extraction_method="manual_review",
            errors=["Document routed to manual review"],
            confidence_score=0.0,
        )


def dispatch_extraction(
    document_text: str,
    document_type: str,
    subtype: str,
    mime_type: str | None,
) -> ExtractionResult:
    """Pick the right extractor and run it."""
    mime = (mime_type or "").lower().strip()

    # Unknown document type -> manual review
    if document_type == "unknown":
        return ManualReviewExtractor().extract(document_text, document_type, subtype)

    # CSV files for card_system or payroll -> CSV extractor
    if mime in CSV_MIME_TYPES and document_type in CSV_DOC_TYPES:
        return CSVExtractor().extract(document_text, document_type, subtype)

    # PDF files -> PDF extractor (which chains to LLM)
    if mime in PDF_MIME_TYPES:
        return PDFExtractor().extract(document_text, document_type, subtype)

    # Text/HTML -> LLM extractor directly
    if mime in TEXT_MIME_TYPES or not mime:
        return LLMExtractor().extract(document_text, document_type, subtype)

    # Fallback: try LLM if we have text
    if document_text and len(document_text) > 20:
        return LLMExtractor().extract(document_text, document_type, subtype)

    return ManualReviewExtractor().extract(document_text, document_type, subtype)
