"""Tests for the reconciliation base rule helpers (pure Python, no DB)."""
from app.recon.base import ReconciliationRule, RuleResult


class DummyRule(ReconciliationRule):
    @property
    def name(self) -> str:
        return "dummy"

    def execute(self, db, location_id, period_start, period_end, config):
        return None


def test_get_threshold_with_float():
    rule = DummyRule()
    config = {"some_key": 42.5}
    assert rule._get_threshold(config, "some_key", 0.0) == 42.5


def test_get_threshold_with_dict_value():
    rule = DummyRule()
    config = {"some_key": {"value": 18.5}}
    assert rule._get_threshold(config, "some_key", 0.0) == 18.5


def test_get_threshold_missing_returns_default():
    rule = DummyRule()
    config = {}
    assert rule._get_threshold(config, "missing_key", 99.9) == 99.9


def test_classify_severity_info():
    rule = DummyRule()
    sev, anomaly = rule._classify_severity(5.0, {"warning": 15, "alert": 30, "critical": 50})
    assert sev == "info"
    assert anomaly is False


def test_classify_severity_warning():
    rule = DummyRule()
    sev, anomaly = rule._classify_severity(20.0, {"warning": 15, "alert": 30, "critical": 50})
    assert sev == "warning"
    assert anomaly is True


def test_classify_severity_alert():
    rule = DummyRule()
    sev, anomaly = rule._classify_severity(35.0, {"warning": 15, "alert": 30, "critical": 50})
    assert sev == "alert"
    assert anomaly is True


def test_classify_severity_critical():
    rule = DummyRule()
    sev, anomaly = rule._classify_severity(55.0, {"warning": 15, "alert": 30, "critical": 50})
    assert sev == "critical"
    assert anomaly is True


def test_classify_severity_uses_absolute_value():
    """Negative variance percentages should be compared by absolute value."""
    rule = DummyRule()
    sev, anomaly = rule._classify_severity(-25.0, {"warning": 15, "alert": 30, "critical": 50})
    assert sev == "warning"
    assert anomaly is True


def test_rule_result_dataclass():
    result = RuleResult(
        rule_name="test_rule",
        expected_value=100.0,
        actual_value=85.0,
        variance=-15.0,
        variance_pct=-15.0,
        confidence_band_low=85.0,
        confidence_band_high=115.0,
        confidence_score=0.90,
        severity="warning",
        is_anomaly=True,
        contributing_reading_ids=[1, 2, 3],
        drill_down={"detail": "test"},
        explanation="Test explanation",
    )
    assert result.rule_name == "test_rule"
    assert result.variance == -15.0
    assert result.is_anomaly is True
