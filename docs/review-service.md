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
    - Kept as a label for the app, such as "about 14k to 11k", or "20k or weaker".
    - One game is a small sample, so the estimate is a range.
- The review is written as data files, one per part, in `data/review/<game id>/` (`goreport/review_parts.py`).
  - `overview.json` after derive: players and ranks, win chance per move, move labels, point loss, accuracy by phase.
  - `moments.json` after patterns: the turning point and the costliest move of each phase.
  - `groups.json` after safety, `sente.json` after sente: those moments, each with an intro line.
  - `summary.json` after summary: "how the game went", the habits to work on, what went well.
  - Written notes are added to their moments once the notes step has run.
  - Each moment gives the move, the better line, the line after the move played, and the points to mark or shade; the app replays the game's moves and draws the boards itself.
  - A part is written as soon as the steps behind it are done, so the review can fill in step by step. About 60 KB a side for a 145-move game.
  - No HTML is made any more.
- Speed (145-move game, both sides, no written notes, Mac Studio M2 Max): about 7.5 min, down from 20.5 min.
  - Both sides share one KataGo search; each side only adds a policy-only pass at its own rank.
  - Group safety stops playing out a spot once its answer is clear (`safety.decided`), and runs both sides at once.
  - Playout moves use a second engine with the human model as its main model: one network evaluation per move.
- Written notes still use the Claude Code CLI; an LLM harness with Ollama is planned.

## Local Development

- Run from `services/review/`.
- Managed with uv: `pyproject.toml` lists the packages, `uv.lock` pins them, `.python-version` pins Python 3.14, the same as the detection service; the container (coming) will use it too.
- `uv sync` installs Python 3.14 and the packages into `.venv`; uv uses only its own Python, never a system or conda one.
- `uv run pytest`
- `uv run python -m goreport review <file.sgf>` runs a review.
  - Pure-Python tests; no KataGo needed.

## CI

- `.github/workflows/ci-review.yml` runs the tests on pull requests that touch `services/review/`.

## Licences

- `services/review/THIRD_PARTY_NOTICES.md`
  - Kifu-Sensei (MIT), ported in `goreport/kifusensei/`.
  - KataGo Neural Network License for the `kata1` network and the Human SL network.
