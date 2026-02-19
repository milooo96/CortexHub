"""Summarization workflow example."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sdk" / "python"))

from cortexhub.client import CortexHubClient

BASE_URL = "http://localhost:8000"
API_KEY = ""


def main() -> None:
    client = CortexHubClient(BASE_URL, api_key=API_KEY)
    ids = []
    for idx in range(5):
        response = client.store(f"Summary candidate #{idx}", "agent-a", "project-1")
        ids.append(response.memory_id)

    summary = client.summarize(ids, "agent-a", level="brief")
    print(summary)


if __name__ == "__main__":
    main()
