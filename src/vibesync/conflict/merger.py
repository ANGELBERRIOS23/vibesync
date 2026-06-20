"""Fusión de cambios en conflicto — determinista primero, IA opcional.

Igual que git: intenta una **fusión 3-way determinista** (base vs vigente vs
propuesta). Si los cambios no se solapan, se combinan **sin IA**. Solo cuando
hay un conflicto real (regiones solapadas) entra la IA — y únicamente si está
habilitada; si no, se reporta el conflicto (como git) para resolución humana o
de otro agente.

→ El núcleo NO depende de IA. La IA es un refuerzo para los casos difíciles.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from vibesync.git import mirror
from vibesync.models.schemas import ConflictSeverity
from vibesync.routing.llm_router import LLMRouter

_SYS = (
    "Eres el fusionador de VibeSync. Recibes archivos con un conflicto 3-way ya "
    "marcado (<<<<<<< vigente / ======= / >>>>>>> propuesta) más sus versiones "
    "base/ours/theirs. Resuelve cada conflicto preservando la intención de ambos "
    "lados, sin dejar marcadores. Responde SOLO JSON: "
    '{"files":{"ruta":"<contenido final sin marcadores>"},"mergeable":bool,'
    '"confidence":0.0-1.0,"rationale":"..."}. Si no puedes resolver con seguridad, '
    "mergeable=false."
)


@dataclass
class MergeOutcome:
    mergeable: bool
    merged: dict[str, str] = field(default_factory=dict)
    rationale: str = ""
    confidence: float = 0.0
    by_model: str | None = None      # None ⇒ fusión determinista, sin IA


class SemanticMerger:
    def __init__(self, router: LLMRouter, ai_enabled: bool = True) -> None:
        self._router = router
        self._ai = ai_enabled

    async def merge(self, *, conflicting: list[str], base: dict[str, str],
                    ours: dict[str, str], theirs: dict[str, str],
                    severity: ConflictSeverity) -> MergeOutcome:
        merged: dict[str, str] = {}
        hard: list[str] = []
        conflicted_text: dict[str, str] = {}
        for p in conflicting:
            text, conflicts = mirror.three_way_merge(
                base.get(p, ""), ours.get(p, ""), theirs.get(p, ""))
            if conflicts == 0:
                merged[p] = text                      # combinado deterministamente
            else:
                hard.append(p)
                conflicted_text[p] = text             # trae marcadores <<<<<<<

        if not hard:
            return MergeOutcome(mergeable=True, merged=merged,
                                rationale="fusión 3-way determinista (sin IA)", confidence=0.95)

        # Hay conflicto real. IA opcional para resolverlo.
        if self._ai:
            decision = self._router.decide(severity=severity, est_input_tokens=2200,
                                           est_output_tokens=1600)
            if not decision.fast_path and decision.chosen_provider:
                prompt = json.dumps({p: {"base": base.get(p, ""), "ours": ours.get(p, ""),
                                         "theirs": theirs.get(p, ""), "conflicted": conflicted_text[p]}
                                     for p in hard}, ensure_ascii=False)
                resp = await self._router.complete(decision, system=_SYS, prompt=prompt, max_tokens=4096)
                if resp is not None and not resp.simulated:
                    try:
                        data = json.loads(resp.text)
                        if data.get("mergeable"):
                            merged.update({k: str(v) for k, v in (data.get("files") or {}).items()})
                            return MergeOutcome(mergeable=True, merged=merged,
                                                rationale=data.get("rationale", "resuelto por IA"),
                                                confidence=float(data.get("confidence", 0.6)),
                                                by_model=resp.model)
                    except (json.JSONDecodeError, ValueError, TypeError):
                        pass

        # Sin IA (o IA no resolvió) → conflicto real, se reporta (como git).
        return MergeOutcome(
            mergeable=False, merged={},
            rationale=f"conflicto 3-way real en: {sorted(hard)} — requiere resolución",
            confidence=0.0)
