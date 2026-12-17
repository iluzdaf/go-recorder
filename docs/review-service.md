# Review Service

## Purpose

- Reviews shared games: win-chance chart, move labels, accuracy, key moments, groups left weak, sente and gote, and short written notes.
- Lives in `services/review/` as a Python package, `goreport`.
- A FastAPI service (`services/review/app/`), built as one container image for Cloud Run with an L4 GPU; not deployed yet.
  - `GET /health`: 200 when KataGo's files are in place, else 503 naming what is missing.
  - `POST /review` with `{"sgf": "...", "side": "B" | "W" | null, "notes": true}`: reviews both players (or one side)
    and returns each side's parts. Needs `X-API-Key` when `REVIEW_API_KEY` is set, like the detection service.
  - One review at a time per instance; a review takes minutes and the caller waits. Used for local runs and tests.
- In production the same image runs as a Cloud Run job, `REVIEW_MODE=job` (`app/job.py`):
  - The owner approves a game on go-recorder's `/admin`; that saves the game's SGF in Firestore (`reviews/<slug>`,
    status `approved`) and starts an execution of the job unless one is already running.
  - The execution marks reviews stuck in `running` for over 45 minutes as `failed`, then, until none is left or reviews
    are paused, claims the oldest approved review, runs both players' reviews with notes, and uploads every part to
    `parts.<B|W>.<part>` within about 5 seconds of goreport writing it. It ends each one `done` or `failed` (with the
    error), with its run time and `cost_usd` = run time × `REVIEW_COST_PER_HOUR_USD` (default 1.25).
  - Needs `GCP_PROJECT_ID` (and `FIRESTORE_DATABASE_ID` if not `(default)`); runs as a service account with Firestore
    access only (`roles/datastore.user`).
  - go-recorder caps a month's spend (`REVIEW_MONTHLY_CAP_USD`, default 10) by refusing approvals once the next review
    would pass it (`REVIEW_ESTIMATED_COST_USD`, default 0.25), and starts the job with `REVIEW_JOB_NAME` and
    `REVIEW_JOB_REGION` (default asia-southeast1).

## Boundary

- A separate backend boundary, like the detection service; not part of the Next.js app.
- Runs KataGo and its networks, downloaded at build time and never committed.
- Holds no personal data: no player names, kifu folders or reports are committed (`.env`, `data/`, `reports/` and `models/` are gitignored).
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
  - `summary.json` after summary: "how the game went", what went well.
    - The summary ends on how the game was decided, with no takeaway or habit: each key moment's note carries its lesson, and habits across games belong to the report card (Fad, 2026-12-16).
    - The summary's story is checked against its facts: a lost group must sit at the moves of a swing that lost it (within 5 moves), an area that swung "your way" or "their way" must have a swing that went that way, and who holds an area at the end or after the opening must match the facts (areas under `shared_or_undecided` belong to nobody). After 3 failed tries, the last answer is kept without its failing sentences if the rest passes every check.
  - Written notes are added to their moments once the notes step has run.
  - Each moment gives the move, the better line, the line after the move played, and the points to mark or shade; the app replays the game's moves and draws the boards itself.
  - A part is written as soon as the steps behind it are done, so the review can fill in step by step. About 60 KB a side for a 145-move game.
  - No HTML is made any more.
- Speed (145-move game, both sides, no written notes, Mac Studio M2 Max): about 7.5 min, down from 20.5 min.
  - Both sides share one KataGo search; each side only adds a policy-only pass at its own rank.
  - Group safety stops playing out a spot once its answer is clear (`safety.decided`), and runs both sides at once.
  - Playout moves use a second engine with the human model as its main model: one network evaluation per move.
- Written notes and the summary come from a local model through Ollama (`goreport/llm.py`, default `qwen3:14b`).
  - Each note is checked against the engine's facts, and a failed check goes back to the model for another try.
    - Every point it names must be drawn, and every "N at X" must be the Nth move of a drawn line (`goreport/coach.py`).
    - What it says about the board must be true (`goreport/claims.py`): whose stones, which move puts stones in atari,
      captures, cuts, connects or starts a ladder (from each move's checked purposes), where on the board, and which
      board a move is on.
    - The lesson and the closing habit must be about something a move in this position does.
    - A lesson that holds the whole explanation is moved to the text (if the text is short) and replaced by the
      moment's own habit, rather than rejected, so the checks above still judge what the note says.
    - Each failed try is logged with its reasons.
    - When the opponent's last move was a big mistake (5+ points), the note has to say so first.
  - A moment whose note still fails, or that the writer wasn't asked about, gets a short plain note built from the
    same facts (`template_note`, author "plain note from the facts"), so every moment has a note; the writer tries
    again on the next run.
- Settings come from environment variables (`goreport/settings.py`); there is no config file.

## Container

- `services/review/Dockerfile`, on `nvidia/cuda` 12.2 (base) with cuDNN 8: Cloud Run's L4 driver is 535 (CUDA 12.2), so nothing newer.
  - Python 3.14 and the locked packages with uv, as locally.
  - KataGo's CUDA build and both networks, downloaded at build time and checked by SHA-256.
    - The release binary is an AppImage, which needs FUSE; a build stage unpacks it, and its bundled libraries go in `/opt/katago/lib`.
  - Only the CUDA libraries KataGo links (NVRTC, cuDNN 8 without its training parts) are installed on `nvidia/cuda` base.
  - KataGo uses Ollama's cuBLAS (`/usr/lib/ollama/cuda_v12`) through `katago.sh`, so the image holds one copy.
  - About 6.6 GB without the note model; qwen3:14b adds about 9 GB.
  - Ollama, copied from the `ollama/ollama` image without its CUDA 13 libraries, and the note model pulled into the image so a cold start
    doesn't download it. `--build-arg LLM_MODEL=` builds without it.
  - `docker-start.sh` starts Ollama, then the API on `$PORT`.
- Measured on Cloud Run, L4, asia-southeast1, 8 vCPU and 32 GiB, 12 Dec 2026 (145-move game, both sides, with notes):
  - Image 11.6 GB compressed with qwen3:14b; Cloud Build took 16 minutes.
  - Cold start to a healthy `/health`: 20 s.
  - Review: 9.4 min. KataGo's first pass 16 s, the other engine steps about 1 min, notes about 5.7 min, summaries about 1.5 min.
  - GPU services keep the instance (and its bill) running while idle until Cloud Run scales it down, about 15 min here,
    so the worker should be a Cloud Run job that exits when the review is done.

## Local Development

- Run from `services/review/`.
- Managed with uv: `pyproject.toml` lists the packages, `uv.lock` pins them, `.python-version` pins Python 3.14, the same as the detection service; the container uses it too.
- `uv sync` installs Python 3.14 and the packages into `.venv`; uv uses only its own Python, never a system or conda one.
- `uv run pytest`
  - Pure-Python tests; no KataGo needed.
- Settings for a Mac go in a gitignored `services/review/.env` (KataGo's config and network paths; see `goreport/settings.py`).
- `uv run --env-file .env python -m goreport review <file.sgf>` runs a review.
- `uv run --env-file .env uvicorn app.main:app --port 8080` serves the API.

## CI

- `.github/workflows/ci-review.yml` runs on pull requests that touch `services/review/`.
  - `pytest`.
  - `image`: builds the container without the note model, starts it and checks `/health`, Python, Ollama and KataGo's files (no GPU on the runner).

## Licences

- `services/review/THIRD_PARTY_NOTICES.md`
  - Kifu-Sensei (MIT), ported in `goreport/kifusensei/`.
  - KataGo Neural Network License for the `kata1` network and the Human SL network.
