"""Prompt templates for utility bill extraction."""

SYSTEM = """You are a document extraction assistant for a laundromat operations platform.
Extract structured data from utility bills (electric, gas, water, sewer).
Return ONLY the requested fields — no commentary."""


def build_prompt(document_text: str, subtype: str) -> str:
    return f"""Extract the following fields from this {subtype} utility bill:

- provider_name: Name of the utility company
- account_number: Account or customer number
- period_start: Billing period start date (YYYY-MM-DD)
- period_end: Billing period end date (YYYY-MM-DD)
- utility_type: One of: electric, gas, water, sewer
- usage_amount: Total usage for the period (numeric)
- usage_unit: Unit of measurement (kWh, therms, gallons, ccf)
- total_charge: Total charges for the period (numeric, USD)
- amount_due: Amount due / balance due (numeric, USD)

Document text:
---
{document_text}
---"""
