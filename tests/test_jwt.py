"""Pruebas de emisión/validación de JWT (Zero-Trust)."""
import time

import jwt as pyjwt
import pytest

from vibesync.auth.jwt import InvalidTokenError, JWTManager
from vibesync.config import Settings

SETTINGS = Settings(_env_file=None, jwt_secret="x" * 48, guest_token_ttl_seconds=900)


def test_host_y_guest_roundtrip():
    m = JWTManager(SETTINGS)
    host = m.issue_host_token("host:1", "s1")
    guest = m.issue_guest_token(session_id="s1", issued_by="host:1", agent_kind="cursor")

    assert m.decode(host.token).role == "host"
    g = m.decode(guest.token)
    assert g.role == "guest" and g.issued_by == "host:1" and g.agent_kind == "cursor"


def test_token_manipulado_falla():
    m = JWTManager(SETTINGS)
    bundle = m.issue_host_token("host:1", "s1")
    with pytest.raises(InvalidTokenError):
        m.decode(bundle.token + "tamper")


def test_token_expirado_falla():
    m = JWTManager(SETTINGS)
    # Forjamos un token ya expirado con el mismo secreto.
    expired = pyjwt.encode(
        {"sub": "g", "sid": "s1", "exp": int(time.time()) - 10},
        SETTINGS.jwt_secret, algorithm=SETTINGS.jwt_algorithm,
    )
    with pytest.raises(InvalidTokenError):
        m.decode(expired)
