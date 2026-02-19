import pytest

celery = pytest.importorskip("celery")


def test_conflict_task_is_registered():
    from workers.tasks.conflict_scan import run_conflict_scan

    assert run_conflict_scan.name == "workers.tasks.conflict_scan.run_conflict_scan"
