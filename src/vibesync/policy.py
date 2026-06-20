"""Guardrails como código (Zero-Trust para agentes).

Reglas declarativas que se evalúan ANTES de consolidar un cambio:
  * rutas protegidas que exigen aprobación humana (p. ej. `**/payments/**`),
  * tope de gasto por proyecto (corta si se excede el presupuesto),
  * (la allowlist de dependencias ya la aplica el sandbox de AST).

Decisión = allow | require_approval | deny, con motivo (auditable).
"""
from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field


@dataclass
class PolicyDecision:
    action: str                 # allow | require_approval | deny
    reasons: list[str] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return self.action in ("require_approval", "deny")


@dataclass
class PolicyEngine:
    # Globs que exigen aprobación humana antes de consolidar.
    protected_paths: list[str] = field(default_factory=list)
    # Presupuesto USD por proyecto (None = sin tope).
    budget_usd: float | None = None

    def evaluate(self, *, paths: list[str], spent_usd: float) -> PolicyDecision:
        reasons: list[str] = []
        action = "allow"

        hits = [p for p in paths
                if any(fnmatch.fnmatch(p, g) for g in self.protected_paths)]
        if hits:
            action = "require_approval"
            reasons.append(f"rutas protegidas requieren aprobación humana: {sorted(set(hits))}")

        if self.budget_usd is not None and spent_usd >= self.budget_usd:
            action = "deny"
            reasons.append(
                f"presupuesto excedido: ${spent_usd:.4f} ≥ ${self.budget_usd:.2f}")

        return PolicyDecision(action=action, reasons=reasons)
