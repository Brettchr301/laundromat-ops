"""Template-based CSV extraction for card systems and payroll."""

import io
import logging
from datetime import date

import pandas as pd

from app.extract.base import BaseExtractor
from app.extract.schemas import (
    ExtractionResult,
    CardSystemExtraction,
    PayrollExtraction,
)
from app.extract.confidence import score_extraction

logger = logging.getLogger(__name__)

# Column mapping templates per vendor
CSV_TEMPLATES: dict[str, dict] = {
    # Card systems
    "fascard": {
        "type": "card_system",
        "columns": {
            "total_cycles": ["Cycles", "Total Cycles", "Vend Count"],
            "gross_revenue": ["Gross Revenue", "Total Revenue", "Gross"],
            "net_revenue": ["Net Revenue", "Net", "Net Amount"],
            "processing_fees": ["Fees", "Processing Fees", "Service Fee"],
        },
        "date_columns": {
            "period_start": ["Start Date", "Period Start", "From"],
            "period_end": ["End Date", "Period End", "To"],
        },
        "provider_name": "FasCard",
    },
    "csc": {
        "type": "card_system",
        "columns": {
            "total_cycles": ["Cycles", "Number of Cycles", "Vends"],
            "gross_revenue": ["Gross", "Gross Revenue", "Total Collected"],
            "net_revenue": ["Net", "Net Revenue", "Net Collected"],
            "processing_fees": ["Fees", "Commission", "Service Charge"],
        },
        "date_columns": {
            "period_start": ["Start Date", "Begin Date", "From Date"],
            "period_end": ["End Date", "Thru Date", "To Date"],
        },
        "provider_name": "CSC ServiceWorks",
    },
    "setomatic": {
        "type": "card_system",
        "columns": {
            "total_cycles": ["Total Vends", "Cycles", "Vend Count"],
            "gross_revenue": ["Gross", "Total Revenue"],
            "net_revenue": ["Net", "Net Revenue"],
            "processing_fees": ["Fees", "Processing Fee"],
        },
        "date_columns": {
            "period_start": ["Start", "Period Start"],
            "period_end": ["End", "Period End"],
        },
        "provider_name": "Setomatic",
    },
    # Payroll
    "gusto": {
        "type": "payroll",
        "columns": {
            "total_hours": ["Total Hours", "Hours Worked", "Regular Hours"],
            "gross_pay": ["Gross Pay", "Total Gross", "Gross Earnings"],
            "net_pay": ["Net Pay", "Total Net", "Net Earnings"],
        },
        "date_columns": {
            "period_start": ["Period Start", "Pay Period Start", "Start Date"],
            "period_end": ["Period End", "Pay Period End", "End Date"],
        },
        "provider_name": "Gusto",
    },
    "adp": {
        "type": "payroll",
        "columns": {
            "total_hours": ["Total Hours", "Hours"],
            "gross_pay": ["Gross", "Gross Pay"],
            "net_pay": ["Net", "Net Pay"],
        },
        "date_columns": {
            "period_start": ["Check Date From", "Period Start"],
            "period_end": ["Check Date To", "Period End"],
        },
        "provider_name": "ADP",
    },
}


def _find_column(df: pd.DataFrame, candidates: list[str]) -> str | None:
    """Find the first matching column name from candidates (case-insensitive)."""
    df_cols_lower = {c.lower().strip(): c for c in df.columns}
    for candidate in candidates:
        if candidate.lower().strip() in df_cols_lower:
            return df_cols_lower[candidate.lower().strip()]
    return None


def _safe_sum(series: pd.Series) -> float | None:
    numeric = pd.to_numeric(series, errors="coerce")
    total = numeric.sum()
    return float(total) if pd.notna(total) else None


def _parse_date(df: pd.DataFrame, candidates: list[str]) -> date | None:
    col = _find_column(df, candidates)
    if col is None:
        return None
    val = df[col].dropna().iloc[0] if not df[col].dropna().empty else None
    if val is None:
        return None
    try:
        return pd.Timestamp(val).date()
    except Exception:
        return None


class CSVExtractor(BaseExtractor):
    """Extract structured data from CSV files using column mapping templates."""

    def extract(
        self, document_text: str, document_type: str, subtype: str
    ) -> ExtractionResult:
        template_key = subtype.lower() if subtype else ""
        template = CSV_TEMPLATES.get(template_key)

        if not template:
            return ExtractionResult(
                document_type=document_type,
                extraction_method="csv_template",
                errors=[f"No CSV template for subtype: {subtype}"],
                confidence_score=0.0,
            )

        errors = []
        try:
            df = pd.read_csv(io.StringIO(document_text))
        except Exception as e:
            return ExtractionResult(
                document_type=document_type,
                extraction_method="csv_template",
                errors=[f"Failed to parse CSV: {e}"],
                confidence_score=0.0,
            )

        if df.empty:
            return ExtractionResult(
                document_type=document_type,
                extraction_method="csv_template",
                errors=["CSV is empty"],
                confidence_score=0.0,
            )

        # Extract dates
        period_start = _parse_date(df, template["date_columns"].get("period_start", []))
        period_end = _parse_date(df, template["date_columns"].get("period_end", []))
        if not period_start:
            errors.append("Could not find period_start in CSV")
        if not period_end:
            errors.append("Could not find period_end in CSV")

        # Build extraction data based on type
        data = None
        if template["type"] == "card_system":
            cols = template["columns"]
            tc_col = _find_column(df, cols.get("total_cycles", []))
            gr_col = _find_column(df, cols.get("gross_revenue", []))
            nr_col = _find_column(df, cols.get("net_revenue", []))
            pf_col = _find_column(df, cols.get("processing_fees", []))

            data = CardSystemExtraction(
                provider_name=template["provider_name"],
                period_start=period_start or date.today(),
                period_end=period_end or date.today(),
                total_cycles=int(_safe_sum(df[tc_col]) or 0) if tc_col else None,
                gross_revenue=_safe_sum(df[gr_col]) if gr_col else None,
                net_revenue=_safe_sum(df[nr_col]) if nr_col else None,
                processing_fees=_safe_sum(df[pf_col]) if pf_col else None,
            )

        elif template["type"] == "payroll":
            cols = template["columns"]
            th_col = _find_column(df, cols.get("total_hours", []))
            gp_col = _find_column(df, cols.get("gross_pay", []))
            np_col = _find_column(df, cols.get("net_pay", []))

            data = PayrollExtraction(
                provider_name=template["provider_name"],
                period_start=period_start or date.today(),
                period_end=period_end or date.today(),
                total_hours=_safe_sum(df[th_col]) if th_col else None,
                gross_pay=_safe_sum(df[gp_col]) if gp_col else None,
                net_pay=_safe_sum(df[np_col]) if np_col else None,
                employee_count=len(df) if th_col else None,
            )

        result = ExtractionResult(
            document_type=document_type,
            data=data,
            extraction_method="csv_template",
            errors=errors,
        )
        result.confidence_score = score_extraction(result)
        return result
