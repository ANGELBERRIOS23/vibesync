"""Pruebas de la política de enrutado (CostModel)."""
from vibesync.models.schemas import ConflictSeverity
from vibesync.routing.cost_model import CostModel, ProviderProfile

PROFILES = [
    ProviderProfile("minimax", tier=1, usd_per_1k_input=0.0002, usd_per_1k_output=0.0011,
                    est_latency_ms=800, available=True),
    ProviderProfile("deepseek", tier=2, usd_per_1k_input=0.00027, usd_per_1k_output=0.0011,
                    est_latency_ms=1500, available=True),
    ProviderProfile("claude", tier=3, usd_per_1k_input=0.005, usd_per_1k_output=0.025,
                    est_latency_ms=3500, available=True),
]


def _select(severity):
    cm = CostModel(PROFILES)
    return cm.select(severity=severity, est_input_tokens=1200, est_output_tokens=400,
                     latency_budget_ms=4000, cost_ceiling_usd=0.05)


def test_trivial_es_fast_path_sin_llm():
    d = _select(ConflictSeverity.TRIVIAL)
    assert d.fast_path and d.chosen_provider is None


def test_simple_elige_el_mas_barato_apto():
    d = _select(ConflictSeverity.SIMPLE)
    # tier ≥ 1: el más barato disponible es minimax.
    assert d.chosen_provider == "minimax"


def test_severo_reserva_claude():
    d = _select(ConflictSeverity.SEVERE)
    assert d.chosen_provider == "claude" and d.required_tier == 3


def test_sin_proveedor_apto_escala():
    # Solo MiniMax (tier 1) disponible, conflicto severo (tier 3) → sin candidato.
    cm = CostModel([PROFILES[0]])
    d = cm.select(severity=ConflictSeverity.SEVERE, est_input_tokens=1000,
                  est_output_tokens=300, latency_budget_ms=4000, cost_ceiling_usd=0.05)
    assert d.chosen_provider is None and not d.fast_path
