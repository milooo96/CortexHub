from __future__ import annotations

import os
import sqlite3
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


def test_alembic_upgrade(alembic_sqlite_url):
    repo_root = str(Path(__file__).resolve().parents[2])
    _run_alembic(["upgrade", "head"], alembic_sqlite_url, repo_root)

    db_path = alembic_sqlite_url.removeprefix("sqlite:///")
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = {row[0] for row in cur.fetchall()}
    conn.close()

    expected = {"namespaces", "api_keys", "agents", "projects", "audit_logs", "usage_events", "alembic_version"}
    assert expected.issubset(tables)
