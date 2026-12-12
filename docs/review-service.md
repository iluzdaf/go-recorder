# Review Service

## Purpose

- Reviews shared games: win-chance chart, move labels, accuracy, key moments, groups left weak, sente and gote, and short written notes.
- Lives in `services/review/` as a Python package, `goreport`.
- Planned as a FastAPI service on Cloud Run with an L4 GPU, started per shared game; not deployed yet.
  - `POST /review` (API key) and `GET /health`, same setup as the detection service.
  - Deploy will mirror `deploy-detection.yml`: pytest, `gcloud run deploy --source`, secrets from Secret Manager, health check.

## Boundary

- A separate backend boundary, like the detection service; not part of the Next.js app.
- Runs KataGo and its networks, downloaded at build time and never committed.
- Holds no personal data: no player aliases, kifu folders or reports are committed (`config.toml`, `data/`, `reports/` and `models/` are gitignored).
- Writing style comes only from the service's own rules (`goreport/coach_writer.py`) and `goreport/prompts/voice.md`.
  - Do not add commentary or review text that is only licensed for personal use.

## Current State

- Pipeline code copied from the local goreport project.
- Personal-only parts left out: story pages, the style-guide builder and its sources.
- `python -m goreport review <file.sgf>` reviews a shared game for both players, with no aliases needed.
  - Each side is its own review (`<game id>-b`, `<game id>-w`).
  - Games under 30 moves are not reviewed.
  - A missing SGF rank is estimated from the moves with KataGo's human-style model (`goreport/strength.py`).
    - Shown in the report as "played like about 14k to 11k", or "20k or weaker".
    - One game is a small sample, so the estimate is a range.
- Speed (145-move game, both sides, no written notes, Mac Studio M2 Max): about 7.5 min, down from 20.5 min.
  - Both sides share one KataGo search; each side only adds a policy-only pass at its own rank.
  - Group safety stops playing out a spot once its answer is clear (`safety.decided`), and runs both sides at once.
  - Playout moves use a second engine with the human model as its main model: one network evaluation per move.
- Written notes still use the Claude Code CLI; an LLM harness with Ollama is planned.

## Local Development

- Run from `services/review/`.
- `python3.12 -m venv .venv`
- `.venv/bin/python -m pip install -r requirements-dev.txt`
- `.venv/bin/python -m pytest`
  - Pure-Python tests; no KataGo needed.

## CI

- `.github/workflows/ci-review.yml` runs the tests on pull requests that touch `services/review/`.

## Licences

- `services/review/THIRD_PARTY_NOTICES.md`
  - Kifu-Sensei (MIT), ported in `goreport/kifusensei/`.
  - KataGo Neural Network License for the `kata1` network and the Human SL network.
