"""Mock helpers for external services: S3, Claude API, SMTP, Celery."""
import json
from datetime import date
from unittest.mock import MagicMock
from types import SimpleNamespace


# ── Mock S3 Client ──────────────────────────────────────────────

class MockS3Client:
    """In-memory S3 mock. Stores objects as dict[key] = bytes."""

    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.metadata: dict[str, dict] = {}

    def put_object(self, Bucket: str, Key: str, Body: bytes, **kwargs):
        self.objects[Key] = Body
        self.metadata[Key] = kwargs
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def get_object(self, Bucket: str, Key: str, **kwargs):
        if Key not in self.objects:
            raise Exception(f"NoSuchKey: {Key}")
        return {"Body": SimpleNamespace(read=lambda: self.objects[Key])}


# ── Mock Anthropic Client ──────────────────────────────────────

def _make_tool_use_response(tool_name: str, data: dict):
    """Build a mock Claude API response with a tool_use content block."""
    block = SimpleNamespace(
        type="tool_use",
        name=tool_name,
        input=data,
    )
    return SimpleNamespace(content=[block])


class MockAnthropicClient:
    """Returns canned tool_use responses per document type."""

    def __init__(self):
        self.calls: list[dict] = []
        self.messages = self  # messages.create() → self.create()

    def create(self, **kwargs):
        self.calls.append(kwargs)
        # Determine which tool was requested
        tools = kwargs.get("tools", [])
        if not tools:
            return SimpleNamespace(content=[])
        tool_name = tools[0]["name"]

        canned = {
            "extract_utility_bill": {
                "provider_name": "PECO Energy",
                "period_start": "2026-03-01",
                "period_end": "2026-03-31",
                "utility_type": "electric",
                "usage_amount": 4200.0,
                "usage_unit": "kWh",
                "total_charge": 588.00,
                "amount_due": 588.00,
            },
            "extract_bank_statement": {
                "bank_name": "PNC Bank",
                "period_start": "2026-03-01",
                "period_end": "2026-03-31",
                "beginning_balance": 15000.0,
                "ending_balance": 18500.0,
                "total_deposits": 12250.0,
                "deposit_count": 22,
            },
            "extract_card_system": {
                "provider_name": "FasCard",
                "period_start": "2026-03-01",
                "period_end": "2026-03-31",
                "total_cycles": 2500,
                "gross_revenue": 12250.0,
                "net_revenue": 11637.50,
                "processing_fees": 612.50,
            },
            "extract_payroll": {
                "provider_name": "Gusto",
                "period_start": "2026-03-01",
                "period_end": "2026-03-31",
                "total_hours": 320.0,
                "gross_pay": 4640.0,
                "net_pay": 3712.0,
                "employee_count": 4,
            },
        }
        data = canned.get(tool_name, {})
        return _make_tool_use_response(tool_name, data)


# ── Mock SMTP ──────────────────────────────────────────────────

class MockSMTP:
    """Captures sent emails without actually sending."""

    def __init__(self):
        self.sent: list[dict] = []
        self.connected = False

    def __enter__(self):
        self.connected = True
        return self

    def __exit__(self, *args):
        self.connected = False

    def starttls(self):
        pass

    def login(self, user, password):
        pass

    def send_message(self, msg):
        self.sent.append({
            "from": msg.get("From"),
            "to": msg.get("To"),
            "subject": msg.get("Subject"),
            "body": msg.get_payload() if not msg.is_multipart() else [p.get_payload() for p in msg.walk()],
        })

    def quit(self):
        self.connected = False


# ── Mock Celery Task ───────────────────────────────────────────

class MockCeleryTask:
    """Captures .delay() calls instead of dispatching to broker."""

    def __init__(self):
        self.delayed_calls: list[tuple] = []

    def delay(self, *args, **kwargs):
        self.delayed_calls.append((args, kwargs))
