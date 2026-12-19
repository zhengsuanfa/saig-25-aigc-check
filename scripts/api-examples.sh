#!/usr/bin/env bash
# Runnable API examples (same as docs/api/README.md). Usage: API=http://127.0.0.1:9125/api/v1 scripts/api-examples.sh
set -euo pipefail
cd "$(dirname "$0")/.."
API="${API:-http://127.0.0.1:9125/api/v1}"
TOKEN=$(curl -s -X POST $API/sessions -H 'Content-Type: application/json' -d '{"role":"operator","name":"demo"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
# 上传并异步检测（按 SHA-256 去重）
curl -s -X POST $API/batches -H "Authorization: Bearer $TOKEN" -F files=@docs/fixtures/authorized.png | python3 -m json.tool
# 任务与作品状态
curl -s "$API/works" -H "Authorization: Bearer $TOKEN" | python3 -m json.tool | head -40
# 未确认授权的补标会被拒绝（403 RIGHTS_NOT_CONFIRMED）
WORK=$(curl -s "$API/works" -H "Authorization: Bearer $TOKEN" | python3 -c 'import sys,json;print(json.load(sys.stdin)["items"][0]["id"])')
curl -s -X POST $API/authorized-copies -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d "{\"workId\":\"$WORK\",\"rightsConfirmed\":false}"
# 写入隐式标识到新副本并独立读回
curl -s -X POST $API/metadata/write-copy -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"workId\":\"$WORK\",\"Label\":\"1\",\"ContentProducer\":\"TEST-UNREGISTERED\",\"ProduceID\":\"J-01-demo\",\"rightsConfirmed\":true,\"authorizationBasis\":\"self-made test card\",\"operator\":\"demo\"}" | python3 -c 'import sys,json; d=json.load(sys.stdin); print(json.dumps({"status": d["readback"]["status"], "rows": [[r["field"], r["expected"], r["actual"], r["status"]] for r in d["readback"]["rows"]], "propagationFilled": [[f["field"], f["from"], f["value"]] for f in d["propagationFilled"]], "compliance": d["compliance"]}, ensure_ascii=False, indent=2))'
# 导出登记表
curl -s -X POST $API/exports -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"format":"csv"}'
