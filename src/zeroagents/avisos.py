"""Avisos de los límites de uso: al llegar al 80 % y al 95 % de una ventana (5 h o semana) y
cuando se renueva una de la que ya se avisó.

Los comprueban la statusline de Claude Code, la TUI y la GUI. Lo ya avisado se guarda en
`avisos-limites.json` bajo bloqueo, así que cada aviso sale una sola vez aunque coincidan.
"""

from __future__ import annotations

import time
from pathlib import Path

from zeroagents import store
from zeroagents.model import Limits
from zeroagents.paths import state_dir

NIVELES = (95, 80)
VENTANAS = (("five_hour", "5 h"), ("seven_day", "semanal"))
MARGEN_S = 600            # la hora de renovación baila unos segundos entre lecturas
RENOVADO_MAX_S = 3600     # si te enteras mucho después, el aviso ya no sirve
NOMBRES = {"claude-code": "Claude", "codex": "Codex", "opencode": "OpenCode"}


def path() -> Path:
    return state_dir() / "avisos-limites.json"


def al_dia(lim: Limits, now: float | None = None) -> Limits:
    """La última lectura puede ser anterior a la renovación: una ventana ya vencida está a cero."""
    now = now or time.time()
    for campo, _ in VENTANAS:
        resets = getattr(lim, f"{campo}_resets")
        if resets and resets <= now and getattr(lim, f"{campo}_pct") is not None:
            setattr(lim, f"{campo}_pct", 0.0)
            setattr(lim, f"{campo}_resets", None)
    return lim


def _calcular(data: dict, platform: str, lim: Limits | None, now: float) -> list[tuple[str, str, bool]]:
    """Actualiza `data` y devuelve los avisos (título, texto, urgente) que tocan."""
    nombre = NOMBRES.get(platform, platform)
    out = []
    for campo, etiqueta in VENTANAS:
        clave = f"{platform}:{campo}"
        previo = data.get(clave) if isinstance(data.get(clave), dict) else None
        if previo and (previo.get("resets") or 0) <= now:
            if now - (previo.get("resets") or 0) <= RENOVADO_MAX_S:
                out.append((f"{nombre} · límite {etiqueta} renovado", "Ya puedes seguir.", False))
            del data[clave]
            previo = None
        pct = getattr(lim, f"{campo}_pct") if lim else None
        resets = getattr(lim, f"{campo}_resets") if lim else None
        if pct is None or not resets or resets <= now:
            continue
        if previo and abs(previo["resets"] - resets) > MARGEN_S:
            previo = None      # es otra ventana
        nivel = next((n for n in NIVELES if pct >= n), 0)
        if nivel > (previo or {}).get("nivel", 0):
            data[clave] = {"resets": resets, "nivel": nivel}
            hora = time.strftime("%H:%M" if resets - now < 86400 else "%d/%m a las %H:%M", time.localtime(resets))
            out.append((f"{nombre} · límite {etiqueta} al {pct:.0f} %", f"Se renueva: {hora}.", nivel == 95))
    return out


def revisar(limites: dict[str, Limits], now: float | None = None) -> list[tuple[str, str, bool]]:
    """Los avisos nuevos. Solo toma el bloqueo si hay algo que cambiar."""
    now = now or time.time()
    previa = store.read_json(path())
    previa = previa if isinstance(previa, dict) else {}
    plataformas = set(limites) | {k.partition(":")[0] for k in previa}
    ensayo = dict(previa)
    for p in plataformas:
        _calcular(ensayo, p, limites.get(p), now)
    if ensayo == previa:
        return []
    out: list[tuple[str, str, bool]] = []

    def cambio(data: dict) -> None:
        for p in plataformas:
            out.extend(_calcular(data, p, limites.get(p), now))

    store.update_json(path(), cambio)
    return out


def enviar(limites: dict[str, Limits]) -> None:
    """Notifica lo nuevo, según los ajustes. Nunca lanza: un aviso no debe tumbar nada."""
    from zeroagents import config
    from zeroagents.notify import send

    try:
        cfg = config.load()
        for titulo, texto, urgente in revisar(
                {p: lim for p, lim in limites.items() if config.enabled(cfg, "avisos", p)}):
            send(titulo, texto, urgent=urgente)
    except (OSError, ValueError, TypeError, KeyError):
        pass
