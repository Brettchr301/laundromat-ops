"""Tests for app.extract.prompts — prompt template modules."""
import pytest

from app.extract.prompts import utility_bill, bank_statement, card_system, payroll


class TestUtilityBillPrompts:
    def test_system_nonempty(self):
        assert isinstance(utility_bill.SYSTEM, str)
        assert len(utility_bill.SYSTEM) > 10

    def test_build_prompt_contains_text(self):
        result = utility_bill.build_prompt("INVOICE #12345", "electric")
        assert "INVOICE #12345" in result
        assert "electric" in result


class TestBankStatementPrompts:
    def test_system_nonempty(self):
        assert isinstance(bank_statement.SYSTEM, str)
        assert len(bank_statement.SYSTEM) > 10

    def test_build_prompt_contains_text(self):
        result = bank_statement.build_prompt("Statement period: March 2026", "checking")
        assert "Statement period: March 2026" in result


class TestCardSystemPrompts:
    def test_system_nonempty(self):
        assert isinstance(card_system.SYSTEM, str)
        assert len(card_system.SYSTEM) > 10

    def test_build_prompt_contains_text(self):
        result = card_system.build_prompt("FasCard Report Q1", "fascard")
        assert "FasCard Report Q1" in result
        assert "fascard" in result


class TestPayrollPrompts:
    def test_system_nonempty(self):
        assert isinstance(payroll.SYSTEM, str)
        assert len(payroll.SYSTEM) > 10

    def test_build_prompt_contains_text(self):
        result = payroll.build_prompt("Pay period ending 3/15", "gusto")
        assert "Pay period ending 3/15" in result
