"""Junta los agentes de todas las plataformas en una sola vista."""

from __future__ import annotations

import sys

from zeroagents import avisos, config
from zeroagents.adapters import ADAPTERS
from zeroagents.model import Snapshot


class Monitor:
    def __init__(self) -> None:
        self.adapters = [cls() for cls in ADAPTERS.values()]

    def snapshot(self, include_ended: bool = False) -> Snapshot:
        cfg = config.load()  # se relee siempre: los ajustes cambian sin reiniciar nada
        agents, limits = [], {}
        for adapter in self.adapters:
            if not config.enabled(cfg, "agentes", adapter.platform):
                continue
            try:
                found, lim = adapter.collect(include_ended)
            except Exception as exc:  # un lector roto no debe tumbar el panel entero
                print(f"zeroagents: {adapter.platform}: {exc}", file=sys.stderr)
                continue
            agents.extend(found)
            if lim and config.enabled(cfg, "limites", adapter.platform):
                limits[adapter.platform] = avisos.al_dia(lim)
        # Primero lo que te necesita; dentro de cada estado, lo más reciente.
        agents.sort(key=lambda a: (a.status.rank, -(a.last_activity or 0)))
        return Snapshot(agents=agents, limits=limits)
