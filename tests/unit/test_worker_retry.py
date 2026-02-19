import pytest

pytest.importorskip("celery")

from workers.tasks.conflict_scan import run_conflict_scan
from workers.tasks.summarize_async import run_summarize


def test_worker_retry_configuration_present():
    assert run_conflict_scan.max_retries == 3
    assert run_summarize.max_retries == 2
