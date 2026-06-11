"""Abstract base extractor interface."""

from abc import ABC, abstractmethod
from app.extract.schemas import ExtractionResult


class BaseExtractor(ABC):
    """All extractors implement this interface."""

    @abstractmethod
    def extract(
        self, document_text: str, document_type: str, subtype: str
    ) -> ExtractionResult:
        """Extract structured data from document text.

        Args:
            document_text: Raw text content of the document.
            document_type: Type of document (utility_bill, bank_statement, etc.)
            subtype: Subtype (electric, gas, fascard, etc.)

        Returns:
            ExtractionResult with structured data and confidence score.
        """
        ...
