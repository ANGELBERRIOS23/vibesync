"""Fusión 3-way determinista (sin IA), conflicto real, y verificación (tests)."""
import asyncio

from vibesync.config import Settings
from vibesync.conflict.merger import SemanticMerger
from vibesync.models.schemas import ConflictSeverity
from vibesync.routing.llm_router import LLMRouter
from vibesync.verify import Verifier

SIMPLE = ConflictSeverity.SIMPLE


def _merger(ai: bool = False):
    return SemanticMerger(LLMRouter.from_settings(Settings(_env_file=None)), ai_enabled=ai)


def test_3way_automerge_sin_ia():
    # Cambios en líneas distintas → se combinan solos, SIN IA (by_model None).
    base = {"f.py": "a\nb\nc\n"}
    ours = {"f.py": "A\nb\nc\n"}          # cambió línea 1
    theirs = {"f.py": "a\nb\nC\n"}        # cambió línea 3
    out = asyncio.run(_merger().merge(conflicting=["f.py"], base=base, ours=ours,
                                      theirs=theirs, severity=SIMPLE))
    assert out.mergeable and out.by_model is None
    assert out.merged["f.py"] == "A\nb\nC\n"


def test_3way_conflicto_real_sin_ia_escala():
    # Ambos cambian la MISMA línea → conflicto real; sin IA se reporta (no adivina).
    base = {"f.py": "a\nb\nc\n"}
    ours = {"f.py": "X\nb\nc\n"}
    theirs = {"f.py": "Y\nb\nc\n"}
    out = asyncio.run(_merger().merge(conflicting=["f.py"], base=base, ours=ours,
                                      theirs=theirs, severity=SIMPLE))
    assert not out.mergeable


def test_archivo_nuevo_fusiona():
    out = asyncio.run(_merger().merge(conflicting=["n.py"], base={}, ours={},
                                      theirs={"n.py": "x = 1\n"}, severity=SIMPLE))
    assert out.mergeable and out.merged["n.py"] == "x = 1\n"


def test_verifier_pasa_codigo_valido():
    assert Verifier().verify({"a.py": "def f():\n    return 1\n"}).passed


def test_verifier_falla_codigo_roto():
    assert not Verifier().verify({"a.py": "def f(:\n"}).passed


def test_verifier_respeta_comando_configurado():
    r = Verifier("exit 3").verify({"x.txt": "hola"})
    assert not r.passed and "exit 3" in r.command
