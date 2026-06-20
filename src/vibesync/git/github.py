"""Proveedor GitHub — push atómico al tronco vía Git Data API.

Construye un único commit multi-archivo sin tocar ramas locales:
  ref(trunk) → commit base → tree base → blobs → tree nuevo → commit → mover ref.
"""
from __future__ import annotations

import httpx

from vibesync.git.base import GitProvider

_API = "https://api.github.com"


class GitHubProvider(GitProvider):
    name = "github"

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def push_consolidated(
        self, *, files: dict[str, str], message: str, branch: str | None = None
    ) -> dict:
        ref = f"heads/{branch or self._trunk}"
        base = f"{_API}/repos/{self._repo}"
        async with httpx.AsyncClient(timeout=30.0, headers=self._headers()) as c:
            # 1) sha del tronco y su árbol base
            r = await c.get(f"{base}/git/ref/{ref}")
            r.raise_for_status()
            base_commit_sha = r.json()["object"]["sha"]

            r = await c.get(f"{base}/git/commits/{base_commit_sha}")
            r.raise_for_status()
            base_tree_sha = r.json()["tree"]["sha"]

            # 2) un blob por archivo
            tree_entries = []
            for path, content in files.items():
                rb = await c.post(f"{base}/git/blobs", json={"content": content, "encoding": "utf-8"})
                rb.raise_for_status()
                tree_entries.append(
                    {"path": path, "mode": "100644", "type": "blob", "sha": rb.json()["sha"]}
                )

            # 3) árbol nuevo sobre el base
            rt = await c.post(
                f"{base}/git/trees", json={"base_tree": base_tree_sha, "tree": tree_entries}
            )
            rt.raise_for_status()
            new_tree_sha = rt.json()["sha"]

            # 4) commit apuntando al commit base como padre
            rc = await c.post(
                f"{base}/git/commits",
                json={"message": message, "tree": new_tree_sha, "parents": [base_commit_sha]},
            )
            rc.raise_for_status()
            new_commit_sha = rc.json()["sha"]

            # 5) avanzar el tronco (fast-forward) al commit nuevo
            ru = await c.patch(
                f"{base}/git/refs/{ref}", json={"sha": new_commit_sha, "force": False}
            )
            ru.raise_for_status()

        return {
            "commit": new_commit_sha,
            "branch": branch or self._trunk,
            "url": f"https://github.com/{self._repo}/commit/{new_commit_sha}",
        }
