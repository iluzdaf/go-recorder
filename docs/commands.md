# Commands

## 1Password Setup (one-time)

- Install the [1Password CLI](https://developer.1password.com/docs/cli/get-started/) and sign in.
- Secrets live in the `Development` vault:
  - `go-recorder-local`: `DETECTION_API_KEY` (local/dev detection key)
  - `go-recorder-prod`: `DETECTION_API_KEY`, `OWNER_KEY` (unlocks `/admin`; also set in Vercel)
- Field names in 1Password must match the env var names exactly.
- Create local template files (gitignored; not in the repo):
  - `.env.app.local.tpl` — no secrets; all plain values:
    ```
    FIRESTORE_EMULATOR_HOST=127.0.0.1:8085
    GCP_PROJECT_ID=demo-go-recorder
    NEXT_PUBLIC_SITE_URL=http://localhost:3000
    DETECTION_SERVICE_URL=http://localhost:8000
    OWNER_KEY=local-owner-key-for-development-only-0000
    ```
  - `.env.app.prod.tpl`:
    ```
    GCP_PROJECT_ID=cogent-silicon-274007
    NEXT_PUBLIC_SITE_URL=http://localhost:3000
    DETECTION_SERVICE_URL=https://go-board-detection-795978602142.asia-southeast1.run.app
    DETECTION_API_KEY=op://Development/go-recorder-prod/DETECTION_API_KEY
    ```

## E2E Tests

- `pnpm test:e2e`
  - Starts local services, runs the Playwright E2E suite against Chromium, then stops services.
  - Requires Docker (or Colima) and the detection service venv (see Local Services section).
  - Runs automatically in CI on every push to `main` (not a merge gate).

## Local Services

- `pnpm services:start`
  - Starts the Firestore emulator (Docker, Google's `google-cloud-cli:emulators` image) and the detection service.
  - Requires Docker (or Colima) to be running.
  - Requires the detection service venv to exist at `services/detection/.venv/` (see Detection Service section below).
  - Health-checks both services before returning.
  - After this, run `pnpm dev:local` to start the Next.js app.
- `pnpm services:stop`
  - Stops the detection service and the Firestore emulator; emulator data is not kept.

## Development

- `pnpm dev:local`
  - Starts Next.js against the Firestore emulator using `.env.app.local.tpl`.
  - No secrets — all values are plain. Requires the emulator and detection service to be running.
- `pnpm dev:prod`
  - Starts Next.js against the hosted Firestore with secrets injected via 1Password CLI.
  - Requires 1Password CLI signed in and `gcloud auth application-default login` (Firestore uses your Google login).
- `pnpm dev`
  - Starts Next.js with webpack (used by Vercel and CI; requires env vars to be set externally).
- `pnpm build`
  - Builds the production app with webpack.

## Verification

- `pnpm typecheck`
  - Runs `tsc --noEmit`.
- `pnpm typecheck:clean`
  - Removes `.next`, runs `pnpm build`, then runs `pnpm typecheck`.
  - Use when stale generated `.next` type files are suspected.
- `pnpm test`
  - Runs Vitest.
- `pnpm test -- <test-file>`
  - Runs a focused Vitest target.
- `pnpm lint`
  - Runs ESLint.
  - Can be an unreliable local signal in some sessions.
  - If it hangs, report that and rely on `pnpm typecheck`, focused tests, and `git diff --check`.
- `git diff --check`
  - Checks for whitespace errors.

## Detection Service (Python)

- Run from `services/detection/`.
- `uv sync`
  - Installs Python 3.14 (from `.python-version`) and the locked runtime and test dependencies into `.venv`.
- `uv run pytest`
  - Runs the detection service test suite.
- `uv run uvicorn app.main:app --reload`
  - Serves the detection service locally.
- See `services/detection/README.md` for the contract and Cloud Run deploy steps.

## Review Service (Python)

- Run from `services/review/`.
- `uv sync`
  - Installs Python 3.14 (from `.python-version`) and the locked dependencies into `.venv`.
- `uv run pytest`
  - Runs the review service test suite.
- `uv run --env-file .env python -m goreport review <file.sgf>`
  - Reviews a game; needs KataGo, its networks and Ollama. Settings: `goreport/settings.py`.
- `uv run --env-file .env uvicorn app.main:app --port 8080`
  - Serves `POST /review` and `GET /health`.
- `docker build --build-arg LLM_MODEL= -t review .`
  - Builds the container without the note model, as CI does.
- `GOREPORT_DATA_DIR=<new folder>` on any of these
  - Starts from no cached notes, so every note is written again.
- See `docs/review-service.md` for status and the plan.

## Full Review Locally (emulator)

- Shares a game, approves its review and runs the review job, all on the Mac, against the Firestore emulator.
- Needs Docker (Colima), the 1Password CLI (`dev:local` runs through `op run`, though its file holds no secrets),
  KataGo and Ollama as for the review service, and `uv sync` in both `services/detection/` and `services/review/`
  (a fresh worktree has neither `.venv`).
- `pnpm services:start`, then `pnpm dev:local`.
- Share a game from the local app (there is no SGF import yet; a game can also be posted to `/api/shares`).
- Open `/admin`, unlock it with the local `OWNER_KEY` and approve the game.
  - Locally `REVIEW_JOB_NAME` is unset, so the review waits as approved.
- Run the job by hand from `services/review/`:
  - `FIRESTORE_EMULATOR_HOST=127.0.0.1:8085 GCP_PROJECT_ID=demo-go-recorder REVIEW_MODE=job GOREPORT_DATA_DIR=data-job uv run --env-file .env python -m app.job`
  - It claims the approved review, uploads each part as it is written and ends it `done` (about 20 minutes for 145 moves on a Mac Studio).
- Open the share page and watch the Review tab fill in.
- `pnpm services:stop` when done; the emulator keeps no data.

## Preferred Agent Checks

- Run `pnpm typecheck` for non-trivial TypeScript changes.
- Run focused `pnpm test -- <test-file>` targets for changed logic.
- Run focused ESLint targets for changed TypeScript and TSX files when practical.
- Run `git diff --check` before completing work.
- Do not block publish-only work on local visual validation.
