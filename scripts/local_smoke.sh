#!/usr/bin/env bash
# Smoke test local: levanta VibeSync con uvicorn y corre el cliente end-to-end
# (HTTP + WebSocket). No requiere red ni claves de LLM (router en modo simulado).
#
#   bash scripts/local_smoke.sh            # puerto 8077 por defecto
#   VS_PORT=9000 bash scripts/local_smoke.sh
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PORT="${VS_PORT:-8077}"
export VIBESYNC_JWT_SECRET="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')"
export VIBESYNC_HOST_BOOTSTRAP_TOKEN="smoke-$(python3 -c 'import secrets;print(secrets.token_hex(6))')"
export VIBESYNC_ENVIRONMENT=dev
export VIBESYNC_AUDIT_PATH="/tmp/vibesync-smoke-audit.jsonl"
export VIBESYNC_BASE="http://127.0.0.1:${PORT}"

PYTHONPATH=src python3 -m uvicorn vibesync.main:app \
  --host 127.0.0.1 --port "$PORT" --no-access-log > /tmp/vibesync-smoke.log 2>&1 &
SV=$!
trap 'kill "$SV" 2>/dev/null' EXIT

if ! curl --retry-connrefused --retry 40 --retry-delay 1 -sf "$VIBESYNC_BASE/health" >/dev/null; then
  echo "❌ el servidor no arrancó:"; cat /tmp/vibesync-smoke.log; exit 1
fi
echo "✓ servidor arriba en $VIBESYNC_BASE (pid $SV)"

python3 scripts/local_smoke_client.py
RC=$?
echo ""; echo "=== log del servidor (tail) ==="; tail -n 6 /tmp/vibesync-smoke.log
exit $RC
