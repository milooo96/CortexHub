import pytest

celery = pytest.importorskip("celery")


def test_summarize_task_is_registered():
    from workers.tasks.summarize_async import run_summarize

    assert run_summarize.name == "workers.tasks.summarize_async.run_summarize"
