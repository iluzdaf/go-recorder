#!/bin/sh
# Ollama in the background (it writes the notes), then the API in the foreground.
set -e
ollama serve > /tmp/ollama.log 2>&1 &
for i in $(seq 1 30); do
  curl -sf "http://${OLLAMA_HOST}/api/version" > /dev/null && break
  sleep 1
done
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT}"
