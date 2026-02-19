from celery import Celery
from celery.schedules import crontab

from api.config import settings

celery_app = Celery(
    "cortexhub",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "workers.tasks.decay_update",
        "workers.tasks.conflict_scan",
        "workers.tasks.summarize_async",
        "workers.tasks.document_ingest",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
)

celery_app.conf.beat_schedule = {
    "decay-update-every-6-hours": {
        "task": "workers.tasks.decay_update.run_decay_update",
        "schedule": crontab(minute=0, hour="*/6"),
    },
}
