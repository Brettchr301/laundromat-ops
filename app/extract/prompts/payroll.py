"""Prompt templates for payroll report extraction."""

SYSTEM = """You are a document extraction assistant for a laundromat operations platform.
Extract structured data from payroll reports (Gusto, ADP, Paychex, QuickBooks).
Return ONLY the requested fields — no commentary."""


def build_prompt(document_text: str, subtype: str) -> str:
    return f"""Extract the following fields from this payroll report:

- provider_name: Name of the payroll provider
- period_start: Pay period start date (YYYY-MM-DD)
- period_end: Pay period end date (YYYY-MM-DD)
- total_hours: Total hours worked across all employees (numeric)
- gross_pay: Total gross pay (numeric, USD)
- net_pay: Total net pay (numeric, USD)
- employee_count: Number of employees paid

Document text:
---
{document_text}
---"""
