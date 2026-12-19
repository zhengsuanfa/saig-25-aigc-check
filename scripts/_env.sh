# shellcheck shell=bash
# Shared paths for the 印核 scripts.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
RUN="$ROOT/.run"
PY="$BACKEND/.venv/bin/python"
export PATH="$HOME/.local/node/bin:$PATH"
mkdir -p "$RUN"

wait_http() { # url timeout_seconds
  local url="$1" t="${2:-60}" i=0
  until curl -fsS -o /dev/null "$url" 2>/dev/null; do
    i=$((i + 1)); if [ "$i" -ge "$((t * 2))" ]; then return 1; fi; sleep 0.5
  done
}

port_free() { ! lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }
