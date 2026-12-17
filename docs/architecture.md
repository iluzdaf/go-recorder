# Architecture

## Stack

- Next.js 16.
- React 19.
- Strict TypeScript.
- Tailwind CSS.
- Vitest.
- Firestore (`@google-cloud/firestore`).
- `@sabaki/shudan`.
- `@sabaki/go-board`.

## Routes

- `/`
  - Creates local games from setup details.
  - Creates blank board drafts.
- `/games`
  - Redirects to `/`.
- `/games/[slug]`
  - Records a local game.
- `/drafts/[slug]`
  - Edits a local board position or variation draft.
- `/shares/[slug]`
  - Displays an immutable shared position.
- `/api/shares`
  - Creates shares.
- `/api/shares/[slug]`
  - Looks up shares.
- `/api/detect-board`
  - Proxies board-image detection to the external detection service.
  - Reads `DETECTION_SERVICE_URL` and forwards the shared secret `DETECTION_API_KEY` as an `X-API-Key` header.
  - Both env vars are server-side only and never sent to the browser.
- `/api/detect-corners`
  - Proxies automatic corner estimation to the detection service (same env vars and header).
  - Returns suggested corner points or `null`; the corner-marking UI snaps handles to them unless the user has already adjusted.
- `/shares/[slug]/opengraph-image`
  - Renders share previews.
- `/admin`
  - The owner's review queue: shared games not yet approved for a review, newest first, each with Approve. There is no decline.
  - This month's spend against the cap, the pause switch, and the recent review runs with their status, note writer
    and cost. A review whose latest run has ended has "Review again", which starts a new run and keeps the earlier
    ones.
  - "Made by an older version" lists every review whose latest run was made by a different version of the review job
    than the one it last recorded (`review_settings/pipeline`), and Recent reviews marks them "Newer version
    available". Nothing reruns by itself. A run from before versions were recorded counts as older; nothing is marked
    until the job has run once with this code.
  - Off (404) unless `OWNER_KEY` is set; shows only an owner-key form until the device is unlocked.
  - Not indexed by search engines.
- `/api/admin/session`
  - Checks the owner key and sets the `go_owner` cookie (HttpOnly, SameSite=Strict, a year): a value derived from the key, never the key (`lib/ownerAuth.ts`).
- `/api/admin/reviews`
  - Approves a review, or a new run of one: saves the game as SGF in `reviews/<slug>` with a new run and starts the review job unless one is running (`lib/reviewJob.ts`).
  - Refused without the owner cookie, while paused, for games under 30 moves, while the game's latest run is still waiting or running, and once the month's cap is reached (`lib/reviewBudget.ts`).
- `/api/admin/settings`
  - The pause switch (`review_settings/main`); owner only.
- `/api/shares/[slug]/review`
  - A shared game's review as far as it has got: its latest run (or the one `?run=` names, for comparing runs by hand), with the list of runs (date, status, note writer), status and parts, never the SGF, cost or error text; 404 when there is none.
- `/api/shares/[slug]/variations`
  - The variations shared from this game (`parent_share_slug`), each with its slug, the move it branches after and its own moves; each branches where its moves first leave the game's, at or before the move it was made from, since one made inside a review line records a later move; ones with another board or setup are left out (`lib/sharedVariations.ts`).
- `/changelog`
  - Displays release notes.
- `/privacy`
  - Displays the in-app privacy policy and share-retention notice.

## Data Model

- `components/types.ts`
  - Contains core shared types.
- `LocalGameRecord`
  - Represents a game being recorded in browser storage.
- `LocalDraftRecord`
  - Represents a board position or variation being edited in browser storage.
  - Uses `draftKind` with `"board"` or `"variation"`.
  - Can include `parentShareSlug`, `baseMoveCount`, and `positionView`.
- `LocalEditableRecord`
  - Union of local games and local drafts.
- `ShareRecord`
  - Immutable Firestore document in the `shares` collection, keyed by slug (`lib/shareStore.ts`).
  - Created server-side only; the browser never talks to Firestore.
  - Game shares carry the local game's random id (`source_record_id`) so re-shares of one edited game group together in the review queue; the share API never returns it.
- Review queue (`lib/reviewQueue.ts`)
  - Game shares of at least 30 moves, newest version per game, newest first, until any version is approved.
  - Reviews live in the `reviews` collection, one document per share slug.
- Share page review (`components/ShareReviewPanel.tsx`, `lib/shareReviewView.ts`)
  - The Details window has a Review tab: "not reviewed", then a waiting or progress message (parts ready out of 10) while the review runs, and each player's accuracy, moves by quality (count and share), win chance, summary and what went well. Habits across games belong to the report card, not a single game's review. The key moments are on the board itself (below).
  - While the review runs, the page fetches it again every 15 s, so parts appear as the job writes them.
  - The tab always shows the review's latest run. Earlier runs are kept (`docs/firestore.md`); their lines are in
    Details → Variations (below).
