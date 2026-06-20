"""Cliente de smoke test contra un servidor VibeSync en ejecución (HTTP + WS).

Uso: lo invoca `scripts/local_smoke.sh`, que levanta uvicorn y exporta
VIBESYNC_BASE y VIBESYNC_HOST_BOOTSTRAP_TOKEN. Sale con código !=0 si algo falla.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

import httpx
import websockets

BASE = os.environ["VIBESYNC_BASE"]
WS_BASE = BASE.replace("http", "ws", 1)
BOOT = os.environ["VIBESYNC_HOST_BOOTSTRAP_TOKEN"]

_ok = 0
_fail = 0


def check(name: str, cond: bool, extra: str = "") -> None:
    global _ok, _fail
    mark = "✅" if cond else "❌"
    (_inc_ok if cond else _inc_fail)()
    print(f"  {mark} {name} {extra}")


def _inc_ok() -> None:
    global _ok
    _ok += 1


def _inc_fail() -> None:
    global _fail
    _fail += 1


async def main() -> None:
    async with httpx.AsyncClient(base_url=BASE, timeout=10) as c:
        print("\n[HTTP] endpoints públicos")
        r = await c.get("/health")
        check("GET /health 200", r.status_code == 200, f"-> {r.json().get('status')}")
        r = await c.get("/source")
        check("GET /source 200 (AGPLv3 §13)", r.status_code == 200)

        print("\n[HTTP] Zero-Trust")
        r = await c.post("/intents", json={"intent_id": "x", "kind": "sync", "session_id": "s1"})
        check("POST /intents sin token -> 401", r.status_code == 401)
        r = await c.post("/auth/host", json={"subject": "host:1", "session_id": "s1",
                                             "bootstrap_token": "MAL"})
        check("bootstrap inválido -> 403", r.status_code == 403)
        r = await c.post("/auth/host", json={"subject": "host:1", "session_id": "s1",
                                             "bootstrap_token": BOOT})
        check("auth/host correcto -> 200", r.status_code == 200)
        host_token = r.json()["token"]
        r = await c.post("/auth/guest", headers={"authorization": f"Bearer {host_token}"},
                         json={"agent_kind": "claude-code"})
        check("auth/guest con Host -> 200", r.status_code == 200)
        guest_token = r.json()["token"]

        print("\n[HTTP] Intents + sandbox")
        hdr = {"authorization": f"Bearer {guest_token}"}
        r = await c.post("/intents", headers=hdr, json={
            "intent_id": "i-rest", "kind": "propose", "session_id": "s1",
            "changes": [{"path": "rest.py", "op": "create", "proposed_content": "y = 1\n"}]})
        check("propose limpio -> accepted", r.json().get("status") == "accepted")
        r = await c.post("/intents", headers=hdr, json={
            "intent_id": "i-evil", "kind": "propose", "session_id": "s1",
            "changes": [{"path": "evil.py", "op": "create",
                         "proposed_content": "import os\nos.system('x')\n"}]})
        check("sandbox bloquea código peligroso", r.json().get("status") == "rejected")

    print("\n[WS] sincronización en tiempo real")
    async with websockets.connect(f"{WS_BASE}/ws/agents?token={guest_token}") as ws:
        first = json.loads(await ws.recv())
        check("snapshot al conectar", first.get("type") == "snapshot")
        await ws.send(json.dumps({"type": "ping"}))
        check("ping -> pong", json.loads(await ws.recv()).get("type") == "pong")
        await ws.send(json.dumps({"type": "intent", "intent": {
            "intent_id": "i-ws", "kind": "commit", "session_id": "s1",
            "changes": [{"path": "ws.py", "op": "create", "proposed_content": "z = 2\n"}]}}))
        res = json.loads(await ws.recv())["payload"]
        check("commit -> committed", res.get("status") == "committed",
              f"-> v{res.get('root_version')}")

    print("\n[WS] token inválido")
    try:
        async with websockets.connect(f"{WS_BASE}/ws/agents?token=basura"):
            check("token inválido rechazado", False)
    except Exception as exc:  # noqa: BLE001
        check("token inválido rechazado", True, f"-> {type(exc).__name__}")

    print(f"\n=== {_ok} OK, {_fail} FALLOS ===")
    sys.exit(1 if _fail else 0)


if __name__ == "__main__":
    asyncio.run(main())
