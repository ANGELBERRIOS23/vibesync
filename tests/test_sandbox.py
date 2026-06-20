"""Pruebas del sandbox de AST (anti-inyección, código peligroso)."""
from vibesync.security.ast_sandbox import ASTSandbox

SB = ASTSandbox(allowed_dependencies=["fastapi", "pydantic", "httpx"])


def test_codigo_seguro_pasa():
    v = SB.inspect("from pydantic import BaseModel\n\ndef f(x):\n    return x + 1\n")
    assert v.safe
    assert v.violations == []


def test_import_peligroso_bloqueado():
    v = SB.inspect("import os\nos.system('ls')\n")
    assert not v.safe
    assert any("os" in viol for viol in v.violations)


def test_dependencia_no_autorizada():
    v = SB.inspect("import requests\n")
    assert not v.safe
    assert "requests" in v.unauthorized_dependencies


def test_eval_bloqueado():
    v = SB.inspect("y = eval('2+2')\n")
    assert not v.safe
    assert any("eval" in viol for viol in v.violations)


def test_sintaxis_invalida():
    v = SB.inspect("def broken(:\n")
    assert not v.safe
    assert any("Sintaxis" in viol for viol in v.violations)
