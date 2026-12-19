#!/usr/bin/env bash
# Real-engine retest (no external/paid services exist for this tool): isolated stack on 9125 with the real OCR model
# and the real ExifTool reader; creates a judge demo space, runs every automatable case in cases.json, seals and scores
# blind-20, and prints each verdict. Nothing here touches the dev database.
set -euo pipefail
source "$(dirname "$0")/_env.sh"
for p in 9125; do port_free "$p" || { echo "port $p busy"; exit 1; }; done
"$ROOT/scripts/test-stack.sh" > "$RUN/test-real-stack.log" 2>&1 &
S=$!
cleanup() { kill "$S" 2>/dev/null || true; wait "$S" 2>/dev/null || true; }
trap cleanup EXIT
wait_http "http://127.0.0.1:9125/api/v1/health" 90
set +e
(cd "$BACKEND" && "$PY" -m tools.real_retest --api http://127.0.0.1:9125/api/v1) | tee "$RUN/test-real.txt"
rc=${PIPESTATUS[0]}
echo "real retest exit code: $rc (0 = every automatable case passed)"
exit "$rc"
