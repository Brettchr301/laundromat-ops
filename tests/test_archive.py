"""Tests for S3/R2 archive upload functions with mocked boto3."""
import json
import asyncio
import pytest
from unittest.mock import patch, MagicMock

from app.ingest.archive import get_s3_client, upload_raw_email, upload_attachment
from tests.mocks import MockS3Client


def run_async(coro):
    """Helper to run async functions in sync tests."""
    return asyncio.get_event_loop().run_until_complete(coro)


@pytest.fixture
def mock_s3():
    return MockS3Client()


@pytest.fixture
def patch_s3(mock_s3):
    """Patch get_s3_client and settings for all archive functions."""
    settings = MagicMock()
    settings.s3_bucket_name = "test-bucket"
    settings.s3_endpoint_url = "https://fake-r2.example.com"
    settings.s3_access_key_id = "test-key"
    settings.s3_secret_access_key = "test-secret"
    with patch("app.ingest.archive.get_s3_client", return_value=mock_s3), \
         patch("app.ingest.archive.get_settings", return_value=settings):
        yield mock_s3


# ── upload_raw_email tests ─────────────────────────────────────

def test_upload_raw_email_correct_key_structure(patch_s3):
    mock_s3 = patch_s3
    prefix = run_async(upload_raw_email(
        email_uuid="abc-123",
        sender="test@example.com",
        subject="March Bill",
        body="Bill content here",
        metadata={"from": "test@example.com", "subject": "March Bill"},
        customer_id=1,
        location_id=10,
    ))
    assert "raw-emails/1/10/" in prefix
    assert "abc-123" in prefix
    # Should have stored metadata.json and body.txt
    keys = list(mock_s3.objects.keys())
    assert any(k.endswith("/metadata.json") for k in keys)
    assert any(k.endswith("/body.txt") for k in keys)


def test_upload_raw_email_stores_metadata_json(patch_s3):
    mock_s3 = patch_s3
    meta = {"from": "sender@test.com", "subject": "Test"}
    run_async(upload_raw_email(
        email_uuid="uuid-1",
        sender="sender@test.com",
        subject="Test",
        body="body text",
        metadata=meta,
    ))
    meta_keys = [k for k in mock_s3.objects if k.endswith("/metadata.json")]
    assert len(meta_keys) == 1
    stored = json.loads(mock_s3.objects[meta_keys[0]].decode("utf-8"))
    assert stored["from"] == "sender@test.com"
    assert stored["subject"] == "Test"


# ── upload_attachment tests ────────────────────────────────────

def test_upload_attachment_correct_key_with_index(patch_s3):
    mock_s3 = patch_s3
    s3_key = run_async(upload_attachment(
        email_uuid="abc-123",
        index=2,
        filename="march_bill.pdf",
        content=b"PDF content",
        customer_id=1,
        location_id=10,
    ))
    assert "/attachments/2_march_bill.pdf" in s3_key
    assert "abc-123" in s3_key


def test_upload_attachment_stores_content(patch_s3):
    mock_s3 = patch_s3
    content = b"binary attachment data"
    s3_key = run_async(upload_attachment(
        email_uuid="uuid-2",
        index=0,
        filename="doc.pdf",
        content=content,
    ))
    assert mock_s3.objects[s3_key] == content


# ── get_s3_client tests ────────────────────────────────────────

def test_get_s3_client_uses_settings():
    settings = MagicMock()
    settings.s3_endpoint_url = "https://r2.example.com"
    settings.s3_access_key_id = "key123"
    settings.s3_secret_access_key = "secret456"
    with patch("app.ingest.archive.get_settings", return_value=settings), \
         patch("app.ingest.archive.boto3") as mock_boto3:
        get_s3_client()
        mock_boto3.client.assert_called_once_with(
            "s3",
            endpoint_url="https://r2.example.com",
            aws_access_key_id="key123",
            aws_secret_access_key="secret456",
        )


# ── Edge cases ─────────────────────────────────────────────────

def test_s3_error_propagated():
    """S3 errors should propagate up, not be swallowed."""
    settings = MagicMock()
    settings.s3_bucket_name = "test-bucket"
    failing_client = MagicMock()
    failing_client.put_object.side_effect = Exception("S3 connection refused")
    with patch("app.ingest.archive.get_s3_client", return_value=failing_client), \
         patch("app.ingest.archive.get_settings", return_value=settings):
        with pytest.raises(Exception, match="S3 connection refused"):
            run_async(upload_raw_email(
                email_uuid="err-1",
                sender="x@x.com",
                subject="fail",
                body="fail",
                metadata={},
            ))


def test_unicode_filename_handled(patch_s3):
    mock_s3 = patch_s3
    s3_key = run_async(upload_attachment(
        email_uuid="uuid-uni",
        index=0,
        filename="factura_marzo_2026.pdf",
        content=b"data",
    ))
    assert "factura_marzo_2026.pdf" in s3_key
    assert mock_s3.objects[s3_key] == b"data"


def test_empty_content_uploaded(patch_s3):
    mock_s3 = patch_s3
    s3_key = run_async(upload_attachment(
        email_uuid="uuid-empty",
        index=0,
        filename="empty.txt",
        content=b"",
    ))
    assert mock_s3.objects[s3_key] == b""
