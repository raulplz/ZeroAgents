"""Sesiones de OpenCode (cualquier proveedor: DeepSeek, OpenRouter, Anthropic… o modelos locales
con Ollama, LM Studio o llama.cpp). Solo lee metadatos: título, carpeta, modelo, tokens y coste;
nunca el texto de los mensajes.

OpenCode guarda los datos en ~/.local/share/opencode (o $XDG_DATA_HOME/opencode):
  - las versiones nuevas, en una base SQLite `opencode.db` (tablas `session` y `message`, con el
    mensaje en una columna JSON `data`);
  - las antiguas, en archivos: storage/session/<proyecto>/<id>.json y storage/message/<id>/*.json.
Se mira qué columnas hay antes de leer, y lo que no se entienda se ignora sin romper el panel.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

from zeroagents.adapters.base import Adapter
from zeroagents.model import Agent, Status

PLATFORM = "opencode"
LOCALES = {"ollama", "lmstudio", "llama.cpp", "llamacpp", "llama-cpp", "local", "vllm", "localai", "jan"}
RECIENTE_S = 900          # sin proceso abierto, una sesión tocada hace menos de esto cuenta como viva
CERRADAS_S = 86400        # con «mostrar cerradas», las de las últimas 24 h
MENSAJES = 200            # mensajes que se leen por sesión, como mucho


def data_dir() -> Path:
    if override := os.environ.get("ZEROAGENTS_OPENCODE_DIR"):
        return Path(override)
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "opencode"


def _segundos(t) -> float | None:
    """OpenCode guarda milisegundos; se aceptan también segundos por si acaso."""
    if isinstance(t, bool) or not isinstance(t, (int, float)) or t <= 0:
        return None
    return t / 1000 if t > 1e11 else float(t)


def procesos() -> dict[str, int]:
    """Carpeta de trabajo → pid de cada OpenCode abierto (por la línea de órdenes, no por el nombre,
    porque según cómo se instale el proceso se llama opencode, node o bun)."""
    out: dict[str, int] = {}
    for d in Path("/proc").glob("[0-9]*"):
        try:
            cmd = (d / "cmdline").read_bytes().split(b"\0")
            if not any(Path(p.decode(errors="ignore")).name in ("opencode", "opencode.js") for p in cmd[:3] if p):
                continue
            out[str((d / "cwd").resolve())] = int(d.name)
        except (OSError, ValueError):
            continue
    return out


def modelo(provider: str | None, model: str | None) -> str | None:
    if not model:
        return None
    p = (provider or "").lower()
    if p in LOCALES:
        return f"{model} · local"
    return model if not p or p in model.lower() else f"{model} · {p}"


def aplicar_mensajes(agent: Agent, mensajes: list[dict]) -> None:
    """Suma tokens y coste y deduce el estado a partir de los mensajes (del más antiguo al último)."""
    u = agent.usage
    ultimo = None
    for m in mensajes:
        if not isinstance(m, dict):
            continue
        ultimo = m
        if m.get("role") != "assistant":
            continue
        u.requests += 1
        tok = m.get("tokens") if isinstance(m.get("tokens"), dict) else {}
        cache = tok.get("cache") if isinstance(tok.get("cache"), dict) else {}
        num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else 0
        u.input_tokens += int(num(tok.get("input")) + num(cache.get("write")))
        u.output_tokens += int(num(tok.get("output")) + num(tok.get("reasoning")))
        u.cache_read_tokens += int(num(cache.get("read")))
        if num(m.get("cost")):
            u.cost_usd = (u.cost_usd or 0) + float(m["cost"])
        agent.model = modelo(m.get("providerID"), m.get("modelID")) or agent.model
        modo = m.get("mode") or m.get("agent")
        if isinstance(modo, str) and len(modo) <= 32:
            agent.mode = modo
    if ultimo is None:
        return
    t = ultimo.get("time") if isinstance(ultimo.get("time"), dict) else {}
    if ultimo.get("role") == "user":
        agent.status = Status.WORKING          # ha llegado tu mensaje y aún no hay respuesta
    elif ultimo.get("role") == "assistant":
        agent.status = Status.YOUR_TURN if t.get("completed") or ultimo.get("error") else Status.WORKING


def _sqlite(db: Path, desde_ms: int) -> list[tuple[dict, list[dict]]]:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=0.3)
    try:
        cols = lambda t: {r[1] for r in con.execute(f"PRAGMA table_info({t})")}
        cs, cm = cols("session"), cols("message")
        if not {"id", "time_updated"} <= cs or not {"session_id", "data"} <= cm:
            return []
        campos = [c for c in ("id", "title", "directory", "parent_id", "time_created", "time_updated") if c in cs]
        orden_m = "time_created" if "time_created" in cm else "rowid"
        out = []
        for fila in con.execute(f"SELECT {', '.join(campos)} FROM session WHERE time_updated >= ? "
                                "ORDER BY time_updated DESC LIMIT 100", (desde_ms,)):
            s = dict(zip(campos, fila))
            info = {"id": s.get("id"), "title": s.get("title"), "directory": s.get("directory"),
                    "parentID": s.get("parent_id"), "time": {"updated": s.get("time_updated")}}
            msgs = []
            for (data,) in con.execute(f"SELECT data FROM message WHERE session_id = ? "
                                       f"ORDER BY {orden_m} DESC LIMIT {MENSAJES}", (s.get("id"),)):
                try:
                    msgs.append(json.loads(data))
                except (TypeError, ValueError):
                    continue
            out.append((info, msgs[::-1]))
        return out
    finally:
        con.close()


def _archivos(storage: Path, desde: float) -> list[tuple[dict, list[dict]]]:
    out = []
    for path in storage.glob("session/*/*.json"):
        try:
            if path.stat().st_mtime < desde:
                continue
            info = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(info, dict) or not isinstance(info.get("id"), str):
                continue
            msgs = []
            for mp in sorted((storage / "message" / info["id"]).glob("*.json"))[-MENSAJES:]:
                try:
                    msgs.append(json.loads(mp.read_text(encoding="utf-8")))
                except (OSError, ValueError):
                    continue
            msgs.sort(key=lambda m: ((m.get("time") or {}).get("created") or 0) if isinstance(m, dict) else 0)
            out.append((info, msgs))
        except (OSError, ValueError):
            continue
    return out


class OpenCodeAdapter(Adapter):
    platform = PLATFORM
    label = "OpenCode"
    has_limits = False

    def collect(self, include_ended: bool = False):
        base = data_dir()
        now = time.time()
        desde = now - (CERRADAS_S if include_ended else RECIENTE_S * 4)
        sesiones: list[tuple[dict, list[dict]]] = []
        if (base / "opencode.db").is_file():
            try:
                sesiones = _sqlite(base / "opencode.db", int(desde * 1000))
            except sqlite3.Error:
                sesiones = []
        if not sesiones and (base / "storage").is_dir():
            sesiones = _archivos(base / "storage", desde)
        if not sesiones:
            return [], None

        abiertos = procesos()
        hijos: dict[str, int] = {}
        agentes: list[Agent] = []
        con_pid: dict[int, Agent] = {}
        for info, msgs in sorted(sesiones, key=lambda s: _segundos((s[0].get("time") or {}).get("updated")) or 0,
                                 reverse=True):
            sid = info.get("id")
            if not isinstance(sid, str) or not 0 < len(sid) <= 128:
                continue
            if isinstance(info.get("parentID"), str):   # subagente: se cuenta en su sesión madre
                hijos[info["parentID"]] = hijos.get(info["parentID"], 0) + 1
                continue
            cwd = info.get("directory") if isinstance(info.get("directory"), str) else ""
            titulo = info.get("title") if isinstance(info.get("title"), str) else ""
            visto = _segundos((info.get("time") or {}).get("updated"))
            agent = Agent(PLATFORM, sid, (titulo or Path(cwd).name or "OpenCode")[:80], cwd,
                          last_activity=visto)
            aplicar_mensajes(agent, msgs)
            pid = abiertos.get(str(Path(cwd).resolve())) if cwd else None
            if pid and pid not in con_pid:   # el proceso de esa carpeta, para su sesión más reciente
                con_pid[pid] = agent
                agent.pid = pid
            elif not visto or now - visto > RECIENTE_S:
                agent.alive, agent.status = False, Status.ENDED
            if agent.alive or include_ended:
                agentes.append(agent)
        for a in agentes:
            a.subagents = hijos.get(a.id, 0)
        return agentes, None   # OpenCode no da límites de uso de la cuenta
