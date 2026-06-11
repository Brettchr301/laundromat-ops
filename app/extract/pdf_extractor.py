"""PDF text extraction, feeds to LLM extractor."""

import logging

import pdfplumber

from app.extract.base import BaseExtractor
from app.extract.schemas import ExtractionResult
from app.extract.llm_extractor import LLMExtractor

logger = logging.getLogger(__name__)

MIN_TEXT_LENGTH = 50  # Below this, flag for OCR


class PDFExtractor(BaseExtractor):
    """Extract text from PDF, then pass to LLM for structured extraction."""

    def __init__(self):
        self.llm = LLMExtractor()

    def extract(
        self, document_text: str, document_type: str, subtype: str
    ) -> ExtractionResult:
        """document_text here is the raw PDF bytes path or pre-extracted text."""
        # If text was already extracted upstream, use it directly
        if document_text and len(document_text) >= MIN_TEXT_LENGTH:
            return self.llm.extract(document_text, document_type, subtype)

        # Insufficient text — flag for OCR
        return ExtractionResult(
            document_type=document_type,
            extraction_method="pdf_ocr_needed",
            errors=["PDF text too short or empty — needs OCR processing"],
            confidence_score=0.0,
        )

    @staticmethod
    def extract_text_from_pdf(pdf_path: str) -> str:
        """Extract text from all pages of a PDF file."""
        pages_text = []
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    pages_text.append(text)
        return "\n\n".join(pages_text)
