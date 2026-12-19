#!/usr/bin/env bash
# Reset ONLY judge demo workspaces (kind=demo) in the dev database and their files.
# Operator (product) data is untouched. Asks for confirmation unless --yes.
set -euo pipefail
source "$(dirname "$0")/_env.sh"
if [ "${1:-}" != "--yes" ]; then
  read -r -p "删除全部评委演示空间的数据（产品作品库不受影响）？输入 yes 确认: " a
  [ "$a" = "yes" ] || { echo "cancelled"; exit 1; }
fi
cd "$BACKEND" && YINHE_ENV="${YINHE_ENV:-dev}" "$PY" -m app.cli reset-demo
