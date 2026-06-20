"""Servidor MCP central — el cerebro de la orquestación.

Recibe los *Intents* de los agentes y los procesa de forma segura:

    sandbox de AST → análisis contra el árbol → clasificación → enrutado de LLM
    → resolución → emisión de eventos → auditoría → (commit) aplicación + push

Multi-repo: resuelve el Árbol de Estado del proyecto del agente (por
``principal.project_id``), de modo que cada repo queda aislado.
No ejecuta nunca el código propuesto: solo lo analiza estáticamente.
"""
from __future__ import annotations

import asyncio
import os
import time

from pydantic import BaseModel, Field

from vibesync.conflict.classifier import ConflictClassifier
from vibesync.conflict.resolver import ConflictResolver
from vibesync.core.state_store import StateStore
from vibesync.core.state_tree import StateTree
from vibesync.events.dispatcher import EventDispatcher
from vibesync.events.schemas import ActorRef, AnomalyContext, CollisionContext, EventType
from vibesync.git.base import GitProvider
from vibesync.models.schemas import (
    ChangeOp,
    ConflictReport,
    ConflictSeverity,
    FileChange,
    Intent,
    IntentKind,
    Principal,
    Resolution,
    ResolutionStrategy,
)
from vibesync.security.ast_sandbox import ASTSandbox
from vibesync.security.audit import AuditLog
from vibesync.security.secrets_scan import scan_changes


class IntentResult(BaseModel):
    """Respuesta del procesador para un Intent (se devuelve al agente por WS)."""

    intent_id: str
    status: str                      # accepted | conflict | rejected | committed | locked | released | escalate
    root_version: int
    project_id: str | None = None
    report: ConflictReport | None = None
    resolution: Resolution | None = None
    routing: dict | None = None
    sandbox_violations: list[str] = Field(default_factory=list)
    detail: str | None = None


