"""Tests for individual reconciliation rules.

These tests require PostgreSQL (array_agg, JSONB, enums).
Run with: pytest tests/test_rules.py (with docker-compose postgres running)
"""
import pytest
from datetime import date
from app.db.models import NormalizedReading, SourceType, MetricType, Granularity
from app.recon.thresholds import load_location_config

pytestmark = pytest.mark.skipif(
    "sqlite" in __import__("os").environ.get("DATABASE_URL_SYNC", "sqlite"),
    reason="Requires PostgreSQL (array_agg)",
)


def _add_reading(db, location_id, source, metric, value, p_start=date(2026, 3, 1), p_end=date(2026, 3, 31)):
    r = NormalizedReading(
        location_id=location_id,
        source_type=source,
        metric=metric,
        value=value,
        period_start=p_start,
        period_end=p_end,
        granularity=Granularity.monthly,
        confidence_score=1.0,
    )
    db.add(r)
    db.flush()
    return r


class TestUtilityVsCard:
    def test_no_variance(self, db, demo_location, demo_config):
        """When card cycles match implied cycles, no anomaly."""
        from app.recon.rules.utility_vs_card import UtilityVsCardCycles

        # 18500 gallons / 18.5 gal/cycle = 1000 implied, 1000 actual
        _add_reading(db, demo_location.id, SourceType.utility_water, MetricType.water_gallons, 18500.0)
        _add_reading(db, demo_location.id, SourceType.card_system, MetricType.card_cycles, 1000.0)

        config = load_location_config(db, demo_location.id, date(2026, 3, 1))
        rule = UtilityVsCardCycles()
        result = rule.execute(db, demo_location.id, date(2026, 3, 1), date(2026, 3, 31), config)

        assert result is not None
        assert result.is_anomaly is False
        assert abs(result.variance_pct) < 5

    def test_significant_shrinkage(self, db, demo_location, demo_config):
        """When card cycles are 30% below implied, should flag alert."""
        from app.recon.rules.utility_vs_card import UtilityVsCardCycles

        # 18500 gallons / 18.5 = 1000 implied, only 700 actual = -30%
        _add_reading(db, demo_location.id, SourceType.utility_water, MetricType.water_gallons, 18500.0)
        _add_reading(db, demo_location.id, SourceType.card_system, MetricType.card_cycles, 700.0)

        config = load_location_config(db, demo_location.id, date(2026, 3, 1))
        rule = UtilityVsCardCycles()
        result = rule.execute(db, demo_location.id, date(2026, 3, 1), date(2026, 3, 31), config)

        assert result is not None
        assert result.is_anomaly is True
        assert result.severity in ("alert", "critical")

    def test_missing_water_data(self, db, demo_location, demo_config):
        """When no water data exists, rule returns None."""
        from app.recon.rules.utility_vs_card import UtilityVsCardCycles

        _add_reading(db, demo_location.id, SourceType.card_system, MetricType.card_cycles, 1000.0)

        config = load_location_config(db, demo_location.id, date(2026, 3, 1))
        rule = UtilityVsCardCycles()
        result = rule.execute(db, demo_location.id, date(2026, 3, 1), date(2026, 3, 31), config)

        assert result is None


class TestCardVsBank:
    def test_deposits_match_revenue(self, db, demo_location, demo_config):
        """When bank deposits match expected (revenue - fees), no anomaly."""
        from app.recon.rules.card_vs_bank import CardVsBankRevenue

        _add_reading(db, demo_location.id, SourceType.card_system, MetricType.card_revenue, 10000.0)
        _add_reading(db, demo_location.id, SourceType.bank_deposit, MetricType.bank_deposit_total, 9500.0)  # 10000 * 0.95

        config = load_location_config(db, demo_location.id, date(2026, 3, 1))
        rule = CardVsBankRevenue()
        result = rule.execute(db, demo_location.id, date(2026, 3, 1), date(2026, 3, 31), config)

        assert result is not None
        assert result.is_anomaly is False

    def test_deposits_significantly_low(self, db, demo_location, demo_config):
        """When deposits are 20%+ below expected, flag critical."""
        from app.recon.rules.card_vs_bank import CardVsBankRevenue

        _add_reading(db, demo_location.id, SourceType.card_system, MetricType.card_revenue, 10000.0)
        _add_reading(db, demo_location.id, SourceType.bank_deposit, MetricType.bank_deposit_total, 7000.0)  # way too low

        config = load_location_config(db, demo_location.id, date(2026, 3, 1))
        rule = CardVsBankRevenue()
        result = rule.execute(db, demo_location.id, date(2026, 3, 1), date(2026, 3, 31), config)

        assert result is not None
        assert result.is_anomaly is True


class TestThresholds:
    def test_load_config(self, db, demo_location, demo_config):
        config = load_location_config(db, demo_location.id, date(2026, 3, 1))
        assert "avg_gallons_per_cycle" in config
        assert config["avg_gallons_per_cycle"]["default"] == 18.5

    def test_config_returns_empty_for_unknown_location(self, db):
        config = load_location_config(db, 99999, date(2026, 3, 1))
        assert config == {}
