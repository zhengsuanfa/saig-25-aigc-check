#!/usr/bin/env bash
# Start API (8125), worker and frontend (5125) in the background (dev env).
# Logs: .run/*.log   PIDs: .run/*.pid   Stop with scripts/stop.sh
set -euo pipefail
source "$(dirname "$0")/_env.sh"
ENVN="${YINHE_ENV:-dev}"
API_PORT="${API_PORT:-8125}"; WEB_PORT="${WEB_PORT:-5125}"
for p in "$API_PORT" "$WEB_PORT"; do
  if ! port_free "$p"; then echo "port $p is already in use (run scripts/stop.sh, or free it)"; exit 1; fi
done
# SAIG key: backend/.env (git-ignored) or the environment. If neither has one and both
# SAIG_KEYCHAIN_SERVICE and SAIG_KEYCHAIN_ACCOUNT are set, try that macOS keychain item silently;
# if either is unset the keychain is skipped. On failure SAIG simply stays "未配置". The value is never echoed.
if [ -z "${SAIG_API_KEY:-}" ] && ! grep -q '^SAIG_API_KEY=..*' "$BACKEND/.env" 2>/dev/null \
   && [ -n "${SAIG_KEYCHAIN_SERVICE:-}" ] && [ -n "${SAIG_KEYCHAIN_ACCOUNT:-}" ]; then
  set +x
  if k="$(security find-generic-password -s "$SAIG_KEYCHAIN_SERVICE" -a "$SAIG_KEYCHAIN_ACCOUNT" -w 2>/dev/null)" && [ -n "$k" ]; then export SAIG_API_KEY="$k"; fi
  unset k
fi
cd "$BACKEND"
YINHE_ENV="$ENVN" "$PY" -m app.cli migrate
YINHE_ENV="$ENVN" nohup "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" > "$RUN/api-$ENVN.log" 2>&1 &
echo $! > "$RUN/api-$ENVN.pid"
YINHE_ENV="$ENVN" nohup "$PY" -m app.worker > "$RUN/worker-$ENVN.log" 2>&1 &
echo $! > "$RUN/worker-$ENVN.pid"
cd "$FRONTEND"
VITE_PORT="$WEB_PORT" VITE_API_PROXY_TARGET="http://127.0.0.1:$API_PORT" nohup npx vite --host 127.0.0.1 --port "$WEB_PORT" --strictPort > "$RUN/web-$ENVN.log" 2>&1 &
echo $! > "$RUN/web-$ENVN.pid"
wait_http "http://127.0.0.1:$API_PORT/api/v1/health" 60 || { echo "API failed to start, see $RUN/api-$ENVN.log"; exit 1; }
wait_http "http://127.0.0.1:$WEB_PORT/" 60 || { echo "web failed to start, see $RUN/web-$ENVN.log"; exit 1; }
for i in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:$API_PORT/api/v1/ready" | grep -q '"workerRunning":true'; then break; fi; sleep 1
done
echo "product : http://127.0.0.1:$WEB_PORT/"
echo "judge   : http://127.0.0.1:$WEB_PORT/judge"
echo "api     : http://127.0.0.1:$API_PORT/api/v1/health  /api/v1/ready  /api/v1/docs"
