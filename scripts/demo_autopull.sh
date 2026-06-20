#!/usr/bin/env bash
# DEMO en vivo del AUTO-PULL en tiempo real, todo local (sin red, sin GitHub).
#   "GitHub" = un repo bare local.  El IDE = una copia de trabajo clonada.
# Flujo: alguien pushea -> webhook entrante -> VibeSync avisa por WS ->
#        la copia del IDE se actualiza SOLA.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
DEMO=/tmp/vibe-demo; rm -rf "$DEMO"; mkdir -p "$DEMO"
GC="git -c user.email=demo@vibesync -c user.name=demo"
SV=; SC=
trap 'kill "${SV:-}" "${SC:-}" 2>/dev/null' EXIT

# Espera portable (sin `timeout`/`sleep` del shell): aparece $1 en el archivo $2.
wait_for() {
  python3 - "$1" "$2" "${3:-15}" <<'PY'
import sys, time
pat, path, t = sys.argv[1], sys.argv[2], float(sys.argv[3])
end = time.time() + t
while time.time() < end:
    try:
        if pat in open(path, encoding="utf-8", errors="ignore").read():
            sys.exit(0)
    except FileNotFoundError:
        pass
    time.sleep(0.15)
sys.exit(1)
PY
}

echo "=== 1) 'GitHub' local (bare) sembrado con main + README ==="
git -c init.defaultBranch=main init --bare -q "$DEMO/remote.git"
git -C "$DEMO/remote.git" symbolic-ref HEAD refs/heads/main
git clone -q "$DEMO/remote.git" "$DEMO/seed"
( cd "$DEMO/seed" && git checkout -q -b main && echo "# Proyecto Demo" > README.md \
  && $GC add . && $GC commit -q -m "init" && git push -q -u origin main )
git clone -q "$DEMO/remote.git" "$DEMO/ide-workdir"   # copia local del dev
echo "   remote.git + copia del IDE listos"

echo ""
echo "=== 2) arranca VibeSync ==="
export VIBESYNC_JWT_SECRET="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')"
export VIBESYNC_HOST_BOOTSTRAP_TOKEN="demo-boot"
export VIBESYNC_WEBHOOK_SIGNING_SECRET="demo-webhook-secret"
export VIBESYNC_AUDIT_PATH="/tmp/vibe-demo-audit.jsonl"
PORT=8088; export VIBESYNC_URL="http://127.0.0.1:$PORT"
PYTHONPATH=src python3 -m uvicorn vibesync.main:app --host 127.0.0.1 --port "$PORT" \
  --no-access-log > /tmp/vibe-demo-srv.log 2>&1 &
SV=$!
curl --retry-connrefused --retry 40 --retry-delay 1 -sf "$VIBESYNC_URL/health" >/dev/null \
  || { echo "BOOT FAIL"; cat /tmp/vibe-demo-srv.log; exit 1; }
echo "   ✓ VibeSync arriba en $VIBESYNC_URL"

