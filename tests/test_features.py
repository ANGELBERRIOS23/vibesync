"""Features: política de modelo, freno anti-loop, alertas de costo, standup."""
import asyncio

from fastapi.testclient import TestClient

from vibesync.config import Settings, get_settings
from vibesync.events.schemas import EventType
from vibesync.main import create_app
from vibesync.models.schemas import ConflictSeverity
from vibesync.routing.cost_model import CostModel, ProviderProfile

_PROFILES = [
    ProviderProfile("minimax", tier=1, usd_per_1k_input=0.0002, usd_per_1k_output=0.0011,
                    est_latency_ms=800, available=True),
    ProviderProfile("deepseek", tier=2, usd_per_1k_input=0.00027, usd_per_1k_output=0.0011,
                    est_latency_ms=1500, available=True),
    ProviderProfile("claude", tier=3, usd_per_1k_input=0.005, usd_per_1k_output=0.025,
                    est_latency_ms=3500, available=True),
]


def _sel(**kw):
    return CostModel(_PROFILES).select(
        severity=ConflictSeverity.SIMPLE, est_input_tokens=1000, est_output_tokens=300,
        latency_budget_ms=4000, cost_ceiling_usd=1.0, **kw)


def test_model_policy_tier_floor_y_preferido():
    # Sin política: lo simple va al más barato (minimax).
    assert _sel().chosen_provider == "minimax"
    # tier_floor=3: exige el modelo más capaz aunque el conflicto sea simple.
    assert _sel(tier_floor=3).chosen_provider == "claude"
    # prefer: si es elegible, gana al más barato.
    assert _sel(prefer="deepseek").chosen_provider == "deepseek"
    # prefer no elegible (tier insuficiente para el piso) → se ignora.
    assert _sel(tier_floor=3, prefer="deepseek").chosen_provider == "claude"


def _host(c):
    return c.post("/auth/host", json={"subject": "host", "session_id": "s",
                  "project_id": "demo", "bootstrap_token": "change-me-bootstrap"}).json()["token"]


def test_freno_anti_loop(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VIBESYNC_INTENT_RATE_LIMIT_PER_MIN", "3")
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as c:
            H = {"authorization": f"Bearer {_host(c)}"}
            statuses = []
            for i in range(4):
                r = c.post("/intents", headers=H, json={
                    "intent_id": f"i{i}", "kind": "commit", "session_id": "x",
                    "changes": [{"path": f"f{i}.py", "op": "create",
                                 "proposed_content": "x = 1\n"}]})
                statuses.append(r.json()["status"])
            assert statuses[:3] == ["committed"] * 3        # primeros 3 ok
            assert statuses[3] == "rejected"                # el 4º: freno anti-loop
    finally:
        get_settings.cache_clear()


def test_standup_endpoint(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    with TestClient(create_app()) as c:
        H = {"authorization": f"Bearer {_host(c)}"}
        r = c.post("/integrations/standup", headers=H).json()
        assert "resumen" in r["summary"].lower() and "aprobaciones pendientes" in r["summary"]


class _FakeDispatcher:
    def __init__(self):
        self.events = []

    async def emit(self, event, data):
        self.events.append((event, data))


def test_alerta_de_costo():
    from vibesync.conflict.classifier import ConflictClassifier
    from vibesync.conflict.resolver import ConflictResolver
    from vibesync.core.state_store import StateStore
    from vibesync.finops import CostLedger
    from vibesync.mcp.server import IntentProcessor
    from vibesync.policy import PolicyEngine
    from vibesync.routing.llm_router import LLMRouter
    from vibesync.security.ast_sandbox import ASTSandbox
    from vibesync.security.audit import AuditLog

    s = Settings(_env_file=None)
    disp = _FakeDispatcher()
    ledger = CostLedger()
    proc = IntentProcessor(
        state_store=StateStore(), sandbox=ASTSandbox(), classifier=ConflictClassifier(),
        resolver=ConflictResolver(LLMRouter.from_settings(s)), dispatcher=disp,
        audit=AuditLog(path="/dev/null"), cost_ledger=ledger,
        policy=PolicyEngine(budget_usd=1.0))
    ledger.add("demo", 0.85, "claude")           # 85% del tope → alerta al 80%
    asyncio.run(proc._maybe_cost_alert("demo"))
    ledger.add("demo", 0.20, "claude")           # 105% → alerta al 100%
    asyncio.run(proc._maybe_cost_alert("demo"))
    asyncio.run(proc._maybe_cost_alert("demo"))   # idempotente: no re-alerta
    alerts = [d for e, d in disp.events if e is EventType.COST_ALERT]
    assert len(alerts) == 2
    assert alerts[0]["severity"] == "moderate" and alerts[1]["severity"] == "severe"
