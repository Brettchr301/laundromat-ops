"""Tests for app.extract.csv_extractor — CSVExtractor with inline CSV data."""
import pytest
from datetime import date

from app.extract.csv_extractor import CSVExtractor
from app.extract.schemas import ExtractionResult, CardSystemExtraction, PayrollExtraction


@pytest.fixture
def extractor():
    return CSVExtractor()


def _fascard_csv(cycles=100, gross=350.0, net=332.50, fees=17.50,
                 start="2026-03-01", end="2026-03-31"):
    return (
        f"Start Date,End Date,Cycles,Gross Revenue,Net Revenue,Processing Fees\n"
        f"{start},{end},{cycles},{gross},{net},{fees}\n"
    )


def _csc_csv(cycles=200, gross=700.0, net=665.0, fees=35.0):
    return (
        f"Start Date,End Date,Cycles,Gross Revenue,Net Revenue,Commission\n"
        f"2026-03-01,2026-03-31,{cycles},{gross},{net},{fees}\n"
    )


def _gusto_csv(hours=80, gross_pay=2000.0, net_pay=1600.0):
    return (
        f"Period Start,Period End,Total Hours,Gross Pay,Net Pay\n"
        f"2026-03-01,2026-03-15,{hours},{gross_pay},{net_pay}\n"
    )


def _adp_csv(hours=160, gross_pay=4000.0, net_pay=3200.0):
    return (
        f"Check Date From,Check Date To,Total Hours,Gross Pay,Net Pay\n"
        f"2026-03-01,2026-03-15,{hours},{gross_pay},{net_pay}\n"
    )


def _setomatic_csv(cycles=150, gross=525.0, net=498.75, fees=26.25):
    return (
        f"Start,End,Total Vends,Gross,Net,Fees\n"
        f"2026-03-01,2026-03-31,{cycles},{gross},{net},{fees}\n"
    )


class TestFasCard:
    def test_valid_csv(self, extractor):
        result = extractor.extract(_fascard_csv(), "card_system", "fascard")
        assert isinstance(result, ExtractionResult)
        assert isinstance(result.data, CardSystemExtraction)
        assert result.data.provider_name == "FasCard"
        assert result.data.total_cycles == 100
        assert result.data.gross_revenue == 350.0


class TestCSC:
    def test_valid_csv(self, extractor):
        result = extractor.extract(_csc_csv(), "card_system", "csc")
        assert isinstance(result.data, CardSystemExtraction)
        assert result.data.provider_name == "CSC ServiceWorks"
        assert result.data.total_cycles == 200


class TestSetomatic:
    def test_valid_csv(self, extractor):
        result = extractor.extract(_setomatic_csv(), "card_system", "setomatic")
        assert isinstance(result.data, CardSystemExtraction)
        assert result.data.provider_name == "Setomatic"
        assert result.data.total_cycles == 150


class TestGustoPayroll:
    def test_valid_csv(self, extractor):
        result = extractor.extract(_gusto_csv(), "card_system", "gusto")
        # Note: doc_type is "card_system" but template type is "payroll" — the
        # extractor uses the template's type field to decide the schema
        assert isinstance(result.data, PayrollExtraction)
        assert result.data.provider_name == "Gusto"
        assert result.data.gross_pay == 2000.0


class TestADPPayroll:
    def test_valid_csv(self, extractor):
        result = extractor.extract(_adp_csv(), "payroll", "adp")
        assert isinstance(result.data, PayrollExtraction)
        assert result.data.provider_name == "ADP"
        assert result.data.total_hours == 160.0


class TestEdgeCases:
    def test_missing_columns_low_confidence(self, extractor):
        csv = "Unrelated,Columns\n1,2\n"
        result = extractor.extract(csv, "card_system", "fascard")
        assert result.confidence_score < 0.8

    def test_empty_csv_returns_errors(self, extractor):
        result = extractor.extract("", "card_system", "fascard")
        assert result.errors
        assert result.confidence_score == 0.0

    def test_malformed_numeric_data(self, extractor):
        csv = "Start Date,End Date,Cycles,Gross Revenue,Net Revenue,Processing Fees\n2026-03-01,2026-03-31,abc,xyz,foo,bar\n"
        result = extractor.extract(csv, "card_system", "fascard")
        assert isinstance(result, ExtractionResult)

    def test_date_parsing_mm_dd_yyyy(self, extractor):
        csv = "Start Date,End Date,Cycles,Gross Revenue,Net Revenue,Processing Fees\n03/01/2026,03/31/2026,50,175.0,166.25,8.75\n"
        result = extractor.extract(csv, "card_system", "fascard")
        assert result.data is not None
        assert result.data.period_start == date(2026, 3, 1)

    def test_date_parsing_yyyy_mm_dd(self, extractor):
        result = extractor.extract(_fascard_csv(), "card_system", "fascard")
        assert result.data.period_start == date(2026, 3, 1)

    def test_extra_columns_ignored(self, extractor):
        csv = "Start Date,End Date,Cycles,Gross Revenue,Net Revenue,Processing Fees,Extra Col\n2026-03-01,2026-03-31,50,175.0,166.25,8.75,ignored\n"
        result = extractor.extract(csv, "card_system", "fascard")
        assert result.data is not None
        assert result.data.total_cycles == 50

    def test_case_insensitive_column_matching(self, extractor):
        csv = "start date,end date,cycles,gross revenue,net revenue,processing fees\n2026-03-01,2026-03-31,75,262.5,249.38,13.12\n"
        result = extractor.extract(csv, "card_system", "fascard")
        assert result.data is not None
        assert result.data.total_cycles == 75

    def test_csv_with_many_rows_aggregation(self, extractor):
        rows = "Start Date,End Date,Cycles,Gross Revenue,Net Revenue,Processing Fees\n"
        for i in range(5):
            rows += f"2026-03-01,2026-03-31,10,35.0,33.25,1.75\n"
        result = extractor.extract(rows, "card_system", "fascard")
        assert result.data.total_cycles == 50
        assert result.data.gross_revenue == 175.0

    def test_unknown_vendor_uses_default_template(self, extractor):
        result = extractor.extract("a,b\n1,2\n", "card_system", "unknown_vendor")
        assert result.errors
        assert result.confidence_score == 0.0

    def test_zero_revenue_handled(self, extractor):
        csv = _fascard_csv(cycles=0, gross=0.0, net=0.0, fees=0.0)
        result = extractor.extract(csv, "card_system", "fascard")
        assert result.data is not None
        assert result.data.total_cycles == 0
