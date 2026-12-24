#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_ROOT"

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  cp .env.example .env
fi

if [ -x ".venv/bin/uvicorn" ]; then
  UVICORN="$PROJECT_ROOT/.venv/bin/uvicorn"
elif [ -x "../staging/test_venv/bin/uvicorn" ]; then
  UVICORN="$(cd "$PROJECT_ROOT/../staging/test_venv/bin" && pwd)/uvicorn"
else
  UVICORN="$(command -v uvicorn || true)"
fi

if [ -z "$UVICORN" ]; then
  echo "uvicorn not found. Run: python3 -m venv .venv && source .venv/bin/activate && pip install -r backend/requirements.txt"
  exit 1
fi

echo "Starting Medical AI 2.0 (SUB ROSA) at http://127.0.0.1:8000"
cd "$PROJECT_ROOT/backend"
exec "$UVICORN" app.main:app --host 127.0.0.1 --port 8000 --reload
