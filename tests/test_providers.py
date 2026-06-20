"""Multi-proveedor: presets OpenAI-compat, carril local y slot custom gateado."""
from vibesync.config import Settings
from vibesync.routing.llm_router import LLMRouter


def test_presets_se_activan_con_su_key():
    s = Settings(_env_file=None, kimi_api_key="k", gemini_api_key="g")
    r = LLMRouter.from_settings(s)
    assert r._providers["kimi"].available
    assert r._providers["gemini"].available
    assert "openai" not in r._providers          # sin key no se instancia


def test_modelo_local_sin_key_disponible_y_gratis():
    s = Settings(_env_file=None, local_base_url="http://localhost:11434/v1")
    r = LLMRouter.from_settings(s)
    assert r._providers["local"].available        # no requiere API key
    assert r._cost_model._profiles["local"].usd_per_1k_input == 0.0   # costo 0 → prioritario


def test_slot_custom_gateado_por_allow_risky_auth():
    base = dict(custom_base_url="http://localhost:9000/v1", custom_name="mimo")
    off = LLMRouter.from_settings(Settings(_env_file=None, allow_risky_auth=False, **base))
    assert "mimo" not in off._providers           # OFF: no se expone
    on = LLMRouter.from_settings(Settings(_env_file=None, allow_risky_auth=True, **base))
    assert on._providers["mimo"].available         # ON: bajo tu propio riesgo
