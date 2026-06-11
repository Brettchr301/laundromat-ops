"""Tests for API authentication logic in app/api/deps.py."""
import pytest
from unittest.mock import patch, AsyncMock, MagicMock
from uuid import uuid4

from fastapi import HTTPException


# Helper to run the async get_current_customer directly
async def _call_get_current_customer(api_key, mock_db, debug=True, secret_key="test-secret"):
    """Call the auth function with mocked settings and db."""
    mock_settings = MagicMock()
    mock_settings.debug = debug
    mock_settings.secret_key = secret_key

    with patch("app.api.deps.get_settings", return_value=mock_settings):
        from app.api.deps import get_current_customer
        return await get_current_customer(api_key=api_key, db=mock_db)


def _make_mock_db(customer=None):
    """Create a mock async db session that returns the given customer."""
    mock_result = MagicMock()
    mock_scalars = MagicMock()
    mock_scalars.first.return_value = customer
    mock_result.scalars.return_value = mock_scalars

    mock_db = AsyncMock()
    mock_db.execute.return_value = mock_result
    return mock_db


@pytest.mark.asyncio
async def test_missing_api_key_raises_401():
    mock_db = _make_mock_db()
    with pytest.raises(HTTPException) as exc_info:
        await _call_get_current_customer(api_key=None, mock_db=mock_db)
    assert exc_info.value.status_code == 401
    assert "Missing" in exc_info.value.detail


@pytest.mark.asyncio
async def test_invalid_api_key_raises_401():
    mock_db = _make_mock_db(customer=None)
    with pytest.raises(HTTPException) as exc_info:
        await _call_get_current_customer(api_key="bogus-key-123", mock_db=mock_db)
    assert exc_info.value.status_code == 401
    assert "Invalid" in exc_info.value.detail


@pytest.mark.asyncio
async def test_debug_mode_secret_key_returns_customer():
    fake_customer = MagicMock()
    fake_customer.name = "Test Owner"
    mock_db = _make_mock_db(customer=fake_customer)

    result = await _call_get_current_customer(
        api_key="test-secret", mock_db=mock_db, debug=True, secret_key="test-secret"
    )
    assert result is fake_customer


@pytest.mark.asyncio
async def test_valid_lmo_key_returns_customer():
    cust_uuid = str(uuid4())
    fake_customer = MagicMock()
    fake_customer.uuid = cust_uuid
    mock_db = _make_mock_db(customer=fake_customer)

    result = await _call_get_current_customer(
        api_key=f"lmo_{cust_uuid}", mock_db=mock_db
    )
    assert result is fake_customer


@pytest.mark.asyncio
async def test_inactive_customer_raises_401():
    """An lmo_ key that matches no active customer should 401."""
    mock_db = _make_mock_db(customer=None)  # DB returns no match
    with pytest.raises(HTTPException) as exc_info:
        await _call_get_current_customer(
            api_key=f"lmo_{uuid4()}", mock_db=mock_db
        )
    assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_malformed_key_raises_401():
    """Keys that don't start with lmo_ and aren't the debug key should 401."""
    mock_db = _make_mock_db(customer=None)
    for bad_key in ["", "xyz_123", "LMO_uppercase", "lmo", "api_key_here"]:
        with pytest.raises(HTTPException) as exc_info:
            await _call_get_current_customer(api_key=bad_key, mock_db=mock_db)
        assert exc_info.value.status_code == 401
