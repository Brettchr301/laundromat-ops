"""Shared FastAPI dependencies — database sessions and auth."""
from fastapi import Depends, HTTPException, Security
from fastapi.security import APIKeyHeader
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.db.session import get_db
from app.db.models import Customer
from app.config import get_settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def get_session(db: AsyncSession = Depends(get_db)) -> AsyncSession:
    return db


async def get_current_customer(
    api_key: str | None = Security(api_key_header),
    db: AsyncSession = Depends(get_db),
) -> Customer:
    """Authenticate via API key. Each customer gets a unique key.

    For v1, also supports a master debug key from settings.
    """
    if not api_key:
        raise HTTPException(status_code=401, detail="Missing API key")

    settings = get_settings()

    # Master debug key (dev only)
    if settings.debug and api_key == settings.secret_key:
        result = await db.execute(select(Customer).where(Customer.is_active == True).limit(1))
        customer = result.scalars().first()
        if customer:
            return customer
        raise HTTPException(status_code=401, detail="No active customers")

    # Per-customer API key lookup (stored in customer table or a dedicated keys table)
    # For v1, we use a simple convention: key = "lmo_{customer_uuid}"
    if api_key.startswith("lmo_"):
        customer_uuid = api_key[4:]
        result = await db.execute(
            select(Customer).where(Customer.uuid == customer_uuid, Customer.is_active == True)
        )
        customer = result.scalars().first()
        if customer:
            return customer

    raise HTTPException(status_code=401, detail="Invalid API key")
