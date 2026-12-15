# Local dev environment — no secrets, all plain values.
# Run: pnpm dev:local
# Requires the Firestore emulator and detection service (pnpm services:start) to be running.

FIRESTORE_EMULATOR_HOST=127.0.0.1:8085
GCP_PROJECT_ID=demo-go-recorder
NEXT_PUBLIC_SITE_URL=http://localhost:3000
DETECTION_SERVICE_URL=http://localhost:8000
# Local-only owner key for the admin page (not a secret; production uses its own).
OWNER_KEY=local-owner-key-for-development-only-0000
