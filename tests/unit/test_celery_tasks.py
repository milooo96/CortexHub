from workers.celery_app import celery_app


def test_document_ingest_task_is_registered() -> None:
    assert "workers.tasks.document_ingest.run_document_ingest" in celery_app.tasks
