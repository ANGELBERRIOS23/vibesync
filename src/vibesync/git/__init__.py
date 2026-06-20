"""Capa de integración Git agnóstica (Trunk-Based, vía API REST)."""
from vibesync.git.base import GitProvider, build_git_provider
from vibesync.git.gitea import GiteaProvider
from vibesync.git.github import GitHubProvider
from vibesync.git.gitlab import GitLabProvider

__all__ = [
    "GitProvider",
    "build_git_provider",
    "GitHubProvider",
    "GitLabProvider",
    "GiteaProvider",
]
