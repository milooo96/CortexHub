"""Run migration upgrade/downgrade smoke checks."""

from __future__ import annotations

import os
import subprocess
import sys


def run(cmd: list[str]) -> None:
    print("$", " ".join(cmd))
    subprocess.run(cmd, check=True)


def main() -> int:
    run([sys.executable, "-m", "alembic", "upgrade", "head"])

    if os.getenv("MIGRATION_SMOKE_DOWNGRADE", "1") == "1":
        run([sys.executable, "-m", "alembic", "downgrade", "base"])
        run([sys.executable, "-m", "alembic", "upgrade", "head"])

    return 0


if __name__ == "__main__":
    sys.exit(main())
