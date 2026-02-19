from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _run_alembic(command: list[str], db_url: str, workdir: str) -> None:
    env = os.environ.copy()
    env["ALEMBIC_DATABASE_URL"] = db_url
    subprocess.run(
        [sys.executable, "-m", "alembic", *command],
        cwd=workdir,
        env=env,
        check=True,
        capture_output=True,
    )


def test_alembic_idempotent(alembic_sqlite_url):
    repo_root = str(Path(__file__).resolve().parents[2])
    _run_alembic(["upgrade", "head"], alembic_sqlite_url, repo_root)
    _run_alembic(["upgrade", "head"], alembic_sqlite_url, repo_root)
