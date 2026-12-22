"""Ajustes de ZeroAgents: qué agentes salen en el panel y de cuáles se enseñan los límites de uso
(los de 5 horas y los semanales). Se guardan en ~/.config/zeroagents/config.json:

    {"agentes": {"claude-code": true, "codex": true, "opencode": false},
     "limites": {"claude-code": true, "codex": false},
     "avisos": {"claude-code": true, "codex": false}}

`avisos` son las notificaciones al acercarte a un límite y cuando se renueva.

Lo que no aparece en el archivo cuenta como activado, así que un agente nuevo sale sin tocar nada.
El monitor relee el archivo en cada refresco: lo que cambies en la TUI, en la GUI o con
`zeroagents ajustes` se ve enseguida en todas partes.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from zeroagents import store

SECCIONES = ("agentes", "limites", "avisos")


def config_path() -> Path:
    if override := os.environ.get("ZEROAGENTS_CONFIG"):
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "ZeroAgents" / "config.json"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ZeroAgents" / "config.json"
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "zeroagents" / "config.json"


def load() -> dict[str, dict[str, bool]]:
    """Los ajustes, siempre con todas las secciones; lo que no sea true/false se ignora."""
    data = store.read_json(config_path()) or {}
    out: dict[str, dict[str, bool]] = {}
    for seccion in SECCIONES:
        valores = data.get(seccion) if isinstance(data, dict) else None
        out[seccion] = {k: v for k, v in (valores or {}).items()
                        if isinstance(k, str) and isinstance(v, bool)} if isinstance(valores, dict) else {}
    return out


def enabled(cfg: dict[str, dict[str, bool]], seccion: str, platform: str) -> bool:
    return cfg.get(seccion, {}).get(platform, True)


def set_values(seccion: str, values: dict[str, bool]) -> dict[str, dict[str, bool]]:
    """Cambia unos cuantos valores de una sección y guarda (con bloqueo, por si la GUI escribe a la vez)."""
    if seccion not in SECCIONES:
        raise ValueError(f"sección desconocida: {seccion}")

    def cambio(data: dict) -> None:
        actual = data.get(seccion)
        if not isinstance(actual, dict):
            actual = {}
        actual.update(values)
        data[seccion] = actual

    store.update_json(config_path(), cambio, indent=2)
    return load()


def as_json(cfg: dict[str, dict[str, bool]]) -> str:
    return json.dumps(cfg, ensure_ascii=False, indent=2, sort_keys=True)
