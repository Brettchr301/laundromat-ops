"""APScheduler setup — weekly reconciliation and digest jobs."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import date, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.db.session import SyncSessionLocal
from app.db.models import Customer, Location, ReconciliationRun, ReconStatus, Severity, AnomalyLog
from app.reporting.digest import build_digest, render_digest_html, log_digest
from app.reporting.email_sender import send_digest_email, send_alert_email

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


def weekly_reconciliation_job() -> None:
    """Run reconciliation for all active locations for the prior week.

    Runs every Monday at 6 AM.  The actual reconciliation engine is imported
    here to avoid circular imports at module level.
    """
    db = SyncSessionLocal()
    try:
        today = date.today()
        period_end = today - timedelta(days=today.weekday())  # Last Monday
        period_start = period_end - timedelta(days=7)

        locations = db.query(Location).filter(Location.is_active.is_(True)).all()
        logger.info("Running weekly recon for %d locations: %s to %s", len(locations), period_start, period_end)

        for loc in locations:
            try:
                # Import engine lazily to avoid circular deps
                from app.recon.engine import ReconciliationEngine

                engine = ReconciliationEngine(db)
                run_id = engine.run(loc.id, period_start, period_end, triggered_by="scheduler")

                logger.info("Recon complete for location %d (%s), run_id=%d", loc.id, loc.name, run_id)

                # Check for high-severity anomalies to alert on
                critical_anomalies = (
                    db.query(AnomalyLog)
                    .filter(
                        AnomalyLog.location_id == loc.id,
                        AnomalyLog.period_start >= period_start,
                        AnomalyLog.period_end <= period_end,
                        AnomalyLog.severity.in_([Severity.alert, Severity.critical]),
                        AnomalyLog.acknowledged.is_(False),
                    )
                    .all()
                )
                if critical_anomalies:
                    customer = db.query(Customer).get(loc.customer_id)
                    if customer:
                        alert_data = [
                            {"rule_name": a.rule_name, "severity": a.severity.value, "explanation": a.notes or ""}
                            for a in critical_anomalies
                        ]
                        send_alert_email(customer.email, loc.name, alert_data)

            except Exception:
                logger.exception("Recon failed for location %d", loc.id)
                db.rollback()
    finally:
        db.close()


def weekly_digest_job() -> None:
    """Build and send weekly digest for all active customers.

    Runs every Monday at 7 AM.
    """
    db = SyncSessionLocal()
    try:
        today = date.today()
        period_end = today - timedelta(days=today.weekday())
        period_start = period_end - timedelta(days=7)

        customers = db.query(Customer).filter(Customer.is_active.is_(True)).all()
        logger.info("Sending weekly digests for %d customers", len(customers))

        for cust in customers:
            try:
                digest = build_digest(db, cust.id, period_start, period_end)
                html = render_digest_html(digest)
                subject = f"LaundroMatOps Weekly Report — {digest['period']}"

                success = send_digest_email(cust.email, subject, html)
                if success:
                    log_digest(db, cust.id, period_start, period_end, cust.email, digest, html)
                    logger.info("Digest sent to %s", cust.email)
                else:
                    logger.warning("Digest send failed for %s", cust.email)

            except Exception:
                logger.exception("Digest failed for customer %d", cust.id)
    finally:
        db.close()


def start_scheduler() -> None:
    """Register jobs and start the scheduler."""
    scheduler.add_job(
        weekly_reconciliation_job,
        trigger=CronTrigger(day_of_week="mon", hour=6, minute=0),
        id="weekly_recon",
        replace_existing=True,
    )
    scheduler.add_job(
        weekly_digest_job,
        trigger=CronTrigger(day_of_week="mon", hour=7, minute=0),
        id="weekly_digest",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("APScheduler started with weekly_recon and weekly_digest jobs")


def stop_scheduler() -> None:
    """Gracefully shut down the scheduler."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("APScheduler shut down")


@asynccontextmanager
async def scheduler_lifespan(app):
    """FastAPI lifespan context manager for scheduler startup/shutdown."""
    start_scheduler()
    yield
    stop_scheduler()
