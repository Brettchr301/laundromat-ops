"""Tests for app.ingest.router — domain classification."""
import pytest
from app.ingest.router import classify_domain, DOMAIN_RULES


class TestClassifyDomain:
    """classify_domain() pure-logic tests."""

    @pytest.mark.parametrize("domain,expected_subtype", [
        ("peco.com", "electric"),
        ("pgw.com", "gas"),
        ("phila.gov", "water"),
        ("aquaamerica.com", "water"),
        ("coned.com", "electric"),
        ("pseg.com", "electric"),
    ])
    def test_all_utility_domains(self, domain, expected_subtype):
        result = classify_domain(domain)
        assert result["type"] == "utility_bill"
        assert result["subtype"] == expected_subtype

    @pytest.mark.parametrize("domain", [
        "chase.com", "bankofamerica.com", "wellsfargo.com", "tdbank.com", "pnc.com",
    ])
    def test_all_bank_domains(self, domain):
        result = classify_domain(domain)
        assert result["type"] == "bank_statement"
        assert result["subtype"] == "checking"

    @pytest.mark.parametrize("domain,expected_subtype", [
        ("fascard.com", "fascard"),
        ("cscsw.com", "csc"),
        ("setomaticpay.com", "setomatic"),
    ])
    def test_all_card_system_domains(self, domain, expected_subtype):
        result = classify_domain(domain)
        assert result["type"] == "card_system"
        assert result["subtype"] == expected_subtype

    @pytest.mark.parametrize("domain,expected_subtype", [
        ("gusto.com", "gusto"),
        ("adp.com", "adp"),
        ("paychex.com", "paychex"),
        ("quickbooks.intuit.com", "quickbooks"),
    ])
    def test_all_payroll_domains(self, domain, expected_subtype):
        result = classify_domain(domain)
        assert result["type"] == "payroll"
        assert result["subtype"] == expected_subtype

    def test_unknown_domain(self):
        result = classify_domain("random-site.org")
        assert result["type"] == "unknown"
        assert result["subtype"] is None

    def test_case_insensitive(self):
        result = classify_domain("PECO.COM")
        assert result["type"] == "utility_bill"
        assert result["subtype"] == "electric"

    def test_parent_domain_fallback(self):
        result = classify_domain("mail.peco.com")
        assert result["type"] == "utility_bill"
        assert result["subtype"] == "electric"

    def test_deep_subdomain(self):
        result = classify_domain("a.b.peco.com")
        assert result["type"] == "utility_bill"
        assert result["subtype"] == "electric"

    def test_empty_string(self):
        result = classify_domain("")
        assert result["type"] == "unknown"

    def test_domain_count_at_least_17(self):
        assert len(DOMAIN_RULES) >= 17

    def test_returns_type_and_subtype_keys(self):
        result = classify_domain("peco.com")
        assert "type" in result
        assert "subtype" in result

    @pytest.mark.parametrize("domain,expected_subtype", [
        ("peco.com", "electric"),
        ("pgw.com", "gas"),
        ("phila.gov", "water"),
        ("fascard.com", "fascard"),
        ("gusto.com", "gusto"),
    ])
    def test_subtype_values_correct(self, domain, expected_subtype):
        assert classify_domain(domain)["subtype"] == expected_subtype
