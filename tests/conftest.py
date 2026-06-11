"""Shared test fixtures."""
import os
import pytest
from datetime import date
from unittest.mock import patch, MagicMock

# Use SQLite for tests (before any app imports)
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///test.db"
os.environ["DATABASE_URL_SYNC"] = "sqlite:///test.db"
os.environ["DEBUG"] = "true"
os.environ["SECRET_KEY"] = "test-secret"
os.environ["ANTHROPIC_API_KEY"] = "test-key"
os.environ["MAILGUN_WEBHOOK_SIGNING_KEY"] = "test-signing-key"

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session

from app.db.models import (
    Base, Customer, Location, LocationConfig,
    NormalizedReading, SourceType, MetricType, Granularity,
)
from tests.factories import (
    make_customer, make_location, seed_standard_config, seed_full_month,
)

# Sync engine for tests (SQLite)
TEST_DB_URL = "sqlite:///test.db"
test_engine = create_engine(TEST_DB_URL, echo=False)
TestSession = sessionmaker(test_engine, class_=Session, expire_on_commit=False)


@pytest.fixture(scope="session", autouse=True)
def create_tables():
    """Create all tables once for the test session."""
    # Enable WAL mode for SQLite concurrent access
    @event.listens_for(test_engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)
    if os.path.exists("test.db"):
        os.remove("test.db")


@pytest.fixture
def db():
    """Provide a transactional test session that rolls back after each test."""
    session = TestSession()
    yield session
    session.rollback()
    session.close()


@pytest.fixture
def demo_customer(db: Session) -> Customer:
    return make_customer(db)


@pytest.fixture
def demo_location(db: Session, demo_customer: Customer) -> Location:
    return make_location(db, demo_customer)


@pytest.fixture
def demo_config(db: Session, demo_location: Location) -> list:
    return seed_standard_config(db, demo_location)


@pytest.fixture
def demo_readings(db: Session, demo_location: Location) -> list[NormalizedReading]:
    return seed_full_month(db, demo_location)


# ── Helpers for Postgres-only tests ────────────────────────────

def is_sqlite():
    return "sqlite" in os.environ.get("DATABASE_URL_SYNC", "sqlite")


requires_postgres = pytest.mark.skipif(
    is_sqlite(), reason="Requires PostgreSQL (array_agg, JSONB)"
)
