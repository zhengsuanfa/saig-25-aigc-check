#!/usr/bin/env bash
# One-time init: Python venv + locked deps, ExifTool (pinned, checksum-verified),
# npm ci, Playwright uses system Chrome, DB migration, .env files from examples.
set -euo pipefail
source "$(dirname "$0")/_env.sh"
echo "== backend venv"
[ -x "$PY" ] || /usr/bin/python3 -m venv "$BACKEND/.venv"
"$PY" -m pip install -q --upgrade pip
"$PY" -m pip install -q -r "$BACKEND/requirements.lock"
echo "== exiftool (independent metadata reader)"
"$ROOT/scripts/fetch_exiftool.sh"
echo "== frontend deps"
(cd "$FRONTEND" && npm ci --no-fund --no-audit)
[ -f "$BACKEND/.env" ] || cp "$BACKEND/.env.example" "$BACKEND/.env"
echo "== migrate dev database"
(cd "$BACKEND" && YINHE_ENV=dev "$PY" -m app.cli migrate)
echo "== warm OCR model"
(cd "$BACKEND" && "$PY" -c "from app.detect import ocr; print(ocr.model_ready())")
echo "setup done. Next: scripts/start.sh"
