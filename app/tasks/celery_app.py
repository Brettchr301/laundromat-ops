"""Celery application configuration with Redis broker."""

from celery import Celery

from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "laundromat_ops",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.tasks.extraction_tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="America/New_York",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_default_queue="extraction",
    task_routes={
        "app.tasks.extraction_tasks.*": {"queue": "extraction"},
    },
)
