"""Conflict workflow example."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sdk" / "python"))

from cortexhub.client import CortexHubClient

BASE_URL = "http://localhost:8000"
API_KEY = ""


def main() -> None:
    client = CortexHubClient(BASE_URL, api_key=API_KEY)
    client.store("The deployment happened on Friday.", "agent-a", "project-1")
    client.store("The deployment did not happen on Friday.", "agent-b", "project-1")
    result = client.query("deployment Friday", "agent-a", project_id="project-1")
    print(result.model_dump())


if __name__ == "__main__":
    main()
