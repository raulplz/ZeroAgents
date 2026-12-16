"""Adaptadores por plataforma. Para añadir una (p. ej. Codex), crea un módulo
con una clase que implemente `Adapter` y regístrala en `ADAPTERS`."""

from __future__ import annotations

from zeroagents.adapters.base import Adapter
from zeroagents.adapters.codex import CodexAdapter

ADAPTERS: dict[str, type[Adapter]] = {
    CodexAdapter.platform: CodexAdapter,
}