- Share page game tree (`lib/reviewTree.ts`, `lib/treeLayout.ts`, `components/ReviewTreeOverlay.tsx`)
  - The board walks a game tree (`@sabaki/immutable-gametree`): the shared moves, plus, for the player picked in the Review tab, each key moment's better line (branching before the move played) and what the move played allows (branching after it). Moves carry SGF properties: `N` for a moment's title, `C` for a comment, `LB` for labels on points (shown on that move only, e.g. numbers for earlier moves a comment names), so games with their own variations, comments and labels can use the same tree.
  - Both lines carry the moment's title; blue is the better line, orange what the move played allows.
  - The moment's note is split by sentence (`placeNote`): a sentence that names numbered line moves ("1 at Q8", "2 at P2", "(second board)" for the line after the move) shows on the last of those moves in that line, where its numbers are on the board; "After <move played>" starts the part for the orange line; other sentences follow the one before, and the first ones stay on the move played.
  - |< and >| stop at the start, that player's key moments and the end; < and > step along the current line, into a variation and back out.
  - The comment card (title and comment, ⌄ to hide the comment) and the tree strip sit below the board, just above the navigation bar, or to its right when the area is wide enough (landscape). Below the board they keep their height free (`reservedBottom` in `useBoardGeometry`), so the board moves up and nothing covers it. The strip only shows where you are and scrolls itself; it takes no taps. Both show as soon as the game is there (the tree as the game's own line at first), and below the board the card always keeps one height ("Move N" when there is nothing to say), so the board doesn't move as the review and variations load or as you step; ⌄ shrinks it to its title. Each branch takes the first free row below its parent.
  - The navigation bar's Next variation button (`nextLine`) cycles through the lines at a game move: the move, the lines played instead of it (the better line, shared variations), then the lines after it (what the move allows), and back to the game. From inside a line it moves to the next line beside it.
  - Tapping the board in a review variation starts a new variation draft from that position, as on the game.
  - Variations shared from the game appear as grey branches that follow any moves already in the tree (the game's, a review line's, another shared variation's) and branch where they differ; Next variation reaches lines that branch off other lines too.
  - Which variations show (`lib/variationList.ts`, `components/VariationList.tsx`):
    - At each move the tree shows the review's lines and only the newest two shared variations (`SHARED_PER_MOVE`). On a game move where more were shared, the comment card has "N more variations here", which adds the rest at that move until the page closes.
    - Details → Variations groups the variations by the move they belong to (played instead of it, or after it for "what the move allows"): the review's lines for the player picked in the Review tab first, then shared ones newest first, each with an eye button to hide it from the tree or show it again and a link to its own page. Moves with more than two shared ones have "Show N more in the tree" / "Show fewer in the tree".
    - With both kinds present, two switches at the top hide everything the review made or everything people shared. A hidden line stays listed so it can be shown again; a hidden review line keeps the moment's title and comment on the game move.
    - The choice is kept on this device per game, in local storage under `go-recorder:variation-view:<slug>` (read after the page mounts; a missing or broken value means everything shows).
  - The review's lines are saved as shared variations of the game too (`lib/reviewLineShares.ts`), the first time `GET /api/shares/[slug]/variations` runs after a review finishes, so reviews done earlier get them as well. Each has its own page, where its moves are numbered from 1 and carry the moment's title and the line's comments (`ownLine` in `buildReviewTree`). After a rerun, the earlier run's lines are marked `replaced`, and old links keep working. Details → Variations lists them after the latest run's lines at each move ("From an earlier review" and its date, a faded dot), hidden from the tree until the viewer shows one with its eye button; a shown one is drawn grey, like a shared variation, and the "From the review" switch hides them too (`earlierReviewLinesOf`, `earlierLinesInTree`). The game's tree still draws the lines from the review parts, which match the latest run. A shared variation's Details → Share tab has "Go to the original game". Details tabs scroll by swiping although they sit over the board. The Review tab is only on shared games, not on shared drafts or variations.

## Local Recording

- `app/page.tsx`
  - Starts local game and draft creation.
- `lib/localGameSetup.ts`
  - Handles initial game configuration.
- `lib/localGames.ts`
  - Handles browser-local CRUD.
  - Uses the `go-recorder:local-game:` storage key prefix.
- `lib/localGameView.ts`
  - Creates loaded local game view state.
- `lib/localEditableSave.ts`
  - Saves local editable records.
- `app/games/[slug]/page.tsx`
  - Loads the local game recording route.
- `components/GoBoard.tsx`
  - Orchestrates game recording UI.
- `components/RecorderActionBar.tsx`
  - Provides recorder board controls.

## Draft Editing

- `components/DraftGoBoard.tsx`
  - Orchestrates draft board and variation editing UI.
- `components/DraftBoardLoader.tsx`
  - Loads draft route state.
- `components/DraftBoardActionBar.tsx`
  - Provides draft controls.
- `lib/boardDraft.ts`
  - Contains board-position draft state helpers.
- `lib/variationDraft.ts`
  - Contains variation editing behavior on top of a base game.

## Draft From Image

- `components/ImageDraftCreator.tsx`
  - Overlay flow: upload an image, mark the four board corners, detect, and open the resulting draft.
- `lib/imageCorners.ts`
  - Corner-handle geometry and display-to-natural-pixel scaling.
- `lib/detectBoardClient.ts`
  - Posts the image and corners to `/api/detect-board`.
- `lib/boardDetection.ts`
  - Detection result type and runtime validator.
- `lib/boardDetectionDraft.ts`
  - Converts a detection result into a normal board draft input.
- The detection service itself lives in `services/detection/` (separate backend boundary).

## Share Viewing

- `components/ShareGoBoard.tsx`
  - Orchestrates immutable share viewing UI.
- `components/ShareBoardLoader.tsx`
  - Loads share route state.
- `components/ShareBoardActionBar.tsx`
  - Provides share viewer controls.
- `components/ShareMenu.tsx`
  - Displays share creation and share-link controls.
- `lib/shareClient.ts`
  - Converts a local record to share input.
  - Posts to `/api/shares`.
- `lib/shareMenu.ts`
  - Contains share menu helper logic.
- `lib/sharePresentation.ts`
  - Contains share titles and descriptions.
- `lib/shareBoardView.ts`
  - Contains share board view helpers.
- `lib/shareBoardState.ts`
  - Contains share board state helpers.
- `lib/shareFinalPosition.ts`
  - Derives the final position saved with each share.
- `lib/shareFork.ts`
  - Forks a share into a new draft.
- `lib/shareValidation.ts`
  - Validates incoming share payloads on the server.
- `lib/shareView.ts`
  - Contains share page rendering helpers.

## Core Go Logic

- `lib/gameLogic.ts`
  - Handles board size, handicap setup, and `GameState` validation.
- `lib/gameReplay.ts`
  - Replays moves and computes board positions.
- `lib/gameEdits.ts`
  - Applies corrections to recorded moves.
- `lib/gameCorrectionUi.ts`
  - Contains placement zoom and stone-correction UI math.
  - Covered by `tests/gameCorrectionUi.test.ts`.

## Board Geometry And Controls

- `lib/boardGeometry.ts`
  - Contains board coordinate and geometry math.
- `components/useBoardGeometry.ts`
  - Measures live board geometry.
- `lib/actionBarDrag.ts`
  - Contains action bar drag math.
- `components/useActionBarDrag.ts`
  - Handles action bar drag behavior.
- Shared board UI should be deduped when recorder, draft, and share views differ only by small behavior flags.

## Styling

- `app/goban-overrides.css`
  - Contains Shudan and goban theme overrides.
- `app/shares/[slug]/opengraph-image.tsx`
  - Must stay visually aligned with live share captions and final-position behavior.

## Board Detection Service

- `services/detection/`
  - Standalone FastAPI + OpenCV service, deployed separately on Cloud Run.
  - A new backend boundary; not part of the Next.js app or Firestore.
  - Stateless: uploaded images are processed in memory and never stored or logged.
- Contract:
  - `POST /detect` accepts `multipart/form-data` with an `image` file and a `corners` JSON field (4 points, TL/TR/BR/BL).
  - Returns `boardSize` (auto-detected 9/13/19), `setupStones`, optional `positionView`, and `confidence`.
  - Response field names mirror `components/types.ts` so the result maps onto a board draft.
  - `GET /health` for readiness probes.
- The Next.js app reaches the service through a server-side proxy route (added with the draft-from-image frontend).
- See `docs/detection-service.md` for the full contract, auth, detection approach, and deploy.

## Game Review Service

- `services/review/`
  - Python package `goreport`: KataGo-based game review pipeline (analysis, move labels, key moments, group safety, sente and gote, written notes).
  - Planned as a FastAPI service on Cloud Run with an L4 GPU, deployed separately like the detection service.
  - Separate from the detection service: needs a GPU and runs for minutes in the background, while detection answers in seconds on a CPU.
  - Runs as a Cloud Run job (`REVIEW_MODE=job`, `app/job.py`): an approval starts an execution, which runs every approved review one after another and exits, so nothing is billed while idle.
  - Each review part is uploaded to the run's document (`reviews/<slug>/runs/<run>`) as soon as goreport writes it, so the shared page fills in step by step.
  - A run saves its working folder in `reviews/<slug>/step_cache`, so "Review again" only redoes the steps whose code, settings or inputs changed.
  - A new backend boundary; the app only starts the job (Cloud Run Admin API) and reads Firestore.
- The same image also serves `POST /review` and `GET /health` (FastAPI) for local runs and tests.
- See `docs/review-service.md` for status, local development, CI and licences.

## Copy And Changelog

- `lib/messages/en.json`
  - Contains user-facing UI strings.
- `content/changelog/en.json`
  - Contains user-facing release notes.
- Copy changes should usually update both files when behavior changes are user-facing.
