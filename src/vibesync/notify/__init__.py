"""Mensajería del agente central: notifica y recibe comandos del admin.

Telegram (oficial), WhatsApp Cloud API (oficial) y un canal webhook genérico
(para puentes no oficiales tipo openwa, bajo tu propio riesgo). El Host registra
destinatarios; los de rol ``admin`` además pueden comandar al agente, el resto
solo recibe avisos.
"""
from __future__ import annotations

from vibesync.notify.notifier import Notifier
from vibesync.notify.recipients import Recipient, RecipientStore

__all__ = ["Notifier", "Recipient", "RecipientStore"]
