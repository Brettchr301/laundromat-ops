"""Tests for SMTP email sender with mocked SMTP connection."""
import pytest
from unittest.mock import patch, MagicMock, call

from app.reporting.email_sender import send_digest_email, send_alert_email


@pytest.fixture
def mock_smtp():
    """Patch _connect to return a mock SMTP server."""
    server = MagicMock()
    with patch("app.reporting.email_sender._connect", return_value=server), \
         patch("app.reporting.email_sender.get_settings") as mock_settings:
        mock_settings.return_value.smtp_from_name = "LaundroMatOps"
        mock_settings.return_value.smtp_from_email = "noreply@laundromatops.com"
        yield server


# ── send_digest_email tests ────────────────────────────────────

def test_send_digest_email_success(mock_smtp):
    result = send_digest_email("user@example.com", "Weekly Digest", "<h1>Digest</h1>")
    assert result is True
    mock_smtp.sendmail.assert_called_once()
    mock_smtp.quit.assert_called_once()


def test_send_digest_email_correct_headers(mock_smtp):
    send_digest_email("user@example.com", "Weekly Digest", "<h1>Digest</h1>")
    args = mock_smtp.sendmail.call_args
    from_addr = args[0][0]
    to_addrs = args[0][1]
    msg_str = args[0][2]
    assert from_addr == "noreply@laundromatops.com"
    assert to_addrs == ["user@example.com"]
    assert "Subject: Weekly Digest" in msg_str
    assert "To: user@example.com" in msg_str
    assert "LaundroMatOps" in msg_str


def test_send_digest_email_html_in_body(mock_smtp):
    html = "<h1>March 2026 Digest</h1><p>Revenue: $12,250</p>"
    send_digest_email("user@example.com", "Digest", html)
    msg_str = mock_smtp.sendmail.call_args[0][2]
    assert "March 2026 Digest" in msg_str
    assert "$12,250" in msg_str


def test_send_digest_email_smtp_failure_returns_false():
    with patch("app.reporting.email_sender._connect", side_effect=Exception("SMTP down")), \
         patch("app.reporting.email_sender.get_settings") as mock_settings:
        mock_settings.return_value.smtp_from_name = "LaundroMatOps"
        mock_settings.return_value.smtp_from_email = "noreply@laundromatops.com"
        result = send_digest_email("user@example.com", "Digest", "<p>test</p>")
        assert result is False


# ── send_alert_email tests ─────────────────────────────────────

def test_send_alert_email_success(mock_smtp):
    anomalies = [{"rule_name": "cycle_variance", "severity": "alert", "explanation": "20% drop"}]
    result = send_alert_email("owner@example.com", "Spin City Laundry", anomalies)
    assert result is True
    mock_smtp.sendmail.assert_called_once()
    mock_smtp.quit.assert_called_once()


def test_send_alert_email_contains_location_name(mock_smtp):
    anomalies = [{"rule_name": "test", "severity": "warning", "explanation": "test"}]
    send_alert_email("owner@example.com", "Spin City Laundry", anomalies)
    msg_str = mock_smtp.sendmail.call_args[0][2]
    assert "Spin City Laundry" in msg_str
    assert "[ALERT]" in msg_str


def test_send_alert_email_contains_anomaly_data(mock_smtp):
    anomalies = [
        {"rule_name": "cycle_variance", "severity": "alert", "explanation": "Cycles dropped 20%"},
        {"rule_name": "revenue_gap", "severity": "critical", "explanation": "Revenue mismatch"},
    ]
    send_alert_email("owner@example.com", "Test Location", anomalies)
    msg_str = mock_smtp.sendmail.call_args[0][2]
    assert "cycle_variance" in msg_str
    assert "Cycles dropped 20%" in msg_str
    assert "revenue_gap" in msg_str
    assert "Revenue mismatch" in msg_str


def test_smtp_connection_error_returns_false():
    with patch("app.reporting.email_sender._connect", side_effect=ConnectionRefusedError("refused")), \
         patch("app.reporting.email_sender.get_settings") as mock_settings:
        mock_settings.return_value.smtp_from_name = "LaundroMatOps"
        mock_settings.return_value.smtp_from_email = "noreply@laundromatops.com"
        anomalies = [{"rule_name": "test", "severity": "warning", "explanation": "test"}]
        result = send_alert_email("owner@example.com", "Test", anomalies)
        assert result is False
