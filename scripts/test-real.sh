#!/usr/bin/env bash
# Real-engine retest (no external/paid services exist for this tool): isolated stack on 9125 with the real OCR model
# and the real ExifTool reader; creates a judge demo space, runs every automatable case in cases.json, seals and scores
# blind-20, and prints each verdict. Nothing here touches the dev database.
set -euo pipefail
source "$(dirname "$0")/_env.sh"
for p in 9125; do port_free "$p" || { echo "port $p busy"; exit 1; }; done
"$ROOT/scripts/test-stack.sh" > "$RUN/test-real-stack.log" 2>&1 &
S=$!
trap 'kill $S 2>/dev/null; wait $S 2>/dev/null' EXIT
wait_http "http://127.0.0.1:9125/api/v1/health" 90
cd "$BACKEND" && "$PY" -m tools.real_retest --api http://127.0.0.1:9125/api/v1 | tee "$RUN/test-real.txt"
