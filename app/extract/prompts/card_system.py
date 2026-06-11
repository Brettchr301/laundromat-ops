"""Prompt templates for card system report extraction."""

SYSTEM = """You are a document extraction assistant for a laundromat operations platform.
Extract structured data from card system reports (FasCard, CSC ServiceWorks, Setomatic).
These track coin/card payment cycles on washers and dryers.
Return ONLY the requested fields — no commentary."""


def build_prompt(document_text: str, subtype: str) -> str:
    return f"""Extract the following fields from this {subtype} card system report:

- provider_name: Name of the card system provider
- period_start: Report period start date (YYYY-MM-DD)
- period_end: Report period end date (YYYY-MM-DD)
- total_cycles: Total number of machine cycles/vends
- gross_revenue: Total gross revenue before fees (numeric, USD)
- net_revenue: Net revenue after fees (numeric, USD)
- processing_fees: Total processing/service fees (numeric, USD)

Document text:
---
{document_text}
---"""