echo ""
echo "=== 3) el Host registra el proyecto 'demo' (clona el espejo del servidor) ==="
HOST=$(curl -s "$VIBESYNC_URL/auth/host" -H 'content-type: application/json' \
  -d '{"subject":"host:1","session_id":"s","project_id":"demo","bootstrap_token":"demo-boot"}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
curl -s "$VIBESYNC_URL/projects" -H "authorization: Bearer $HOST" -H 'content-type: application/json' \
  -d "{\"project_id\":\"demo\",\"name\":\"Demo\",\"remote\":\"$DEMO/remote.git\",\"trunk\":\"main\",\"mirror_path\":\"$DEMO/server-mirror\"}" \
  | python3 -m json.tool
echo "   copia del IDE ANTES:  $(ls "$DEMO/ide-workdir" | tr '\n' ' ')"

echo ""
echo "=== 4) arranca el sync-client del IDE (auto-pull en segundo plano) ==="
VIBESYNC_PROJECT_ID=demo VIBESYNC_WORKDIR="$DEMO/ide-workdir" VIBESYNC_TRUNK=main \
  VIBESYNC_SESSION_ID=ide-demo PYTHONPATH=src \
  python3 -m vibesync.sync_client > /tmp/vibe-demo-ide.log 2>&1 &
SC=$!
if wait_for READY /tmp/vibe-demo-ide.log 20; then
  echo "   ✓ IDE conectado y escuchando"
else
  echo "   ❌ el IDE no conectó; log:"; sed 's/^/      /' /tmp/vibe-demo-ide.log; exit 1
fi

echo ""
echo "=== 5) la compañera 'ana' pushea feature.py a GitHub(local) ==="
git clone -q "$DEMO/remote.git" "$DEMO/teammate"
( cd "$DEMO/teammate" && printf 'def feature():\n    return "nuevo"\n' > feature.py \
  && git -c user.email=ana@vibesync -c user.name=ana add . \
  && git -c user.email=ana@vibesync -c user.name=ana commit -q -m "feat: feature.py" \
  && git push -q origin main )
AFTER=$(git -C "$DEMO/teammate" rev-parse HEAD)
echo "   ✓ push hecho (commit ${AFTER:0:7})"

echo ""
echo "=== 6) GitHub avisa a VibeSync (webhook entrante FIRMADO) ==="
BODY="{\"project_id\":\"demo\",\"ref\":\"refs/heads/main\",\"after\":\"$AFTER\"}"
SIG="sha256=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "demo-webhook-secret" | sed 's/^.* //')"
curl -s "$VIBESYNC_URL/webhooks/git" -H 'content-type: application/json' \
  -H "X-VibeSync-Signature: $SIG" -d "$BODY" | python3 -m json.tool

echo ""
echo "=== 7) esperando el AUTO-PULL del IDE... ==="
wait_for AUTO-ACTUALIZADO /tmp/vibe-demo-ide.log 15 || true
echo "--- log del sync-client del IDE ---"; sed 's/^/   /' /tmp/vibe-demo-ide.log
echo ""
echo "=== RESULTADO 1/2: copia del IDE DESPUÉS (sin git pull manual) ==="
echo "   $(ls "$DEMO/ide-workdir" | tr '\n' ' ')"
if [ -f "$DEMO/ide-workdir/feature.py" ]; then
  echo "   🎉 feature.py se auto-sincronizó en la copia local del IDE."
else
  echo "   ❌ no apareció feature.py"; exit 1
fi

echo ""
echo "=== 8) AHORA el dev edita feature.py LOCALMENTE (sin guardar en git) ==="
printf 'def feature():\n    return "MI EDICION LOCAL EN CURSO"\n' > "$DEMO/ide-workdir/feature.py"
echo "   local: $(tr -d '\n' < "$DEMO/ide-workdir/feature.py")"

echo ""
echo "=== 9) ana cambia EL MISMO archivo y pushea; llega el webhook ==="
( cd "$DEMO/teammate" && printf 'def feature():\n    return "cambio de ana v2"\n' > feature.py \
  && git -c user.email=ana@vibesync -c user.name=ana commit -aqm "feat: feature v2" \
  && git push -q origin main )
AFTER2=$(git -C "$DEMO/teammate" rev-parse HEAD)
BODY2="{\"project_id\":\"demo\",\"ref\":\"refs/heads/main\",\"after\":\"$AFTER2\"}"
SIG2="sha256=$(printf '%s' "$BODY2" | openssl dgst -sha256 -hmac "demo-webhook-secret" | sed 's/^.* //')"
curl -s "$VIBESYNC_URL/webhooks/git" -H 'content-type: application/json' \
  -H "X-VibeSync-Signature: $SIG2" -d "$BODY2" >/dev/null
wait_for "NO actualizo" /tmp/vibe-demo-ide.log 15 || true
echo "--- log del IDE (debe SOSTENER el pull) ---"; tail -n 3 /tmp/vibe-demo-ide.log | sed 's/^/   /'

echo ""
echo "=== RESULTADO 2/2: ¿se conservó tu edición? ¿el agente ve la pendiente? ==="
echo "   feature.py local sigue diciendo: $(tr -d '\n' < "$DEMO/ide-workdir/feature.py")"
TOK=$(curl -s "$VIBESYNC_URL/auth/host" -H 'content-type: application/json' \
  -d '{"subject":"h","session_id":"q","project_id":"demo","bootstrap_token":"demo-boot"}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
echo "   GET /sync/pending (lo que consultaría el agente, bajo demanda):"
curl -s "$VIBESYNC_URL/sync/pending" -H "authorization: Bearer $TOK" | python3 -m json.tool | sed 's/^/   /'
if grep -q "MI EDICION LOCAL" "$DEMO/ide-workdir/feature.py"; then
  echo "   🛡️  Tu edición local NO fue pisada: VibeSync sostuvo el pull y lo escaló."
else
  echo "   ❌ se perdió la edición local"; exit 1
fi