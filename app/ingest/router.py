"""Domain-based routing: map sender domain to document type/subtype."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DataSource, SourceType

# Hardcoded domain rules: domain -> {"type": ..., "subtype": ...}
DOMAIN_RULES: dict[str, dict[str, str]] = {
    # Utilities - Electric
    "peco.com": {"type": "utility_bill", "subtype": "electric"},
    "coned.com": {"type": "utility_bill", "subtype": "electric"},
    "pseg.com": {"type": "utility_bill", "subtype": "electric"},
    # Utilities - Gas
    "pgw.com": {"type": "utility_bill", "subtype": "gas"},
    # Utilities - Water
    "phila.gov": {"type": "utility_bill", "subtype": "water"},
    "aquaamerica.com": {"type": "utility_bill", "subtype": "water"},
    # Banks
    "chase.com": {"type": "bank_statement", "subtype": "checking"},
    "bankofamerica.com": {"type": "bank_statement", "subtype": "checking"},
    "wellsfargo.com": {"type": "bank_statement", "subtype": "checking"},
    "tdbank.com": {"type": "bank_statement", "subtype": "checking"},
    "pnc.com": {"type": "bank_statement", "subtype": "checking"},
    # Card systems
    "fascard.com": {"type": "card_system", "subtype": "fascard"},
    "cscsw.com": {"type": "card_system", "subtype": "csc"},
    "setomaticpay.com": {"type": "card_system", "subtype": "setomatic"},
    # Payroll
    "gusto.com": {"type": "payroll", "subtype": "gusto"},
    "adp.com": {"type": "payroll", "subtype": "adp"},
    "paychex.com": {"type": "payroll", "subtype": "paychex"},
    "quickbooks.intuit.com": {"type": "payroll", "subtype": "quickbooks"},
}

# Map source_type enum to document type string
SOURCE_TYPE_MAP: dict[SourceType, str] = {
    SourceType.utility_water: "utility_bill",
    SourceType.utility_gas: "utility_bill",
    SourceType.utility_electric: "utility_bill",
    SourceType.card_system: "card_system",
    SourceType.bank_deposit: "bank_statement",
    SourceType.payroll: "payroll",
}


def classify_domain(domain: str) -> dict[str, str]:
    """Classify a domain using hardcoded rules only (no DB). Useful for testing and quick lookups."""
    domain = domain.lower().strip()
    if domain in DOMAIN_RULES:
        return DOMAIN_RULES[domain]
    parts = domain.split(".")
    if len(parts) > 2:
        parent = ".".join(parts[-2:])
        if parent in DOMAIN_RULES:
            return DOMAIN_RULES[parent]
    return {"type": "unknown", "subtype": None}


async def resolve_domain(domain: str, db: AsyncSession) -> dict[str, str]:
    """Resolve a sender domain to a document type/subtype.

    Checks the data_source table first for DB overrides, then falls back to
    the hardcoded DOMAIN_RULES dict.
    """
    # Check DB overrides: data_source rows with provider_name matching domain
    stmt = select(DataSource).where(
        DataSource.config_json["sender_domain"].astext == domain,
        DataSource.is_active.is_(True),
    )
    result = await db.execute(stmt)
    ds = result.scalar_one_or_none()
    if ds:
        doc_type = SOURCE_TYPE_MAP.get(ds.source_type, ds.source_type.value)
        subtype = ds.config_json.get("subtype") if isinstance(ds.config_json, dict) else None
        return {"type": doc_type, "subtype": subtype}

    # Fall back to hardcoded rules
    if domain in DOMAIN_RULES:
        return DOMAIN_RULES[domain]

    # Check parent domain (e.g., mail.peco.com -> peco.com)
    parts = domain.split(".")
    if len(parts) > 2:
        parent = ".".join(parts[-2:])
        if parent in DOMAIN_RULES:
            return DOMAIN_RULES[parent]

    return {"type": "unknown", "subtype": None}
