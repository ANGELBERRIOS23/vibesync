"""Proveedor GitLab — commit multi-archivo en una sola llamada.

Usa ``POST /projects/:id/repository/commits`` con un array de ``actions``,
empujando directo al tronco. Determina create/update consultando si cada
archivo ya existe (GitLab no tiene "upsert").
"""
from __future__ import annotations

from urllib.parse import quote

import httpx

_API = "https://gitlab.com/api/v4"

from vibesync.git.base import GitProvider


class GitLabProvider(GitProvider):
    name = "gitlab"

    def _api(self) -> str:
        return (self._base_url.rstrip("/") + "/api/v4") if self._base_url else _API

    def _pid(self) -> str:
        return quote(self._repo, safe="")

    def _headers(self) -> dict:
        return {"PRIVATE-TOKEN": self._token}

    async def push_consolidated(
        self, *, files: dict[str, str], message: str, branch: str | None = None
    ) -> dict:
        target = branch or self._trunk
        base = f"{self._api()}/projects/{self._pid()}"
        async with httpx.AsyncClient(timeout=30.0, headers=self._headers()) as c:
            actions = []
            for path, content in files.items():
                exists = await self._file_exists(c, base, path, target)
                actions.append(
                    {
                        "action": "update" if exists else "create",
                        "file_path": path,
                        "content": content,
                    }
                )
            r = await c.post(
                f"{base}/repository/commits",
                json={"branch": target, "commit_message": message, "actions": actions},
            )
            r.raise_for_status()
            data = r.json()
        return {"commit": data.get("id"), "branch": target, "url": data.get("web_url")}

    async def _file_exists(self, client, base: str, path: str, ref: str) -> bool:
        url = f"{base}/repository/files/{quote(path, safe='')}"
        resp = await client.get(url, params={"ref": ref})
        return resp.status_code == 200
