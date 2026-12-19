#!/usr/bin/env bash
# Stop the processes started by scripts/start.sh (only those, by PID file).
source "$(dirname "$0")/_env.sh"
ENVN="${YINHE_ENV:-dev}"
for name in web worker api; do
  f="$RUN/$name-$ENVN.pid"
  if [ -f "$f" ]; then
    pid="$(cat "$f")"
    if kill -0 "$pid" 2>/dev/null; then
      pkill -TERM -P "$pid" 2>/dev/null || true
      kill -TERM "$pid" 2>/dev/null || true
      for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.25; done
      kill -9 "$pid" 2>/dev/null || true
      echo "stopped $name ($pid)"
    fi
    rm -f "$f"
  fi
done
