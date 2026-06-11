"""SMTP email sender for digest and alert emails."""

from __future__ import annotations

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from app.config import get_settings

logger = logging.getLogger(__name__)


def _connect() -> smtplib.SMTP:
    settings = get_settings()
    server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30)
    server.ehlo()
    server.starttls()
    server.ehlo()
    if settings.smtp_username:
        server.login(settings.smtp_username, settings.smtp_password)
    return server


def send_digest_email(to_email: str, subject: str, html_content: str) -> bool:
    """Send an HTML digest email.  Returns True on success, False on failure."""
    settings = get_settings()
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"{settings.smtp_from_name} <{settings.smtp_from_email}>"
    msg["To"] = to_email
    msg.attach(MIMEText("View this email in an HTML-capable client.", "plain"))
    msg.attach(MIMEText(html_content, "html"))

    try:
        server = _connect()
        server.sendmail(settings.smtp_from_email, [to_email], msg.as_string())
        server.quit()
        logger.info("Digest email sent to %s", to_email)
        return True
    except Exception:
        logger.exception("Failed to send digest email to %s", to_email)
        return False


def send_alert_email(to_email: str, location_name: str, anomalies: list[dict]) -> bool:
    """Send a high-severity anomaly alert email."""
    settings = get_settings()

    rows = ""
    for a in anomalies:
        rows += (
            f"<tr>"
            f"<td style='padding:6px 10px;border-bottom:1px solid #eee;'>{a.get('rule_name', '')}</td>"
            f"<td style='padding:6px 10px;border-bottom:1px solid #eee;'>{a.get('severity', '')}</td>"
            f"<td style='padding:6px 10px;border-bottom:1px solid #eee;'>{a.get('explanation', '')}</td>"
            f"</tr>"
        )

    html = f"""
    <html><body style="font-family:Arial,sans-serif;color:#333;">
    <h2 style="color:#ef4444;">Anomaly Alert &mdash; {location_name}</h2>
    <p>The following high-severity anomalies were detected:</p>
    <table cellpadding="0" cellspacing="0" border="0" width="100%"
           style="border:1px solid #ddd;border-radius:4px;">
      <tr style="background:#f8f8f8;">
        <th style="padding:8px 10px;text-align:left;">Rule</th>
        <th style="padding:8px 10px;text-align:left;">Severity</th>
        <th style="padding:8px 10px;text-align:left;">Explanation</th>
      </tr>
      {rows}
    </table>
    <p style="margin-top:16px;font-size:12px;color:#aaa;">
      Powered by <a href="https://laundromatops.com" style="color:#3b82f6;">LaundroMatOps</a>
    </p>
    </body></html>
    """

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"[ALERT] Anomaly detected at {location_name}"
    msg["From"] = f"{settings.smtp_from_name} <{settings.smtp_from_email}>"
    msg["To"] = to_email
    msg.attach(MIMEText(f"Anomaly alert for {location_name}. Check the dashboard.", "plain"))
    msg.attach(MIMEText(html, "html"))

    try:
        server = _connect()
        server.sendmail(settings.smtp_from_email, [to_email], msg.as_string())
        server.quit()
        logger.info("Alert email sent to %s for %s", to_email, location_name)
        return True
    except Exception:
        logger.exception("Failed to send alert email to %s", to_email)
        return False
