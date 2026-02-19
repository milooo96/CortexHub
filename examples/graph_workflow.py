"""Graph workflow example."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sdk" / "python"))

from cortexhub.client import CortexHubClient

BASE_URL = "http://localhost:8000"
API_KEY = ""


def main() -> None:
    client = CortexHubClient(BASE_URL, api_key=API_KEY)
    client.graph_update(
        agent_id="agent-a",
        project_id="project-1",
        entities=[{"entity_id": "service-api", "name": "API Service", "entity_type": "Concept"}],
        relations=[],
    )
    result = client.graph_traverse("service-api", depth=2)
    print(result)


if __name__ == "__main__":
    main()
