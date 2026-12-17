# Review service

- Turns a shared Go game into a review: KataGo analysis, move labels, key moments, group safety, sente and gote, and short written notes.
- The engine is `goreport`, a step pipeline (analyze, derive, deep, patterns, safety, sente, notes, summary, themes).
- The review comes out as small data files for the app, one per part (`goreport/review_parts.py`); the app draws the boards and charts.
- Runs as a FastAPI service (`app/`): `POST /review` and `GET /health`. In production it runs as the `go-review` Cloud Run job, deployed from `main` by `.github/workflows/deploy-review.yml`. See `docs/review-service.md`.

## Local Development

- Python and the packages are managed with [uv](https://docs.astral.sh/uv/): `pyproject.toml` and `uv.lock`.
- `uv sync` (uv installs Python 3.14 itself, the same version as the detection service; a system or conda Python is never used)
- `uv run pytest`
- Running a review needs KataGo, its two networks and Ollama with the note model. Settings come from environment
  variables, listed in `goreport/settings.py`; put yours in a gitignored `.env` and run
  `uv run --env-file .env python -m goreport review <file.sgf>`.
- The API: `uv run --env-file .env uvicorn app.main:app --port 8080`.
- The container: `docker build -t review .` (add `--build-arg LLM_MODEL=` to leave the note model out).

## Licences

- Kifu-Sensei board engine and concept detectors (MIT) and KataGo's neural networks: see `THIRD_PARTY_NOTICES.md`.
