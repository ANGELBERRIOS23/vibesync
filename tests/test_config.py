"""Regresiones de configuración: listas desde env (CSV) y fail-fast en prod."""
import pytest

from vibesync.config import Settings


def test_listas_desde_env_csv(monkeypatch):
    # pydantic-settings intentaría JSON; NoDecode + validador permiten CSV.
    monkeypatch.setenv("VIBESYNC_PROTECTED_PATHS", "**/payments/**,secrets.py")
    monkeypatch.setenv("VIBESYNC_CORS_ORIGINS", "https://a.com,https://b.com")
    s = Settings(_env_file=None)
    assert s.protected_paths == ["**/payments/**", "secrets.py"]
    assert s.cors_origins == ["https://a.com", "https://b.com"]


def test_fail_fast_en_prod_con_secretos_default():
    s = Settings(_env_file=None, environment="prod")
    with pytest.raises(RuntimeError):
        s.assert_production_ready()


def test_prod_ok_con_secretos_fuertes():
    s = Settings(_env_file=None, environment="prod", jwt_secret="x" * 48,
                 host_bootstrap_token="boot-fuerte", webhook_signing_secret="wh-fuerte")
    s.assert_production_ready()  # no debe lanzar
