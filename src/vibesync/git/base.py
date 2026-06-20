"""Abstracción de proveedor Git para desarrollo Trunk-Based.

La idea central: VibeSync consolida el código libre de conflictos en su memoria
central y lo empuja DIRECTAMENTE al tronco (``main``) usando la API REST del
proveedor — sin ramas locales ni working copy. Cada proveedor concreto traduce
``push_consolidated`` a las llamadas idiomáticas de su API.
"""
from __future__ import annotations

import abc

from vibesync.config import Settings


class GitProvider(abc.ABC):
    """Contrato común para GitHub, GitLab y Gitea."""

    name: str

    def __init__(self, *, repo: str, token: str, trunk: str = "main", base_url: str | None = None):
        self._repo = repo          # "owner/repo"
        self._token = token
        self._trunk = trunk
        self._base_url = base_url

    @abc.abstractmethod
    async def push_consolidated(
        self, *, files: dict[str, str], message: str, branch: str | None = None
    ) -> dict:
        """Empuja ``files`` (ruta→contenido) como un único commit al tronco.

        Devuelve un resumen ``{"commit": sha, "branch": ..., "url": ...}``.
        """


def _owner_repo(remote: str) -> str:
    """Extrae ``owner/repo`` de una URL (https/ssh) o lo devuelve tal cual."""
    s = remote.rstrip("/")
    if s.endswith(".git"):
        s = s[:-4]
    if s.startswith("http"):
        return "/".join(s.split("/")[-2:])
    if "@" in s and ":" in s:               # git@host:owner/repo
        return s.split(":", 1)[-1]
    return s


def provider_from_remote(remote: str | None, token: str | None,
                         trunk: str = "main") -> GitProvider | None:
    """Infiere el proveedor desde la URL del remoto (GitHub/GitLab)."""
    if not remote or not token:
        return None
    from vibesync.git.github import GitHubProvider
    from vibesync.git.gitlab import GitLabProvider

    r = remote.lower()
    if "github" in r:
        return GitHubProvider(repo=_owner_repo(remote), token=token, trunk=trunk)
    if "gitlab" in r:
        return GitLabProvider(repo=_owner_repo(remote), token=token, trunk=trunk)
    return None                              # gitea/otros → el caller usa el global


def build_git_provider(settings: Settings) -> GitProvider | None:
    """Factoría: instancia el proveedor según la configuración (o ``None``)."""
    if not settings.git_token or not settings.git_repo:
        return None
    # Import diferido para evitar ciclos en el paquete.
    from vibesync.git.gitea import GiteaProvider
    from vibesync.git.github import GitHubProvider
    from vibesync.git.gitlab import GitLabProvider

    common = dict(repo=settings.git_repo, token=settings.git_token, trunk=settings.git_trunk)
    if settings.git_provider == "github":
        return GitHubProvider(**common)
    if settings.git_provider == "gitlab":
        return GitLabProvider(**common)
    if settings.git_provider == "gitea":
        return GiteaProvider(**common, base_url=settings.gitea_base_url)
    return None
