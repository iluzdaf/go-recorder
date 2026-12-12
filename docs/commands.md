# Commands

## 1Password Setup (one-time)

- Install the [1Password CLI](https://developer.1password.com/docs/cli/get-started/) and sign in.
- Secrets live in the `Development` vault:
  - `go-recorder-local`: `DETECTION_API_KEY` (local/dev detection key)
  - `go-recorder-prod`: `SUPABASE_SERVICE_ROLE_KEY`, `DETECTION_API_KEY`, `SUPABASE_ACCESS_TOKEN`, `SUPABASE_DB_PASSWORD`
- Field names in 1Password must match the env var names exactly.
- Create local template files (gitignored; not in the repo):
  - `.env.app.local.tpl` — no secrets; all plain values:
    ```
    NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54321
    NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=<local anon key from npx supabase status>
    NEXT_PUBLIC_SITE_URL=http://localhost:3000
    DETECTION_SERVICE_URL=http://localhost:8000
    ```
  - `.env.app.prod.tpl`:
    ```
    NEXT_PUBLIC_SUPABASE_URL=https://kdzcrtneovamqrzgipvj.supabase.co
    NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=sb_publishable_bQ35lxoi09uvnx_VLonb0w_lmA7LpKd
    SUPABASE_SERVICE_ROLE_KEY=op://Development/go-recorder-prod/SUPABASE_SERVICE_ROLE_KEY
    NEXT_PUBLIC_SITE_URL=http://localhost:3000
    DETECTION_SERVICE_URL=https://go-board-detection-795978602142.asia-southeast1.run.app
    DETECTION_API_KEY=op://Development/go-recorder-prod/DETECTION_API_KEY
    ```
  - `.env.supabase-cli.tpl`:
    ```
    SUPABASE_ACCESS_TOKEN=op://Development/go-recorder-prod/SUPABASE_ACCESS_TOKEN
    SUPABASE_DB_PASSWORD=op://Development/go-recorder-prod/SUPABASE_DB_PASSWORD
    ```

## E2E Tests

- `pnpm test:e2e`
  - Starts local services, runs the Playwright E2E suite against Chromium, then stops services.
  - Requires Docker (or Colima) and the detection service venv (see Local Services section).
  - Runs automatically in CI on every push to `main` (not a merge gate).

## Local Services

- `pnpm services:start`
  - Starts local Supabase and the detection service.
  - Requires Docker (or Colima) to be running.
  - Requires the detection service venv to exist at `services/detection/.venv/` (see Detection Service section below).
  - Health-checks both services before returning.
  - After this, run `pnpm dev:local` to start the Next.js app.
- `pnpm services:stop`
  - Stops the detection service and local Supabase.

## Development

- `pnpm dev:local`
  - Starts Next.js against local Supabase using `.env.app.local.tpl`.
  - No secrets — all values are plain. Requires the local Supabase and detection service to be running.
- `pnpm dev:prod`
  - Starts Next.js against hosted Supabase with secrets injected via 1Password CLI.
  - Requires 1Password CLI signed in.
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

## Supabase CLI (hosted)

- `op run --env-file=.env.supabase-cli.tpl -- npx supabase <command>`
  - Runs any Supabase CLI command with `SUPABASE_ACCESS_TOKEN` and `SUPABASE_DB_PASSWORD` injected from 1Password.
  - Requires 1Password CLI signed in.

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
- See `docs/review-service.md` for status and the plan.

## Preferred Agent Checks

- Run `pnpm typecheck` for non-trivial TypeScript changes.
- Run focused `pnpm test -- <test-file>` targets for changed logic.
- Run focused ESLint targets for changed TypeScript and TSX files when practical.
- Run `git diff --check` before completing work.
- Do not block publish-only work on local visual validation.
