"""Two-agent shared memory example."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sdk" / "python"))

from cortexhub.client import CortexHubClient

BASE_URL = "http://localhost:8000"
API_KEY = ""


def main() -> None:
    client = CortexHubClient(BASE_URL, api_key=API_KEY)
    client.store("Agent A decided to use Redis caching.", "agent-a", "project-1")
    client.store("Agent B received the decision.", "agent-b", "project-1")
    result = client.query("What did agent A decide?", "agent-b", project_id="project-1", summarize=True)
    print(result.model_dump())


if __name__ == "__main__":
    main()
