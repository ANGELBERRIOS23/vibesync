"""Clasificador de complejidad de conflictos.

Convierte el resultado del análisis de pre-vuelo (rutas obsoletas/bloqueadas) y
el contenido propuesto en un :class:`ConflictReport` con un score continuo y una
severidad discreta. La severidad es la señal que gobierna el enrutado de LLM.

Heurística (estática, barata):
  * solape de rutas (stale/locked),
  * volumen del cambio (LOC),
  * señales ESTRUCTURALES (se tocan def/clase/import de nivel superior) ⇒ peso
    alto, porque son las colisiones que justifican reservar Claude.
"""
from __future__ import annotations

import ast

from vibesync.models.schemas import (
    ConflictReport,
    ConflictSeverity,
    FileChange,
    Intent,
)


class ConflictClassifier:
    def classify(
        self,
        intent: Intent,
        *,
        stale_paths: list[str],
        locked_paths: list[str],
        current_version: int,
    ) -> ConflictReport:
        conflicting = sorted(set(stale_paths) | set(locked_paths))
        if not conflicting:
            return ConflictReport(
                has_conflict=False,
                severity=ConflictSeverity.NONE,
                complexity_score=0.0,
                detail="Sin solape: aplicable directamente.",
            )

        structural = self._structural_signals(intent.changes, conflicting)
        loc = self._total_loc(intent.changes, conflicting)

        score = self._score(
            n_conflicts=len(conflicting),
            n_stale=len(stale_paths),
            n_structural=len(structural),
            loc=loc,
        )
        severity = self._severity(score, has_structural=bool(structural),
                                  has_lock=bool(locked_paths))

        return ConflictReport(
            has_conflict=True,
            severity=severity,
            complexity_score=round(score, 4),
            conflicting_paths=conflicting,
            stale_paths=sorted(set(stale_paths)),
            locked_paths=sorted(set(locked_paths)),
            structural_signals=structural,
            detail=(
                f"{len(conflicting)} ruta(s) en conflicto, {len(structural)} señal(es) "
                f"estructural(es), ~{loc} LOC afectadas."
            ),
        )

    # ── Heurísticas ────────────────────────────────────────────────────────────
    @staticmethod
    def _total_loc(changes: list[FileChange], conflicting: list[str]) -> int:
        total = 0
        for ch in changes:
            if ch.path in conflicting and ch.proposed_content:
                total += ch.proposed_content.count("\n") + 1
        return total

    @staticmethod
    def _structural_signals(changes: list[FileChange], conflicting: list[str]) -> list[str]:
        """Detecta si el cambio toca elementos estructurales (def/clase/import)."""
        signals: list[str] = []
        for ch in changes:
            if ch.path not in conflicting or not ch.proposed_content:
                continue
            if not ch.path.endswith(".py"):
                # Para no-Python, una señal estructural barata: muchas líneas.
                if (ch.proposed_content.count("\n") + 1) > 80:
                    signals.append(f"{ch.path}: cambio voluminoso (no-Python)")
                continue
            try:
                tree = ast.parse(ch.proposed_content)
            except SyntaxError:
                signals.append(f"{ch.path}: no parsea (posible cambio estructural)")
                continue
            for node in tree.body:  # solo nivel superior
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    signals.append(f"{ch.path}: def {node.name}()")
                elif isinstance(node, ast.ClassDef):
                    signals.append(f"{ch.path}: class {node.name}")
                elif isinstance(node, (ast.Import, ast.ImportFrom)):
                    signals.append(f"{ch.path}: cambio de imports")
        return signals

    @staticmethod
    def _score(*, n_conflicts: int, n_stale: int, n_structural: int, loc: int) -> float:
        def norm(value: int, cap: int) -> float:
            return min(value, cap) / cap

        score = (
            0.20 * norm(n_conflicts, 5)
            + 0.25 * norm(n_stale, 5)
            + 0.45 * norm(n_structural, 4)
            + 0.10 * norm(loc, 400)
        )
        return min(score, 1.0)

    @staticmethod
    def _severity(score: float, *, has_structural: bool, has_lock: bool) -> ConflictSeverity:
        # Las señales estructurales empujan hacia arriba (reservar Claude).
        if has_structural and score >= 0.5:
            return ConflictSeverity.SEVERE
        if score >= 0.7:
            return ConflictSeverity.SEVERE
        if score >= 0.4 or (has_structural and has_lock):
            return ConflictSeverity.MODERATE
        if score >= 0.15:
            return ConflictSeverity.SIMPLE
        return ConflictSeverity.TRIVIAL
