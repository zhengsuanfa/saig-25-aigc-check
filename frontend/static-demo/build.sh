#!/bin/bash
# Build the public static demo into frontend/dist-demo (needs static-demo/out from export.mjs).
# The normal build (`vite build` → dist/) and test-all are untouched: only VITE_STATIC_DEMO=1 switches the API client.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f static-demo/out/demo/manifest.json ] || { echo "run: node static-demo/export.mjs first" >&2; exit 1; }
rm -rf dist-demo
VITE_STATIC_DEMO=1 npx vite build --outDir dist-demo --emptyOutDir --logLevel warn
cp -R static-demo/out/demo dist-demo/demo
printf '/*    /index.html   200\n' > dist-demo/_redirects
# script-src hash: the inline script of the badge Netlify injects on free-plan sites (/.netlify/scripts/hud, a srcdoc iframe
# that inherits this CSP). Only that exact script is allowed; no 'unsafe-inline'. Re-check the hash if Netlify changes it.
cat > dist-demo/_headers <<'H'
/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  X-Frame-Options: DENY
  Content-Security-Policy: default-src 'self'; script-src 'self' 'sha256-BkKP2XO6WOEc3kXOiLr2ZoY83hamalKjPY9xBcbXVuw='; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self'; font-src 'self' data:; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'
H
echo "built $(find dist-demo -type f | wc -l | tr -d ' ') files → $(pwd)/dist-demo"
