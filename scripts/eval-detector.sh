#!/usr/bin/env bash
# Independent hold-out evaluation of the explicit-label detector (fonts/seeds/phrasings differ from the dev set).
# The hold-out images are generated into backend/.test-data/holdout and scored once; review + failed stay in the denominator.
set -euo pipefail
source "$(dirname "$0")/_env.sh"
OUT="$BACKEND/.test-data/holdout"
rm -rf "$OUT"
cd "$BACKEND"
"$PY" -m tools.synth holdout "$OUT"
"$PY" -m tools.eval_detector "$OUT" | tee "$RUN/holdout-eval.txt"
