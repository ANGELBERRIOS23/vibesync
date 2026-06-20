"""Entrega de webhooks: firma HMAC-SHA256 + reintentos con backoff.

La firma viaja en cabeceras (no en el cuerpo) para que el receptor pueda
verificar el payload crudo byte-a-byte:

    X-VibeSync-Event      el tipo de evento (atajo para enrutar en n8n)
    X-VibeSync-Delivery   id único de entrega (dedupe de reintentos)
    X-VibeSync-Timestamp  epoch en segundos (rechazar entregas viejas)
    X-VibeSync-Signature  sha256=<hmac-hex de  "{timestamp}.{body}">
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
import uuid

import httpx

from vibesync.events.schemas import WebhookEnvelope


def sign_payload(secret: str, timestamp: int, body: bytes) -> str:
    """HMAC-SHA256 de ``"{timestamp}.{body}"`` → ``sha256=<hex>``."""
    mac = hmac.new(secret.encode("utf-8"), digestmod=hashlib.sha256)
    mac.update(str(timestamp).encode("utf-8"))
    mac.update(b".")
    mac.update(body)
    return "sha256=" + mac.hexdigest()


class WebhookSender:
    """Cliente de entrega de webhooks reutilizable (un ``httpx.AsyncClient``)."""

    def __init__(
        self,
        *,
        targets: list[str],
        signing_secret: str,
        timeout: float = 5.0,
        max_retries: int = 3,
    ) -> None:
        self._targets = targets
        self._secret = signing_secret
        self._max_retries = max_retries
        self._client = httpx.AsyncClient(timeout=timeout)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def deliver(self, envelope: WebhookEnvelope) -> list[dict]:
        """Entrega ``envelope`` a todos los destinos. Devuelve un resumen por destino."""
        body = json.dumps(envelope.model_dump(mode="json"), ensure_ascii=False).encode("utf-8")
        results = await asyncio.gather(
            *(self._deliver_one(url, envelope.event.value, body) for url in self._targets),
            return_exceptions=True,
        )
        summary: list[dict] = []
        for url, res in zip(self._targets, results):
            if isinstance(res, Exception):
                summary.append({"target": url, "ok": False, "error": str(res)})
            else:
                summary.append(res)
        return summary

    async def _deliver_one(self, url: str, event: str, body: bytes) -> dict:
        delivery_id = uuid.uuid4().hex
        last_error: str | None = None
        for attempt in range(1, self._max_retries + 1):
            timestamp = int(time.time())
            headers = {
                "Content-Type": "application/json",
                "User-Agent": "VibeSync-Webhook/1.0",
                "X-VibeSync-Event": event,
                "X-VibeSync-Delivery": delivery_id,
                "X-VibeSync-Timestamp": str(timestamp),
                "X-VibeSync-Signature": sign_payload(self._secret, timestamp, body),
            }
            try:
                resp = await self._client.post(url, content=body, headers=headers)
                if 200 <= resp.status_code < 300:
                    return {
                        "target": url,
                        "ok": True,
                        "status": resp.status_code,
                        "attempts": attempt,
                        "delivery_id": delivery_id,
                    }
                last_error = f"HTTP {resp.status_code}"
            except httpx.HTTPError as exc:
                last_error = str(exc)
            # Backoff exponencial (0.5s, 1s, 2s…) salvo en el último intento.
            if attempt < self._max_retries:
                await asyncio.sleep(0.5 * 2 ** (attempt - 1))
        return {"target": url, "ok": False, "error": last_error, "attempts": self._max_retries}
