"""Mailgun inbound email webhook handler."""

import hashlib
import hmac
import time
from uuid import uuid4

from fastapi import APIRouter, Depends, Form, UploadFile, File, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.session import get_db
from app.db.models import InboundEmail, Document, DocStatus
from app.ingest.router import resolve_domain
from app.ingest.archive import upload_raw_email, upload_attachment
from app.tasks.extraction_tasks import extract_document

router = APIRouter()


def verify_mailgun_signature(
    token: str, timestamp: str, signature: str, signing_key: str
) -> bool:
    """Verify Mailgun webhook HMAC-SHA256 signature."""
    # Reject timestamps older than 5 minutes to prevent replay attacks
    if abs(time.time() - int(timestamp)) > 300:
        return False
    digest = hmac.new(
        key=signing_key.encode("utf-8"),
        msg=f"{timestamp}{token}".encode("utf-8"),
        digestmod=hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(signature, digest)


@router.post("/inbound-email")
async def inbound_email(
    request: Request,
    db: AsyncSession = Depends(get_db),
    sender: str = Form(""),
    subject: str = Form(""),
    timestamp: str = Form(""),
    token: str = Form(""),
    signature: str = Form(""),
    body_plain: str = Form(default="", alias="body-plain"),
    message_id: str = Form(default="", alias="Message-Id"),
):
    """Receive inbound email from Mailgun webhook."""
    settings = get_settings()

    # Verify Mailgun signature
    if settings.mailgun_webhook_signing_key:
        if not verify_mailgun_signature(
            token, timestamp, signature, settings.mailgun_webhook_signing_key
        ):
            raise HTTPException(status_code=403, detail="Invalid signature")

    # Parse sender domain
    sender_domain = ""
    if "@" in sender:
        sender_domain = sender.split("@")[-1].strip(">").lower()

    # Route by domain
    routing = await resolve_domain(sender_domain, db)
    document_type = routing["type"]
    document_subtype = routing.get("subtype")

    email_uuid = str(uuid4())

    # Archive raw email to S3
    raw_s3_key = await upload_raw_email(
        email_uuid=email_uuid,
        sender=sender,
        subject=subject,
        body=body_plain,
        metadata={
            "sender": sender,
            "subject": subject,
            "timestamp": timestamp,
            "message_id": message_id,
            "document_type": document_type,
        },
    )

    # Create InboundEmail record
    inbound = InboundEmail(
        uuid=email_uuid,
        sender_email=sender,
        sender_domain=sender_domain,
        subject=subject,
        raw_s3_key=raw_s3_key,
        mailgun_message_id=message_id or None,
    )
    db.add(inbound)
    await db.flush()

    # Process attachments from multipart form
    form = await request.form()
    attachment_idx = 0
    for key, value in form.multi_items():
        if not isinstance(value, UploadFile):
            continue
        if key.startswith("attachment"):
            content = await value.read()
            # Reject attachments over 10MB
            if len(content) > 10 * 1024 * 1024:
                continue
            filename = value.filename or f"attachment_{attachment_idx}"
            mime = value.content_type or "application/octet-stream"

            # Upload attachment to S3
            s3_key = await upload_attachment(
                email_uuid=email_uuid,
                index=attachment_idx,
                filename=filename,
                content=content,
            )

            # Create Document record
            doc = Document(
                inbound_email_id=inbound.id,
                document_type=document_type,
                document_subtype=document_subtype,
                source_filename=filename,
                mime_type=mime,
                s3_key=s3_key,
                extraction_status=DocStatus.pending,
            )
            db.add(doc)
            await db.flush()

            # Dispatch Celery extraction task
            extract_document.delay(doc.id)
            attachment_idx += 1

    inbound.processed = True
    await db.commit()

    return {"status": "ok", "email_uuid": email_uuid, "documents_created": attachment_idx}
