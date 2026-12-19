#!/bin/bash
# Pre-deploy scan of frontend/dist-demo. Prints counts only, never the matched values. Exit 1 on any hit.
#  - every value (>= 8 chars) in the repo's .env files: keys, tokens, endpoints
#  - local API addresses and the external model host
#  - common token shapes
set -uo pipefail
cd "$(dirname "$0")/../.."
DIST=frontend/dist-demo
[ -d "$DIST" ] || { echo "no $DIST" >&2; exit 2; }
hits=0; n=0
for f in .env backend/.env frontend/.env; do
  [ -f "$f" ] || continue
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in ''|\#*) continue;; esac
    v=${line#*=}; v=${v%\"}; v=${v#\"}; v=${v%\'}; v=${v#\'}
    [ ${#v} -ge 8 ] || continue
    n=$((n+1))
    if grep -rqF -- "$v" "$DIST"; then hits=$((hits+1)); echo "HIT .env value in $f (key ${line%%=*})"; fi
  done < "$f"
done
echo "env values checked: $n, hits: $hits"
for pat in '127\.0\.0\.1' 'localhost:[0-9]' 'llm\.markyin\.com' 'sk-[A-Za-z0-9]{16,}' 'AKIA[0-9A-Z]{16}' 'ghp_[A-Za-z0-9]{20,}' 'BEGIN [A-Z ]*PRIVATE KEY' 'Bearer [A-Za-z0-9._-]{16,}'; do
  c=$(grep -rlE -- "$pat" "$DIST" | wc -l | tr -d ' ')
  echo "pattern /$pat/: $c file(s)"
  [ "$c" = 0 ] || hits=$((hits+1))
done
echo "total hits: $hits"
[ "$hits" -eq 0 ]
