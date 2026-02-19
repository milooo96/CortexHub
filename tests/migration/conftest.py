from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def alembic_sqlite_url(tmp_path: Path) -> str:
    db_file = tmp_path / "migration.db"
    return f"sqlite:///{db_file}"


def run_alembic(command: list[str], db_url: str, workdir: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["ALEMBIC_DATABASE_URL"] = db_url
    return subprocess.run(
        ["alembic", *command],
        cwd=workdir,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
