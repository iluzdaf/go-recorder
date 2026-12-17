# Review Service

## Purpose

- Reviews shared games: win-chance chart, move labels, accuracy, key moments, groups left weak, sente and gote, and short written notes.
- Lives in `services/review/` as a Python package, `goreport`.
- A FastAPI service (`services/review/app/`), built as one container image for Cloud Run with an L4 GPU.
  - `GET /health`: 200 when KataGo's files are in place, else 503 naming what is missing.
  - `POST /review` with `{"sgf": "...", "side": "B" | "W" | null, "notes": true}`: reviews both players (or one side)
    and returns each side's parts. Needs `X-API-Key` when `REVIEW_API_KEY` is set, like the detection service.
  - One review at a time per instance; a review takes minutes and the caller waits. Used for local runs and tests.
- In production the same image runs as a Cloud Run job, `go-review`, `REVIEW_MODE=job` (`app/job.py`):
  - Deployed by `.github/workflows/deploy-review.yml` on every push to `main` that touches `services/review/`, or by
    hand from the Actions tab: tests, then a Cloud Build of the image (about 15 minutes), then `gcloud run jobs
    update go-review --image`. Only the image changes. Until it finishes, the job runs the previous code, so a review
    approved in that window can be handled by the old job.
  - The owner approves a game on go-recorder's `/admin`; that saves the game's SGF in Firestore (`reviews/<slug>`,
    status `approved`) as a new run of its review and starts an execution of the job unless one is already running.
    "Review again" on `/admin` starts another run of a game reviewed before; earlier runs are kept (`docs/firestore.md`).
  - The execution marks runs stuck in `running` for over 45 minutes as `failed`, then, until none is left or reviews
    are paused, claims the oldest approved review, runs both players' reviews with notes, and uploads every part to
    the run's `parts.<B|W>.<part>` within about 5 seconds of goreport writing it. It ends each run `done` or `failed`
    (with the error), with its run time, `cost_usd` = run time × `REVIEW_COST_PER_HOUR_USD` (default 1.25), and
    `made_by`: the note writer (such as "qwen3:8b via Ollama") and each pipeline step's code hash and settings, taken
    from goreport's run manifests before the job's disk is thrown away.
  - A rerun reuses the steps an earlier run of the same game did. Each review works in its own folder
    (`<data>/job/<slug>`); after a run the folder (KataGo's analysis, each step's outputs and run manifests, the notes
    cache, the estimated ranks) is saved gzipped in `reviews/<slug>/step_cache`, and the next run starts from it, so
    goreport's pipeline only redoes steps whose code, settings or inputs changed.
    - On the emulator, a 40-move game: first run 171 s; "Review again" from an empty disk with nothing changed 0 s;
      with a new note writer only notes, summary and themes ran, 13 s. The saved folder was about 0.1 MB.
    - A cache that can't be read is ignored (the run starts fresh), and a failed save only makes the next run slower.
  - Each time it starts, the job records its current version (`review_settings/pipeline`: a hash of the note writer
    and every step's code and settings), and each run stores the version it was made with, so `/admin` can list the
    reviews a rerun would change.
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
- Written notes and the summary come from a local model through Ollama (`goreport/llm.py`, default `qwen3:8b`).
  - Since the code writes the facts, the model only picks and orders them. On 5 games (35 notes, 3 runs each),
    qwen3:8b had as many final notes pass as qwen3:14b or more, in about 60% of the time; qwen3:32b was no better
    and twice as slow, and qwen3:4b fell back to plain notes more often (Dec 2026).
  - The code owns a note's facts (`goreport/note_facts.py`): every point and every claim about a move is a numbered
    sentence the code writes from the checked facts, such as "The better move is 1 at H15 on the top side: it cuts
    H16 off from J15."
    - The prompt lists those sentences, not the raw facts or the board, and a story for the kind of moment
      (`STORIES` in `goreport/coach_writer.py`).
    - The model answers with a plan and a lesson: fact numbers joined by a few words of its own, such as
      "[1] [5] It looks solid, but it is slow. [6] [12]". It uses 6 facts at most and must use the better move's.
    - The code puts the sentences in, and sets the numbered moves, marked points, outlined groups and shading from the
      facts used. A fact marked "must use" (the opponent's big mistake) goes first if the plan leaves it out.
    - The model's own words may name no points and no numbers. A sentence of its own that retypes a fact, runs on from
      one ("[6] cuts and protects"), or says what a move does (atari, capture, cut, connect, ladder, shape) is left
      out of the note and kept under `dropped`, with the plan, in the cached note.
    - A lesson over 12 words is replaced by the moment's own habit; a lesson that names points is sent back.
  - The whole note is still checked, and a failed check goes back to the model for another try.
    - Every point it names must be drawn, and every "N at X" must be the Nth move of a drawn line (`goreport/coach.py`).
    - What it says about the board must be true (`goreport/claims.py`): whose stones, which move puts stones in atari,
      captures, cuts, connects or starts a ladder (from each move's checked purposes), where on the board, and which
      board a move is on.
    - The lesson must be about something a move in this position does.
    - Each failed try is logged with its reasons.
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
  - About 6.6 GB without the note model; qwen3:8b adds about 5 GB.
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