class IntentProcessor:
    def __init__(
        self,
        *,
        state_store: StateStore,
        sandbox: ASTSandbox,
        classifier: ConflictClassifier,
        resolver: ConflictResolver,
        dispatcher: EventDispatcher,
        audit: AuditLog,
        git_provider: GitProvider | None = None,
        cost_ledger=None,
        policy=None,
        merger=None,
        verifier=None,
        project_registry=None,
        replication=None,
        history=None,
        approvals=None,
        connections=None,
        rate_limit_per_min: int = 120,
    ) -> None:
        self._store = state_store
        self._sandbox = sandbox
        self._classifier = classifier
        self._resolver = resolver
        self._events = dispatcher
        self._audit = audit
        self._git = git_provider
        self._cost_ledger = cost_ledger
        self._policy = policy
        self._merger = merger
        self._verifier = verifier
        self._registry = project_registry
        self._replication = replication
        self._history = history
        self._approvals = approvals
        self._connections = connections
        self._rate_limit = max(1, rate_limit_per_min)
        self._intent_times: dict[tuple[str, str], list[float]] = {}
        self._cost_alerted: dict[str, set[float]] = {}

    async def process(self, intent: Intent, principal: Principal) -> IntentResult:
        # Multi-repo: cada proyecto tiene su propio árbol de estado aislado.
        tree = self._store.get(principal.project_id)
        if intent.kind is IntentKind.RESERVE:
            return await self._handle_reserve(intent, principal, tree)
        if intent.kind is IntentKind.RELEASE:
            return await self._handle_release(intent, principal, tree)
        if intent.kind in (IntentKind.PROPOSE, IntentKind.COMMIT):
            return await self._handle_changes(intent, principal, tree)
        return IntentResult(
            intent_id=intent.intent_id, status="accepted", root_version=tree.version,
            project_id=principal.project_id,
        )

    # ── Reserva / liberación de rutas ────────────────────────────────────────
    async def _handle_reserve(self, intent: Intent, principal: Principal,
                              tree: StateTree) -> IntentResult:
        paths = [c.path for c in intent.changes]
        conflicts = await tree.acquire_locks(paths, owner=principal.subject)
        self._audit.record(
            action="intent.reserve", principal=principal, paths=paths,
            outcome="rejected" if conflicts else "ok", detail={"conflicts": conflicts},
        )
        return IntentResult(
            intent_id=intent.intent_id,
            status="locked" if conflicts else "accepted",
            root_version=tree.version, project_id=principal.project_id,
            detail=(f"Rutas ya bloqueadas: {conflicts}" if conflicts else "Reservadas."),
        )

    async def _handle_release(self, intent: Intent, principal: Principal,
                              tree: StateTree) -> IntentResult:
        paths = [c.path for c in intent.changes]
        await tree.release_locks(paths, owner=principal.subject)
        self._audit.record(action="intent.release", principal=principal, paths=paths)
        return IntentResult(
            intent_id=intent.intent_id, status="released", root_version=tree.version,
            project_id=principal.project_id,
        )

    # ── Propuestas y commits ─────────────────────────────────────────────────
    async def _handle_changes(self, intent: Intent, principal: Principal,
                              tree: StateTree) -> IntentResult:
        paths = [c.path for c in intent.changes]
        pid = principal.project_id or "_default"

        # 0) Freno anti-loop: corta ráfagas de un agente desbocado.
        ok, rate = self._rate_ok(pid, principal.subject)
        if not ok:
            await self._events.emit(EventType.ANOMALY_DETECTED, AnomalyContext(
                anomaly_kind="rate_spike", actor=self._actor(principal),
                severity=ConflictSeverity.SEVERE,
                signals=[f"{rate} intents/min de {principal.subject}"],
                detail="Freno anti-loop: demasiados intents seguidos."))
            return IntentResult(
                intent_id=intent.intent_id, status="rejected", root_version=tree.version,
                project_id=principal.project_id,
                detail="Freno anti-loop: demasiados intents en poco tiempo; reintenta más lento.")

        # 1) Sandbox: análisis estático del código propuesto (anti-inyección).
        violations = self._run_sandbox(intent)
        if violations:
            self._audit.record(
                action="sandbox.reject", principal=principal, paths=paths,
                outcome="rejected", detail={"violations": violations},
            )
            await self._events.emit(EventType.SANDBOX_REJECTED, AnomalyContext(
                anomaly_kind="sandbox_violation", actor=self._actor(principal),
                signals=violations, detail="Código propuesto bloqueado por el sandbox de AST."))
            return IntentResult(
                intent_id=intent.intent_id, status="rejected", root_version=tree.version,
                project_id=principal.project_id, sandbox_violations=violations,
                detail="Rechazado por el sandbox de AST.",
            )

        # 2) Análisis contra el árbol del proyecto + clasificación.
        stale, locked = await tree.analyze(intent.changes, owner=principal.subject)
        report = self._classifier.classify(
            intent, stale_paths=stale, locked_paths=locked, current_version=tree.version)

        # 3) Enrutado + resolución si hay conflicto (con política de modelo del proyecto).
        project = self._registry.get(pid) if self._registry else None
        tier_floor = project.model_tier_floor if project else 0
        prefer = project.model_provider if project else ""
        routing_decision = None
        if report.has_conflict:
            routing_decision = self._resolver.decide_route(report, tier_floor=tier_floor, prefer=prefer)
            await self._events.emit(EventType.COLLISION_DETECTED,
                self._collision_ctx(intent, report, principal, tree, routing_decision))
            resolution = await self._resolver.resolve(
                intent, report, current_version=tree.version, decision=routing_decision)
            await self._events.emit(EventType.COLLISION_RESOLVED,
                self._collision_ctx(intent, report, principal, tree, routing_decision, resolution))
        else:
            resolution = await self._resolver.resolve(
                intent, report, current_version=tree.version)

        # FinOps: registra el costo estimado si se invocó un modelo real.
        if (self._cost_ledger and routing_decision and not routing_decision.fast_path
                and routing_decision.chosen_provider):
            self._cost_ledger.add(pid, routing_decision.estimated_cost_usd,
                                  resolution.decided_by_model)
            await self._maybe_cost_alert(pid)

        self._audit.record(
            action=f"intent.{intent.kind.value}", principal=principal, paths=paths,
            outcome=resolution.strategy.value,
            detail={"severity": report.severity.value, "score": report.complexity_score,
                    "model": resolution.decided_by_model, "project": pid},
        )

        # 4) COMMIT: guardrails → merge semántico + verificación → consolidar.
        _applicable = (ResolutionStrategy.ACCEPT, ResolutionStrategy.REBASE, ResolutionStrategy.MERGE)
        committed = False
        approval_id: str | None = None
        if intent.kind is IntentKind.COMMIT:
            # a) Guardrails (Zero-Trust): rutas protegidas / secretos / presupuesto.
            if self._policy is not None and resolution.strategy in _applicable:
                spent = self._cost_ledger.spent(pid) if self._cost_ledger else 0.0
                verdict = self._policy.evaluate(paths=paths, spent_usd=spent)
                secret_hits = scan_changes({c.path: c.proposed_content
                                            for c in resolution.accepted_changes})
                if verdict.action == "deny":
                    resolution.strategy = ResolutionStrategy.ESCALATE
                    resolution.explanation = (
                        (resolution.explanation or "") + " | Política: " + "; ".join(verdict.reasons))
                    await self._events.emit(EventType.ANOMALY_DETECTED, AnomalyContext(
                        anomaly_kind="policy_block", actor=self._actor(principal),
                        signals=verdict.reasons, detail="Bloqueado por guardrails (Zero-Trust)."))
                elif verdict.action == "require_approval" or secret_hits:
                    reasons = list(verdict.reasons)
                    reasons += [f"posible secreto — {h}" for h in secret_hits]
                    approval_id = await self._hold_for_approval(intent, resolution, principal, pid, reasons)
                    resolution.strategy = ResolutionStrategy.ESCALATE
                    resolution.explanation = ((resolution.explanation or "")
                                              + " | Requiere aprobación: " + "; ".join(reasons))

            # b) Fusión semántica (en conflicto) + verificación (tests en el loop).
            if self._verifier is not None and resolution.strategy in _applicable:
                gate = await self._merge_and_verify(intent, report, resolution, principal, pid)
                if gate is not None:
                    resolution.strategy, extra = gate
                    resolution.explanation = (resolution.explanation or "") + extra

            # c) Consolidar en el árbol del proyecto.
            if resolution.strategy in _applicable:
                resolution.new_version = await tree.apply(resolution.accepted_changes, principal.subject)
                committed = True
                # Multi-réplica: registra el cambio en el CRDT del proyecto.
                if self._replication is not None:
                    for ch in resolution.accepted_changes:
                        if ch.op is ChangeOp.DELETE:
                            self._replication.remove(pid, ch.path)
                        elif ch.proposed_content is not None:
                            self._replication.record(pid, ch.path, tree.hash_content(ch.proposed_content))
                # Time-travel: registra el commit (con contenido) para poder revertir.
                if self._history is not None:
                    self._history.record(
                        project_id=pid, version=resolution.new_version, actor=principal.subject,
                        message=f"{intent.kind.value}:{intent.intent_id}",
                        files={ch.path: (None if ch.op is ChangeOp.DELETE else ch.proposed_content)
                               for ch in resolution.accepted_changes})
                await self._events.emit(EventType.INTENT_COMMITTED,
                    self._collision_ctx(intent, report, principal, tree, routing_decision, resolution))
                await self._broadcast_files(pid, resolution.new_version,
                                            resolution.accepted_changes, intent.session_id)
                await self._maybe_push(intent, resolution, principal)

        status = (
            "committed" if committed
            else "awaiting_approval" if approval_id
            else "escalate" if resolution.strategy is ResolutionStrategy.ESCALATE
            else "conflict" if report.has_conflict
            else "accepted"
        )
        return IntentResult(
            intent_id=intent.intent_id, status=status, root_version=tree.version,
            project_id=principal.project_id, report=report, resolution=resolution,
            routing=(routing_decision.__dict__ if routing_decision else None),
            detail=(f"Retenido para aprobación humana ({approval_id})." if approval_id else None),
        )

    # ── Auxiliares ─────────────────────────────────────────────────────────────
    def _rate_ok(self, pid: str, subject: str) -> tuple[bool, int]:
        """Freno anti-loop: ¿el actor está dentro del límite de intents/min?"""
        now = time.time()
        key = (pid, subject)
        recent = [t for t in self._intent_times.get(key, []) if now - t < 60.0]
        recent.append(now)
        self._intent_times[key] = recent
        return len(recent) <= self._rate_limit, len(recent)

    async def _maybe_cost_alert(self, pid: str) -> None:
        """Avisa proactivamente al cruzar 80% / 100% del presupuesto del proyecto."""
        budget = getattr(self._policy, "budget_usd", None) if self._policy else None
        if not budget or not self._cost_ledger:
            return
        spent = self._cost_ledger.spent(pid)
        ratio = spent / budget
        done = self._cost_alerted.setdefault(pid, set())
        for thr in (0.8, 1.0):
            if ratio >= thr and thr not in done:
                done.add(thr)
                await self._events.emit(EventType.COST_ALERT, {
                    "project_id": pid, "severity": "severe" if thr >= 1.0 else "moderate",
                    "signals": [f"gasto ${spent:.4f} = {ratio * 100:.0f}% del tope ${budget:.2f}"],
                    "detail": ("Presupuesto AGOTADO — los próximos commits se bloquean."
                               if thr >= 1.0 else "Presupuesto al 80%.")})

    def _run_sandbox(self, intent: Intent) -> list[str]:
        violations: list[str] = []
        for ch in intent.changes:
            if ch.proposed_content and ch.path.endswith(".py"):
                verdict = self._sandbox.inspect(ch.proposed_content, filename=ch.path)
                if not verdict.safe:
                    violations.extend(f"{ch.path}: {v}" for v in verdict.violations)
        return violations

    async def _maybe_push(self, intent: Intent, resolution: Resolution, principal: Principal) -> None:
        files = {c.path: (c.proposed_content or "") for c in resolution.accepted_changes
                 if c.proposed_content is not None}
        pid = principal.project_id or "_default"
        msg = f"VibeSync: consolidación {intent.intent_id} por {principal.subject}"
        await self._push_files(pid, files, msg, intent_id=intent.intent_id)

    async def _push_files(self, pid: str, files: dict[str, str], message: str,
                          *, intent_id: str) -> None:
        if not files:
            return
        project = self._registry.get(pid) if self._registry else None
        push_mode = project.push_mode if project else "cloud"

        if push_mode == "host":
            # El host (IDE del dueño) hace el push a Git; el central solo coordina.
            await self._events.emit(EventType.PUSH_COMPLETED, {
                "intent_id": intent_id, "project_id": pid, "mode": "host",
                "delegated_to": "host", "push_to": (project.remote if project else None)})
            return

        # cloud: el central empuja al remoto (proveedor del proyecto o el global).
        from vibesync.git.base import provider_from_remote
        provider = None
        if project and project.remote and project.auth_token:
            provider = provider_from_remote(project.remote, project.auth_token, project.trunk)
        provider = provider or self._git
        if provider is None:
            return
        result = await provider.push_consolidated(files=files, message=message)
        await self._events.emit(EventType.PUSH_COMPLETED, {
            "intent_id": intent_id, "project_id": pid, "provider": provider.name,
            "mode": "cloud", **result})

    async def _broadcast_files(self, pid: str, version: int | None,
                               changes: list[FileChange], by: str) -> None:
        """Difunde el contenido consolidado a los IDEs del proyecto (sync en vivo)."""
        if self._connections is None or not changes:
            return
        from vibesync.sync.protocol import files_changed_message
        files = {c.path: c.proposed_content for c in changes
                 if c.op is not ChangeOp.DELETE and c.proposed_content is not None}
        deletes = [c.path for c in changes if c.op is ChangeOp.DELETE]
        if not files and not deletes:
            return
        await self._connections.broadcast_to_project(
            pid, files_changed_message(version or 0, files, deletes, by))

    async def _hold_for_approval(self, intent: Intent, resolution: Resolution,
                                 principal: Principal, pid: str, reasons: list[str]) -> str | None:
        """Retiene un COMMIT y crea una solicitud de aprobación humana (HITL)."""
        actor = self._actor(principal)
        if self._approvals is None:                  # sin store: solo escala + avisa
            await self._events.emit(EventType.ANOMALY_DETECTED, AnomalyContext(
                anomaly_kind="approval_needed", actor=actor, signals=reasons,
                detail="Requiere aprobación humana."))
            return None
        changes = [c.model_dump(mode="json") for c in resolution.accepted_changes]
        ap = self._approvals.create(
            project_id=pid, intent_id=intent.intent_id, requested_by=principal.subject,
            paths=[c.path for c in resolution.accepted_changes], reasons=reasons, changes=changes)
        await self._events.emit(EventType.APPROVAL_REQUIRED, {
            "project_id": pid, "approval_id": ap.approval_id, "intent_id": intent.intent_id,
            "severity": "severe", "signals": reasons, "conflicting_paths": ap.paths,
            "actor": actor.model_dump(),
            "detail": f"Aprueba: /approve {ap.approval_id} — Rechaza: /reject {ap.approval_id}"})
        self._audit.record(action="approval.required", principal=principal, paths=ap.paths,
                           outcome="awaiting_approval",
                           detail={"approval_id": ap.approval_id, "reasons": reasons, "project": pid})
        return ap.approval_id

    async def resolve_approval(self, approval_id: str, *, approved: bool,
                               principal: Principal) -> dict:
        """Aplica (o descarta) un COMMIT retenido tras la decisión del admin."""
        if self._approvals is None:
            return {"error": "aprobaciones no configuradas"}
        ap = self._approvals.decide(approval_id, approved=approved, by=principal.subject)
        if ap is None:
            return {"error": "aprobación no encontrada o ya resuelta"}
        self._audit.record(action="approval.resolved", principal=principal, paths=ap.paths,
                           outcome=ap.status, detail={"approval_id": approval_id, "project": ap.project_id})
        if not approved:
            await self._events.emit(EventType.APPROVAL_RESOLVED, {
                "project_id": ap.project_id, "approval_id": approval_id, "decision": "rejected",
                "by": principal.subject, "detail": "Cambios descartados por el admin."})
            return {"approval_id": approval_id, "status": "rejected"}
        # Aprobado → aplica los cambios retenidos al árbol del proyecto.
        tree = self._store.get(ap.project_id)
        changes = [FileChange(**c) for c in ap.changes]
        new_version = await tree.apply(changes, ap.requested_by)
        if self._replication is not None:
            for ch in changes:
                if ch.op is ChangeOp.DELETE:
                    self._replication.remove(ap.project_id, ch.path)
                elif ch.proposed_content is not None:
                    self._replication.record(ap.project_id, ch.path,
                                             tree.hash_content(ch.proposed_content))
        if self._history is not None:
            self._history.record(
                project_id=ap.project_id, version=new_version, actor=ap.requested_by,
                message=f"approval:{approval_id}",
                files={ch.path: (None if ch.op is ChangeOp.DELETE else ch.proposed_content)
                       for ch in changes})
        await self._events.emit(EventType.APPROVAL_RESOLVED, {
            "project_id": ap.project_id, "approval_id": approval_id, "decision": "approved",
            "by": principal.subject, "version": new_version})
        await self._broadcast_files(ap.project_id, new_version, changes, principal.session_id)
        files = {ch.path: (ch.proposed_content or "") for ch in changes
                 if ch.proposed_content is not None}
        await self._push_files(ap.project_id, files,
                               f"VibeSync: commit aprobado {approval_id} por {principal.subject}",
                               intent_id=ap.intent_id)
        return {"approval_id": approval_id, "status": "approved", "version": new_version}

    async def _merge_and_verify(self, intent, report, resolution, principal, pid):
        """Fusión semántica (si hay conflicto) + verificación con tests.

        Devuelve ``(nueva_estrategia, explicación)`` para OVERRIDE, o ``None`` si
        todo OK y se puede consolidar tal cual.
        """
        candidate = {c.path: c.proposed_content for c in resolution.accepted_changes
                     if c.proposed_content is not None}

        if report.has_conflict and self._merger is not None:
            ours = self._read_ours(pid, report.conflicting_paths)
            theirs = {p: candidate.get(p, "") for p in report.conflicting_paths}
            base = {}
            if self._history is not None:           # versión común (3-way real)
                full = self._history.state_at(pid, intent.base_version)
                base = {p: full.get(p, "") for p in report.conflicting_paths}
            outcome = await self._merger.merge(
                conflicting=report.conflicting_paths, base=base, ours=ours, theirs=theirs,
                severity=report.severity)
            if not outcome.mergeable:
                await self._events.emit(EventType.MERGE_FAILED, AnomalyContext(
                    anomaly_kind="unmergeable", actor=self._actor(principal),
                    signals=[outcome.rationale], detail="Conflicto no fusionable automáticamente."))
                return ResolutionStrategy.ESCALATE, " | fusión no posible: " + outcome.rationale
            for ch in resolution.accepted_changes:
                if ch.path in outcome.merged:
                    ch.proposed_content = outcome.merged[ch.path]
            candidate.update(outcome.merged)
            if outcome.by_model:
                resolution.decided_by_model = outcome.by_model

        # Verificación (tests en el loop) sobre el resultado a consolidar.
        if self._verifier is not None and candidate:
            result = await asyncio.to_thread(
                self._verifier.verify, candidate, mirror_path=self._mirror(pid))
            if not result.passed:
                await self._events.emit(EventType.MERGE_FAILED, AnomalyContext(
                    anomaly_kind="verify_failed", actor=self._actor(principal),
                    signals=[result.output[:300]], detail=f"Verificación falló: {result.command}"))
                return ResolutionStrategy.ESCALATE, f" | verificación falló ({result.command})"
            await self._events.emit(EventType.MERGE_VERIFIED, {
                "intent_id": intent.intent_id, "project_id": pid,
                "command": result.command, "files": list(candidate)})
        return None

    def _mirror(self, pid: str) -> str | None:
        if not self._registry:
            return None
        project = self._registry.get(pid)
        return project.mirror_path if project else None

    def _read_ours(self, pid: str, paths: list[str]) -> dict[str, str]:
        mirror = self._mirror(pid)
        ours: dict[str, str] = {}
        if not mirror:
            return ours
        for path in paths:
            fp = os.path.join(mirror, path)
            if os.path.isfile(fp):
                try:
                    with open(fp, encoding="utf-8") as fh:
                        ours[path] = fh.read()
                except OSError:
                    pass
        return ours

    @staticmethod
    def _actor(principal: Principal) -> ActorRef:
        return ActorRef(subject=principal.subject, role=principal.role,
                        agent_kind=principal.agent_kind, session_id=principal.session_id)

    def _collision_ctx(self, intent: Intent, report: ConflictReport, principal: Principal,
                       tree: StateTree, decision=None,
                       resolution: Resolution | None = None) -> CollisionContext:
        return CollisionContext(
            intent_id=intent.intent_id, severity=report.severity,
            complexity_score=report.complexity_score,
            conflicting_paths=report.conflicting_paths, stale_paths=report.stale_paths,
            locked_paths=report.locked_paths, structural_signals=report.structural_signals,
            base_version=intent.base_version, current_version=tree.version,
            actor=self._actor(principal),
            resolved_by_model=(resolution.decided_by_model if resolution else None),
            resolution_strategy=(resolution.strategy.value if resolution else None),
            human_intervention_required=(
                resolution.strategy is ResolutionStrategy.ESCALATE if resolution else False),
            detail=report.detail,
        )
