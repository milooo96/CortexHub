# Contributing

## Prerequisites

- Python 3.11+
- Docker + Docker Compose

## Setup

```bash
cp .env.example .env
docker compose up -d postgres redis qdrant neo4j
python -m pip install --upgrade pip
pip install -e .[dev]
alembic upgrade head
```

## Development workflow

1. Make changes in a focused branch.
2. Run quality checks before opening a PR:

```bash
ruff check .
mypy api workers
pytest -q tests/unit
pytest -q tests/integration
```

3. Update docs/tests for behavioral changes.

## Pull request requirements

- CI passes (`ruff`, `mypy`, tests, coverage)
- Integration tests pass
- At least one reviewer approval
- No plaintext secrets in code or docs

## Commit style

Use conventional prefixes:

- `feat:` new behavior
- `fix:` bug fix
- `docs:` documentation
- `test:` testing changes
- `chore:` maintenance

## Release process

- Tag with `vX.Y.Z`
- GitHub Actions `release.yml` publishes image and release notes
