#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PID_FILE="$REPO_ROOT/.local-detection.pid"

# Stop detection service
if [ -f "$PID_FILE" ]; then
  PID=$(cat "$PID_FILE")
  if kill -0 "$PID" 2>/dev/null; then
    echo "Stopping detection service (PID $PID)..."
    kill "$PID"
  else
    echo "Detection service is not running."
  fi
  rm "$PID_FILE"
else
  echo "No detection service PID file found — already stopped?"
fi

# Stop the Firestore emulator (its data goes with the container)
echo "Stopping the Firestore emulator..."
docker rm -f go-recorder-firestore > /dev/null 2>&1 || echo "Firestore emulator is not running."

echo "Local services stopped."
