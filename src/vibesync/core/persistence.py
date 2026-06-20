"""Persistencia ligera del estado operativo (sobrevive reinicios/redeploys).

Sin dependencias: cada store expone ``snapshot() -> dict`` y ``restore(dict)``;
este coordinador los vuelca a JSON en ``state_dir`` (escritura atómica) de forma
periódica y al apagar, y los recarga al arrancar. Es lo que hace que en un VPS un
redeploy NO borre proyectos, invitaciones, tareas, aprobaciones, etc. (el
historial de commits ya persistía aparte en ``data/history.jsonl``).

Para escala multi-réplica real, esto se sustituye por Postgres/Redis conservando
la misma interfaz snapshot/restore (ver docs/architecture.md).
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Protocol


class Persistable(Protocol):
    def snapshot(self) -> dict: ...
    def restore(self, data: dict) -> None: ...


class StatePersister:
    def __init__(self, store_dir: str | Path, stores: dict[str, Persistable]) -> None:
        self._dir = Path(store_dir)
        self._stores = stores
        self._task: asyncio.Task | None = None

    # ── Carga / guardado ────────────────────────────────────────────────────
    def load_all(self) -> None:
        for name, store in self._stores.items():
            data = self._load(name)
            if data is None:
                continue
            try:
                store.restore(data)
            except Exception:  # noqa: BLE001 - un snapshot corrupto no debe tumbar el arranque
                pass

    def save_all(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        for name, store in self._stores.items():
            try:
                self._dump(name, store.snapshot())
            except Exception:  # noqa: BLE001 - aislar fallos por store
                pass

    def _load(self, name: str) -> dict | None:
        path = self._dir / f"{name}.json"
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _dump(self, name: str, data: dict) -> None:
        path = self._dir / f"{name}.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)  # reemplazo atómico (no deja archivos a medias)

    # ── Ciclo de vida (flush periódico + al apagar) ───────────────────────────
    def start(self, interval: float = 10.0) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(interval), name="vibesync-persist")

    async def _run(self, interval: float) -> None:
        while True:
            await asyncio.sleep(interval)
            self.save_all()

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self.save_all()  # flush final en apagado limpio
