"""Tests for LLM extractor using mocked Anthropic client."""
import pytest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.extract.llm_extractor import LLMExtractor, TYPE_MAP
from app.extract.schemas import (
    ExtractionResult,
    UtilityBillExtraction,
    BankStatementExtraction,
    CardSystemExtraction,
    PayrollExtraction,
)
from app.extract.prompts import utility_bill
from tests.mocks import MockAnthropicClient, _make_tool_use_response


@pytest.fixture
def mock_client():
    return MockAnthropicClient()


@pytest.fixture
def extractor(mock_client):
    return LLMExtractor(client=mock_client, model="test-model")


# ── Success cases ──────────────────────────────────────────────

def test_utility_bill_extraction_success(extractor):
    result = extractor.extract("Electric bill text...", "utility_bill", "electric")
    assert result.data is not None
    assert isinstance(result.data, UtilityBillExtraction)
    assert result.data.provider_name == "PECO Energy"
    assert result.data.usage_amount == 4200.0
    assert result.data.total_charge == 588.00
    assert result.errors == []


def test_bank_statement_extraction_success(extractor):
    result = extractor.extract("Bank statement text...", "bank_statement", "")
    assert result.data is not None
    assert isinstance(result.data, BankStatementExtraction)
    assert result.data.bank_name == "PNC Bank"
    assert result.data.deposit_count == 22
    assert result.data.total_deposits == 12250.0


def test_card_system_extraction_success(extractor):
    result = extractor.extract("Card system export...", "card_system", "")
    assert result.data is not None
    assert isinstance(result.data, CardSystemExtraction)
    assert result.data.provider_name == "FasCard"
    assert result.data.total_cycles == 2500
    assert result.data.gross_revenue == 12250.0


def test_payroll_extraction_success(extractor):
    result = extractor.extract("Payroll report...", "payroll", "")
    assert result.data is not None
    assert isinstance(result.data, PayrollExtraction)
    assert result.data.provider_name == "Gusto"
    assert result.data.total_hours == 320.0
    assert result.data.gross_pay == 4640.0


# ── Error cases ────────────────────────────────────────────────

def test_unknown_document_type_returns_error(extractor):
    result = extractor.extract("Some text", "invoice", "")
    assert result.data is None
    assert result.confidence_score == 0.0
    assert any("Unknown document type" in e for e in result.errors)


def test_no_tool_use_block_returns_error():
    """Mock response with empty content -> no tool_use block error."""
    client = MagicMock()
    client.messages.create.return_value = SimpleNamespace(content=[])
    ext = LLMExtractor(client=client, model="test-model")
    result = ext.extract("Some text", "utility_bill", "electric")
    assert result.data is None
    assert any("No tool_use block" in e for e in result.errors)


def test_malformed_json_returns_error():
    """Mock response with bad input data that fails Pydantic validation."""
    bad_block = SimpleNamespace(
        type="tool_use",
        name="extract_utility_bill",
        input={"provider_name": "Test", "total_charge": "not_a_number"},
    )
    client = MagicMock()
    client.messages.create.return_value = SimpleNamespace(content=[bad_block])
    ext = LLMExtractor(client=client, model="test-model")
    result = ext.extract("Some text", "utility_bill", "electric")
    assert any("Schema validation failed" in e or result.data is None for e in result.errors)


def test_rate_limit_error_reraised():
    """RateLimitError should propagate, not be caught."""
    import anthropic
    client = MagicMock()
    client.messages.create.side_effect = anthropic.RateLimitError(
        message="rate limited",
        response=MagicMock(status_code=429, headers={}),
        body=None,
    )
    ext = LLMExtractor(client=client, model="test-model")
    with pytest.raises(anthropic.RateLimitError):
        ext.extract("Some text", "utility_bill", "electric")


def test_api_error_returns_result_with_error():
    """APIError should be caught and returned as an ExtractionResult with errors."""
    import anthropic
    client = MagicMock()
    client.messages.create.side_effect = anthropic.APIError(
        message="server error",
        request=MagicMock(),
        body=None,
    )
    ext = LLMExtractor(client=client, model="test-model")
    result = ext.extract("Some text", "utility_bill", "electric")
    assert result.confidence_score == 0.0
    assert any("API error" in e for e in result.errors)


# ── Behavioral checks ─────────────────────────────────────────

def test_confidence_scoring_applied(extractor):
    result = extractor.extract("Electric bill text...", "utility_bill", "electric")
    assert result.confidence_score is not None
    assert isinstance(result.confidence_score, float)
    assert result.confidence_score > 0.0


def test_correct_tool_name_used(mock_client, extractor):
    extractor.extract("Card data...", "card_system", "")
    assert len(mock_client.calls) == 1
    call = mock_client.calls[0]
    tools = call["tools"]
    assert tools[0]["name"] == "extract_card_system"
    assert call["tool_choice"]["name"] == "extract_card_system"


def test_system_prompt_from_module(mock_client, extractor):
    extractor.extract("Electric bill...", "utility_bill", "electric")
    call = mock_client.calls[0]
    assert call["system"] == utility_bill.SYSTEM
