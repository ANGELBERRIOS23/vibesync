"""Pruebas: proveedor local (sin API key, gratis) y grafo de contexto."""
from vibesync.config import Settings
from vibesync.contextgraph import ContextGraph
from vibesync.models.schemas import ConflictSeverity
from vibesync.routing.llm_router import LLMRouter


def test_local_provider_disponible_y_gratis():
    s = Settings(_env_file=None, local_base_url="http://localhost:11434/v1", local_tier=2)
    r = LLMRouter.from_settings(s)
    d = r.decide(severity=ConflictSeverity.SIMPLE, est_input_tokens=1000, est_output_tokens=300)
    assert d.chosen_provider == "local" and d.estimated_cost_usd == 0.0


class _Proj:
    mirror_path = None


def test_context_graph_build(tmp_path):
    mirror = tmp_path / "mirror"
    mirror.mkdir()
    (mirror / "app.py").write_text("def foo():\n    pass\n\n\nclass Bar:\n    pass\n")

    proj = _Proj(); proj.mirror_path = str(mirror)

    class Registry:
        def get(self, pid): return proj

    class Hist:
        def list(self, pid, limit=40): return [{"version": 1, "actor": "a", "paths": ["app.py"]}]

    class Mem:
        def list(self, pid, limit=100): return []

    g = ContextGraph(projects=Registry(), state_store=None, history=Hist(), memory=Mem())
    built = g.build("p")
    assert built["stats"]["files"] >= 1 and built["stats"]["symbols"] >= 2

    ctx = g.context_for("p", ["app.py"])
    syms = ctx["context"]["app.py"]["symbols"]
    assert "def foo()" in syms and "class Bar" in syms
