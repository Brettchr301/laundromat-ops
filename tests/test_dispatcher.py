"""Tests for app.extract.dispatcher — dispatch_extraction routing."""
import pytest
from unittest.mock import patch, MagicMock

from app.extract.schemas import ExtractionResult
from app.extract.dispatcher import dispatch_extraction


def _mock_result(method: str) -> ExtractionResult:
    return ExtractionResult(
        document_type="test",
        extraction_method=method,
        confidence_score=0.9,
    )


class TestDispatchExtraction:
    @patch("app.extract.dispatcher.CSVExtractor")
    def test_csv_card_system_routes_to_csv(self, MockCSV):
        MockCSV.return_value.extract.return_value = _mock_result("csv_template")
        result = dispatch_extraction("data", "card_system", "fascard", "text/csv")
        MockCSV.return_value.extract.assert_called_once()
        assert result.extraction_method == "csv_template"

    @patch("app.extract.dispatcher.CSVExtractor")
    def test_csv_payroll_routes_to_csv(self, MockCSV):
        MockCSV.return_value.extract.return_value = _mock_result("csv_template")
        result = dispatch_extraction("data", "payroll", "gusto", "text/csv")
        MockCSV.return_value.extract.assert_called_once()

    @patch("app.extract.dispatcher.PDFExtractor")
    def test_pdf_routes_to_pdf_extractor(self, MockPDF):
        MockPDF.return_value.extract.return_value = _mock_result("pdf")
        result = dispatch_extraction("data", "utility_bill", "electric", "application/pdf")
        MockPDF.return_value.extract.assert_called_once()

    @patch("app.extract.dispatcher.LLMExtractor")
    def test_html_routes_to_llm(self, MockLLM):
        MockLLM.return_value.extract.return_value = _mock_result("llm")
        result = dispatch_extraction("data", "utility_bill", "electric", "text/html")
        MockLLM.return_value.extract.assert_called_once()

    @patch("app.extract.dispatcher.LLMExtractor")
    def test_plain_text_routes_to_llm(self, MockLLM):
        MockLLM.return_value.extract.return_value = _mock_result("llm")
        result = dispatch_extraction("data", "utility_bill", "electric", "text/plain")
        MockLLM.return_value.extract.assert_called_once()

    def test_unknown_mime_routes_to_manual_review(self):
        result = dispatch_extraction("short", "utility_bill", "electric", "application/octet-stream")
        assert result.extraction_method == "manual_review"

    def test_unknown_doc_type_handled(self):
        result = dispatch_extraction("data", "unknown", "none", "text/csv")
        assert result.extraction_method == "manual_review"
        assert result.confidence_score == 0.0

    @patch("app.extract.dispatcher.LLMExtractor")
    def test_dispatch_returns_extraction_result(self, MockLLM):
        MockLLM.return_value.extract.return_value = _mock_result("llm")
        result = dispatch_extraction("data", "bank_statement", "checking", "text/plain")
        assert isinstance(result, ExtractionResult)
