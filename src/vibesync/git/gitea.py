"""Proveedor Gitea — modificación de múltiples archivos en lote.

Usa ``POST /repos/{owner}/{repo}/contents`` con ``files[]`` (contenido en
base64) para empujar al tronco en una sola operación. Requiere ``base_url``
(instancia self-hosted).
"""
from __future__ import annotations

import base64

import httpx

from vibesync.git.base import GitProvider


class GiteaProvider(GitProvider):
    name = "gitea"

    def _api(self) -> str:
        if not self._base_url:
            raise ValueError("Gitea requiere VIBESYNC_GITEA_BASE_URL (instancia self-hosted).")
        return self._base_url.rstrip("/") + "/api/v1"

    def _headers(self) -> dict:
        return {"Authorization": f"token {self._token}"}

    async def push_consolidated(
        self, *, files: dict[str, str], message: str, branch: str | None = None
    ) -> dict:
        target = branch or self._trunk
        base = f"{self._api()}/repos/{self._repo}"
        async with httpx.AsyncClient(timeout=30.0, headers=self._headers()) as c:
            entries = []
            for path, content in files.items():
                operation = "update" if await self._file_exists(c, base, path, target) else "create"
                entries.append(
                    {
                        "operation": operation,
                        "path": path,
                        "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
                    }
                )
            r = await c.post(
                f"{base}/contents",
                json={"branch": target, "message": message, "files": entries},
            )
            r.raise_for_status()
            data = r.json()
        commit = (data.get("commit") or {}).get("sha")
        return {"commit": commit, "branch": target, "url": (data.get("commit") or {}).get("html_url")}

    async def _file_exists(self, client, base: str, path: str, ref: str) -> bool:
        resp = await client.get(f"{base}/contents/{path}", params={"ref": ref})
        return resp.status_code == 200
