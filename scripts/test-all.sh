#!/usr/bin/env bash
# Full test run, all layers, isolated from dev data. Prints a per-layer summary and writes .run/test-all-summary.txt
# Layers: fixtures verify -> backend pytest (unit / integration / api) -> frontend typecheck+build -> Playwright E2E -> API examples
set -uo pipefail
source "$(dirname "$0")/_env.sh"
SUM="$RUN/test-all-summary.txt"; : > "$SUM"
fail=0
note() { echo "$*" | tee -a "$SUM"; }

note "== 1. fixtures: python3 tests/verify.py"
if (cd "$ROOT" && /usr/bin/python3 tests/verify.py); then note "fixtures: PASS"; else note "fixtures: FAIL"; fail=1; fi

for m in unit integration api; do
  note "== 2. backend pytest -m $m"
  out="$RUN/pytest-$m.log"
  (cd "$BACKEND" && YINHE_ENV=test "$PY" -m pytest -m "$m" -q -p no:cacheprovider > "$out" 2>&1); rc=$?
  note "backend[$m]: $(tail -1 "$out")"
  [ $rc -eq 0 ] || fail=1
done

note "== 3. frontend typecheck + build"
if (cd "$FRONTEND" && npx tsc --noEmit -p . && npx vite build --logLevel warn > "$RUN/vite-build.log" 2>&1); then note "frontend build: PASS"; else note "frontend build: FAIL"; fail=1; fi

note "== 4. Playwright E2E (system Chrome, API 9125 + worker + web 6125, fresh test data dir)"
for p in 9125 6125; do port_free "$p" || { note "port $p busy - stop the process using it first"; exit 1; }; done
(cd "$FRONTEND" && npx playwright test > "$RUN/e2e.log" 2>&1); rc=$?
note "e2e: $(grep -E '^\s+[0-9]+ (passed|failed|flaky|skipped)' "$RUN/e2e.log" | tr -s ' ' | tr '\n' ' ')"
[ $rc -eq 0 ] || fail=1

note "== 5. API examples against a fresh isolated stack"
TEST_API_PORT=9125 "$ROOT/scripts/test-stack.sh" > "$RUN/api-examples-stack.log" 2>&1 &
S=$!
if wait_http "http://127.0.0.1:9125/api/v1/health" 60 && API=http://127.0.0.1:9125/api/v1 "$ROOT/scripts/api-examples.sh" > "$RUN/api-examples.log" 2>&1 \
   && grep -q RIGHTS_NOT_CONFIRMED "$RUN/api-examples.log" && grep -q '"status": "match"' "$RUN/api-examples.log"; then
  note "api examples: PASS"
else note "api examples: FAIL (see .run/api-examples.log)"; fail=1; fi
kill $S 2>/dev/null; wait $S 2>/dev/null

note "== result: $([ $fail -eq 0 ] && echo ALL LAYERS PASSED || echo FAILURES - see .run/*.log)"
exit $fail
