"""S3/R2 upload helpers for raw email archiving."""

import json
from datetime import datetime, timezone

import boto3

from app.config import get_settings


def get_s3_client():
    """Create a boto3 S3 client configured for R2/S3."""
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url or None,
        aws_access_key_id=settings.s3_access_key_id,
        aws_secret_access_key=settings.s3_secret_access_key,
    )


def _build_prefix(email_uuid: str, customer_id: int | None = None, location_id: int | None = None) -> str:
    """Build S3 key prefix: raw-emails/{customer_id}/{location_id}/{YYYY-MM}/{email_uuid}/"""
    now = datetime.now(timezone.utc)
    year_month = now.strftime("%Y-%m")
    cust = str(customer_id) if customer_id else "unassigned"
    loc = str(location_id) if location_id else "unassigned"
    return f"raw-emails/{cust}/{loc}/{year_month}/{email_uuid}"


async def upload_raw_email(
    email_uuid: str,
    sender: str,
    subject: str,
    body: str,
    metadata: dict,
    customer_id: int | None = None,
    location_id: int | None = None,
) -> str:
    """Upload raw email metadata and body to S3. Returns the S3 key prefix."""
    settings = get_settings()
    client = get_s3_client()
    prefix = _build_prefix(email_uuid, customer_id, location_id)

    # Upload metadata.json
    meta_json = json.dumps(metadata, default=str, indent=2)
    client.put_object(
        Bucket=settings.s3_bucket_name,
        Key=f"{prefix}/metadata.json",
        Body=meta_json.encode("utf-8"),
        ContentType="application/json",
    )

    # Upload body.txt
    client.put_object(
        Bucket=settings.s3_bucket_name,
        Key=f"{prefix}/body.txt",
        Body=body.encode("utf-8"),
        ContentType="text/plain",
    )

    return prefix


async def upload_attachment(
    email_uuid: str,
    index: int,
    filename: str,
    content: bytes,
    customer_id: int | None = None,
    location_id: int | None = None,
) -> str:
    """Upload a single attachment to S3. Returns the full S3 key."""
    settings = get_settings()
    client = get_s3_client()
    prefix = _build_prefix(email_uuid, customer_id, location_id)

    s3_key = f"{prefix}/attachments/{index}_{filename}"
    client.put_object(
        Bucket=settings.s3_bucket_name,
        Key=s3_key,
        Body=content,
    )
    return s3_key
