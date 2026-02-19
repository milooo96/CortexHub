import json
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from api.main import create_app


@pytest.mark.asyncio
async def test_openapi_snapshot_paths():
    app = create_app()
    current_paths = sorted(app.openapi().get("paths", {}).keys())

    snapshot_path = Path(__file__).with_name("openapi_snapshot.json")
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    expected_paths = sorted(snapshot.get("paths", []))

    assert current_paths == expected_paths
