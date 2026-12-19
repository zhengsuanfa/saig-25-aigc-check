#!/usr/bin/env bash
# Foreground isolated TEST stack for Playwright: API on 9125 + worker, YINHE_ENV=test,
# fresh data dir backend/.test-data/e2e (wiped on every start). Never touches dev data.
set -euo pipefail
source "$(dirname "$0")/_env.sh"
export YINHE_ENV=test
export YINHE_DATA_DIR="$BACKEND/.test-data/e2e"
# The default test stack never sees SAIG credentials (no paid calls in test-all / E2E): backend/.env is not
# loaded and SAIG_* are cleared. Only scripts/test-real.sh opts in with SAIG_REAL=1.
if [ "${SAIG_REAL:-0}" = "1" ]; then
  export YINHE_ENV_FILE="$BACKEND/.env"
else
  export YINHE_ENV_FILE="$RUN/no-such.env"
  for v in $(env | grep -o '^SAIG_[A-Z_]*' || true); do unset "$v"; done
fi
export YINHE_SESSION_RATE_PER_MIN="${YINHE_SESSION_RATE_PER_MIN:-120}"
PORT="${TEST_API_PORT:-9125}"
rm -rf "$YINHE_DATA_DIR"; mkdir -p "$YINHE_DATA_DIR"
cd "$BACKEND"
"$PY" -m app.cli migrate
"$PY" -m app.worker > "$RUN/worker-e2e.log" 2>&1 &
W=$!
"$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --log-level warning &
U=$!
trap 'kill $W $U 2>/dev/null; wait $W $U 2>/dev/null' EXIT INT TERM
wait $U
