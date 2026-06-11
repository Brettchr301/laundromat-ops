from __future__ import annotations

from datetime import date

from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.db.models import LocationConfig


def load_location_config(
    db: Session, location_id: int, period_start: date
) -> dict[str, object]:
    """Load all temporally-valid config entries for a location.

    Returns a flat dict of config_key -> config_value (the JSONB payload).
    If multiple rows share the same key, the one with the latest
    effective_from wins.
    """
    stmt = (
        select(LocationConfig)
        .where(
            and_(
                LocationConfig.location_id == location_id,
                LocationConfig.effective_from <= period_start,
                (LocationConfig.effective_to.is_(None))
                | (LocationConfig.effective_to >= period_start),
            )
        )
        .order_by(LocationConfig.effective_from.asc())
    )
    rows = db.execute(stmt).scalars().all()

    config: dict[str, object] = {}
    for row in rows:
        # Later effective_from overwrites earlier for the same key
        config[row.config_key] = row.config_value
    return config


def get_config_value(
    config: dict, key: str, default: object = None
) -> object:
    """Get a specific config value with fallback.

    If the stored value is a dict with a 'value' key, unwrap it.
    """
    raw = config.get(key, default)
    if isinstance(raw, dict) and "value" in raw:
        return raw["value"]
    return raw
