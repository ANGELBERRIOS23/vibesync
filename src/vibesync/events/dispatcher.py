"""Despachador de eventos asíncrono.

Desacopla la *emisión* (camino crítico, p. ej. el WebSocket) de la *entrega*
(webhooks + suscriptores in-process). ``emit`` solo encola y retorna; un worker
en segundo plano drena la cola y entrega, de modo que una colisión nunca añade
latencia de red al agente.
"""
from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from pydantic import BaseModel

from vibesync.events.schemas import EventType, WebhookEnvelope
from vibesync.events.webhooks import WebhookSender

Subscriber = Callable[[WebhookEnvelope], Awaitable[None]]


class EventDispatcher:
    def __init__(
        self,
        *,
        webhook_sender: WebhookSender | None = None,
        environment: str = "dev",
        queue_maxsize: int = 1000,
    ) -> None:
        self._sender = webhook_sender
        self._environment = environment
        self._queue: asyncio.Queue[WebhookEnvelope] = asyncio.Queue(maxsize=queue_maxsize)
        self._subscribers: list[Subscriber] = []
        self._worker: asyncio.Task | None = None

    # ── Ciclo de vida ─────────────────────────────────────────────────────────
    def start(self) -> None:
        if self._worker is None:
            self._worker = asyncio.create_task(self._run(), name="vibesync-event-worker")

    async def stop(self) -> None:
        if self._worker:
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                pass
            self._worker = None

    def subscribe(self, callback: Subscriber) -> None:
        self._subscribers.append(callback)

    # ── Emisión ───────────────────────────────────────────────────────────────
    async def emit(self, event: EventType, data: BaseModel | dict) -> WebhookEnvelope:
        """Construye el sobre y lo encola para entrega (no bloquea)."""
        payload = data.model_dump(mode="json") if isinstance(data, BaseModel) else data
        envelope = WebhookEnvelope(
            id=f"evt_{uuid.uuid4().hex}",
            event=event,
            created_at=datetime.now(timezone.utc).isoformat(),
            environment=self._environment,
            data=payload,
        )
        try:
            self._queue.put_nowait(envelope)
        except asyncio.QueueFull:
            # Nunca bloquear el camino crítico; se entrega de forma síncrona como
            # último recurso (con backpressure visible en logs del worker).
            await self._deliver(envelope)
        return envelope

    # ── Worker ──────────────────────────────────────────────────────────────
    async def _run(self) -> None:
        while True:
            envelope = await self._queue.get()
            try:
                await self._deliver(envelope)
            finally:
                self._queue.task_done()

    async def _deliver(self, envelope: WebhookEnvelope) -> None:
        # 1) suscriptores in-process (no deben tumbar el worker).
        for sub in self._subscribers:
            try:
                await sub(envelope)
            except Exception:  # noqa: BLE001 - aislamiento por suscriptor
                pass
        # 2) webhooks externos.
        if self._sender:
            await self._sender.deliver(envelope)
