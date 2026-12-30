#!/usr/bin/env bash
# Web Intelligence — one-command local start.
# Usage:  ./run.sh            (port 8000)
#         PORT=9000 ./run.sh
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8000}"
PY="${PYTHON:-python3}"

if ! "$PY" -c "import fastapi, uvicorn, openpyxl" >/dev/null 2>&1; then
  echo "→ Installing dependencies from requirements.txt …"
  "$PY" -m pip install --quiet -r requirements.txt
fi

echo "→ Web Intelligence is starting on http://localhost:${PORT}"
exec "$PY" -m uvicorn app:app --host 0.0.0.0 --port "${PORT}"
