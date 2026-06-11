"""Prompt templates for bank statement extraction."""

SYSTEM = """You are a document extraction assistant for a laundromat operations platform.
Extract structured data from bank statements. Focus on deposits — these represent
laundromat revenue. Return ONLY the requested fields — no commentary."""


def build_prompt(document_text: str, subtype: str) -> str:
    return f"""Extract the following fields from this bank statement:

- bank_name: Name of the bank
- account_last4: Last 4 digits of account number
- period_start: Statement period start date (YYYY-MM-DD)
- period_end: Statement period end date (YYYY-MM-DD)
- beginning_balance: Balance at start of period (numeric, USD)
- ending_balance: Balance at end of period (numeric, USD)
- total_deposits: Sum of all deposits in the period (numeric, USD)
- deposit_count: Number of deposits
- deposits: List of individual deposits, each with: date (YYYY-MM-DD), description, amount (USD)

Document text:
---
{document_text}
---"""
