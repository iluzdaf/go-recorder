# Firestore

## Shares

- Shares live in Firestore (Google Cloud project `cogent-silicon-274007`, database `(default)`, `asia-southeast1`).
- One document per share in the `shares` collection, keyed by slug: `lib/shareStore.ts`.
  - Fields use the snake_case names of `ShareRow` (`source_kind`, `board_size`, `black_player_name`, ...).
  - `game_state_json` and `final_position_json` hold JSON text: Firestore can't store an array inside an array, and a final position is `number[][]`.
  - `created_at` is a Firestore timestamp; it reads back as an ISO string.
- Game shares also store `source_record_id` (the local game's random id, kept out of the share API's response) and `move_count`.
- Shared variations store `parent_share_slug` and `base_move_count`; a game's variations are read with one equality query on `parent_share_slug` (single-field index).
- The review's lines are shared variations too (`lib/reviewLineShares.ts`), with `made_by: "review"`, `review_run` (the review's `finished_at`), `review_side`, `review_move`, `line_kind` (`better` or `after`), `title`, `comments` (one per line move, `""` for none) and `replaced` (set when a later run's lines are saved). Their slug is a hash of the game, run, player, moment and line.
- Reviews live in `reviews`, one document per share slug (`lib/reviewStore.ts`, `services/review/app/job.py`). Each
  approval, the first or a "Review again", is a run of the review, and every run is kept:
  - `reviews/<slug>`: `sgf` (the game, saved at approval), `source_record_id`, `decided_at` (the latest approval),
    `latest_run`, `runs.<run>` (a summary of each run: `status`, `decided_at`, `started_at`, `finished_at`,
    `cost_usd`, `writer`, `version`), `status` (the latest run's: the job looks for `approved` here), and `lines_run`: the run
    whose lines are saved as shared variations of the game.
  - `reviews/<slug>/runs/<run>`: that run's `status`, times, `run_seconds`, `cost_usd` (run time × the job's hourly
    price), `error`, `writer`, `made_by` (the note writer and each pipeline step's code hash and settings) and
    `parts.<B|W>.<overview|moments|groups|sente|summary>`: each review part as JSON text, written as the job goes.
  - `reviews/<slug>/step_cache`: the review's working folder after its last run, gzipped tar in chunks under 1 MiB
    (`0`, `1`, ...) and an `index` (`chunks`, `bytes`, `saved_at`), written last. The next run starts from it, so only
    changed steps are redone (`docs/review-service.md`). It holds the game's moves and analysis, no player data beyond
    what the review already stores.
  - A run's id is its approval time (`20261217T080000000Z`), so ids sort by time.
  - `status`: `approved` (waiting for the job), `running`, `done` or `failed`. A review whose latest run is waiting or
    running can't be approved again.
  - A review approved before runs existed has no `latest_run`: its one run (`legacy`) is the review document itself,
    with the fields above on it. A "Review again" copies it to `runs/legacy` before starting the new run.
  - The monthly spend adds up every run's cost, so a rerun no longer replaces the earlier run's cost.
- `review_settings/main` holds the pause switch (`paused`).
- `review_settings/pipeline` is written by the review job each time it starts: `version` (a 12-character hash of the
  note writer and every step's code hash and settings), `writer`, `steps` and `updated_at`. Each run stores the
  `version` it was made with, and `/admin` compares the two.
- Shares are immutable: `insertShare` uses `create`, which fails rather than overwrite an existing slug. The one change made later is `replaced` on a review line.
- Only the server talks to Firestore (`app/api/shares`, the share page, its preview image). The browser never does, so no security rules open the database to clients.

## Client and credentials

- `lib/firestore.ts` builds one client per server process.
  - `FIRESTORE_EMULATOR_HOST` set: the emulator, no credentials (gRPC; over REST the client still asks for credentials).
  - On Vercel: Vercel's OIDC token is exchanged for Google credentials through Workload Identity Federation, so no service-account key is stored anywhere.
  - Otherwise: Application Default Credentials (`gcloud auth application-default login` on a Mac).
- Environment variables:
  - `GCP_PROJECT_ID` (required).
  - `FIRESTORE_DATABASE_ID` (optional, default `(default)`).
  - On Vercel: `GCP_PROJECT_NUMBER`, `GCP_WORKLOAD_IDENTITY_POOL_ID`, `GCP_WORKLOAD_IDENTITY_POOL_PROVIDER_ID`, `GCP_SERVICE_ACCOUNT_EMAIL`.
- The service account has only the Firestore user role (`roles/datastore.user`).

## Local

- `pnpm services:start` runs the Firestore emulator in Docker on `127.0.0.1:8085`, with project `demo-go-recorder`.
- Emulator data lives only in its container and is gone after `pnpm services:stop`.
- E2E (`pnpm test:e2e`, and CI on pushes to `main`) uses the same emulator.

## Safety

- Do not change or delete hosted Firestore data by hand or from a script without the owner's go-ahead.
- No schema migrations: a new field is added by the code that writes it, and readers treat it as optional.
