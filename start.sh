#!/usr/bin/env bash
# Usage:
#   ./start.sh          set up (first run only) and start backend + frontend
#   ./start.sh test     run backend tests and frontend type check
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

find_python() {
  for candidate in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$candidate" >/dev/null 2>&1 &&
      "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
      echo "$candidate"
      return
    fi
  done
  echo "Python 3.10+ is required (try: brew install python@3.12)" >&2
  exit 1
}

setup() {
  if [ ! -x backend/.venv/bin/python ]; then
    echo "Creating Python virtual environment..."
    "$(find_python)" -m venv backend/.venv
    backend/.venv/bin/pip install --quiet --upgrade pip
    backend/.venv/bin/pip install --quiet -r backend/requirements.txt
  fi
  if [ ! -d frontend/node_modules ]; then
    command -v npm >/dev/null 2>&1 || { echo "Node.js 20+ is required (brew install node)" >&2; exit 1; }
    echo "Installing frontend dependencies..."
    (cd frontend && npm install --no-audit --no-fund)
  fi
  if [ ! -f .env ]; then
    cp .env.example .env
    echo "Created .env from .env.example (demo mode until SPOTIFY_CLIENT_ID is set)."
  fi
}

if [ "${1:-}" = "test" ]; then
  setup
  (cd backend && .venv/bin/python -m pytest -q)
  (cd frontend && npx tsc --noEmit)
  exit 0
fi

setup

cleanup() {
  trap - INT TERM EXIT
  kill 0 2>/dev/null || true
}
trap cleanup INT TERM EXIT

(cd backend && exec .venv/bin/uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 \
  --reload --reload-dir app) &
(cd frontend && exec npm run dev -- --clearScreen false) &

sleep 2
echo ""
echo "  Playlist Manager is running at http://127.0.0.1:5173"
echo "  (use 127.0.0.1, not localhost). Press Ctrl+C to stop."
echo ""
wait
