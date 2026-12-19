#!/usr/bin/env bash
# Real retest: isolated stack on 9125 with the real OCR model and the real ExifTool reader; creates a judge demo space,
# runs every automatable case in cases.json, seals and scores blind-20 (local detection only), and prints each verdict.
# Then, only if SAIG is configured in backend/.env (git-ignored), the real SAIG part runs through our own API:
# ping + 1 vision second opinion + 1 review note = 3 billed calls (+1 unbilled GET /models), counted from responses.
# Set SAIG_REAL=0 to skip the paid part. Nothing here touches the dev database.
set -euo pipefail
source "$(dirname "$0")/_env.sh"
for p in 9125; do port_free "$p" || { echo "port $p busy"; exit 1; }; done
SAIG_REAL="${SAIG_REAL:-1}" "$ROOT/scripts/test-stack.sh" > "$RUN/test-real-stack.log" 2>&1 &
S=$!
cleanup() { kill "$S" 2>/dev/null || true; wait "$S" 2>/dev/null || true; }
trap cleanup EXIT
wait_http "http://127.0.0.1:9125/api/v1/health" 90
set +e
(cd "$BACKEND" && "$PY" -m tools.real_retest --api http://127.0.0.1:9125/api/v1) | tee "$RUN/test-real.txt"
rc=${PIPESTATUS[0]}
echo "real retest exit code: $rc (0 = every automatable case passed)"
src=0
if [ "${SAIG_REAL:-1}" = "1" ]; then
  echo; echo "== SAIG real (paid) =="
  (cd "$BACKEND" && "$PY" -m tools.saig_real --api http://127.0.0.1:9125/api/v1 --out "$ROOT/evidence/saig/test-real-saig.json") | tee "$RUN/test-real-saig.txt"
  src=${PIPESTATUS[0]}
  echo "SAIG real exit code: $src (0 = pass, 2 = blocked: not configured)"
  if [ "$src" -eq 0 ]; then
    cleanup; trap - EXIT
    echo; echo "== SAIG real chain in a real browser (judge page → our backend → SAIG; paid: 1 call) =="
    (cd "$FRONTEND" && npx playwright test -c playwright.real.config.ts) 2>&1 | tee "$RUN/test-real-saig-e2e.txt"
    src=${PIPESTATUS[0]}
    echo "SAIG browser chain exit code: $src"
  fi
fi
[ "$rc" -ne 0 ] && exit "$rc"
exit "$src"
