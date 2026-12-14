#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DETECTION_DIR="$REPO_ROOT/services/detection"
PID_FILE="$REPO_ROOT/.local-detection.pid"
LOG_FILE="$REPO_ROOT/.local-detection.log"

# Check Docker is available (required for the Firestore emulator)
if ! docker info > /dev/null 2>&1; then
  echo "Error: Docker is not running. Start Docker (or Colima) and retry."
  exit 1
fi

# Check detection service venv exists
if [ ! -f "$DETECTION_DIR/.venv/bin/python" ]; then
  echo "Error: Detection service venv not found."
  echo "Run from services/detection/:"
  echo "  uv sync"
  exit 1
fi

# Start the Firestore emulator (Google's gcloud image; it brings its own Java). Data lives only in the container.
echo "Starting the Firestore emulator..."
docker rm -f go-recorder-firestore > /dev/null 2>&1 || true
docker run -d --name go-recorder-firestore -p 127.0.0.1:8085:8085 \
  gcr.io/google.com/cloudsdktool/google-cloud-cli:emulators \
  gcloud emulators firestore start --host-port=0.0.0.0:8085 > /dev/null

echo "Waiting for the Firestore emulator..."
for i in $(seq 1 60); do
  if curl -sf http://127.0.0.1:8085/ > /dev/null 2>&1; then
    echo "Firestore emulator is up."
    break
  fi
  if [ "$i" -eq 60 ]; then
    echo "Error: the Firestore emulator did not start in time. Check: docker logs go-recorder-firestore"
    exit 1
  fi
  sleep 1
done

# Start detection service in background (no --reload so PID is stable)
echo "Starting detection service..."
"$DETECTION_DIR/.venv/bin/python" -m uvicorn app.main:app \
  --app-dir "$DETECTION_DIR" \
  --host 127.0.0.1 \
  --port 8000 \
  > "$LOG_FILE" 2>&1 &
echo $! > "$PID_FILE"

# Health-check detection service (up to 10 seconds)
echo "Waiting for detection service..."
for i in $(seq 1 10); do
  if curl -sf http://127.0.0.1:8000/health > /dev/null 2>&1; then
    echo "Detection service is up."
    break
  fi
  if [ "$i" -eq 10 ]; then
    echo "Error: Detection service did not start in time. Check $LOG_FILE"
    exit 1
  fi
  sleep 1
done

echo ""
echo "Local services are running:"
echo "  Firestore emulator: 127.0.0.1:8085"
echo "  Detection service:  http://127.0.0.1:8000"
echo ""
echo "Run the app: pnpm dev:local"
echo "Stop services: pnpm services:stop"
