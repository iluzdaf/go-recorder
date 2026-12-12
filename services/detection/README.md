# Board Detection Service

- FastAPI + OpenCV service that turns a photo of a Go board into a draft-ready position.
- Agent-facing documentation lives in `docs/detection-service.md` (contract, auth, detection approach, limitations, deploy). Keep that file as the source of truth.

## Quickstart

- Python and packages are managed with [uv](https://docs.astral.sh/uv/): `pyproject.toml`, `uv.lock`, and `.python-version` (Python 3.14, the same as the Docker image).
- `uv sync`
- `uv run pytest`
- `uv run uvicorn app.main:app --reload`
