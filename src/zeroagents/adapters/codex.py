"""Metadatos locales de Codex CLI. No se exportan prompts ni respuestas."""
import copy
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from zeroagents.adapters.base import Adapter
from zeroagents.model import Agent, Limits, Status
from zeroagents.paths import state_dir
from zeroagents.store import read_json


def sessions():
    return Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "sessions"


def open_files():
    result = {}
    for comm in Path("/proc").glob("[0-9]*/comm"):
        try:
            if not comm.read_text().strip().startswith("codex"):
                continue
            for fd in (comm.parent / "fd").iterdir():
                try:
                    path = fd.readlink()
                    if path.name.startswith("rollout-"):
                        result[path] = int(comm.parent.name)
                except OSError:
                    continue
        except OSError:
            continue
    return result


def _epoch(ts):
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def read_session(path, stamp, pid):
    with path.open("rb") as file:
        meta = json.loads(file.readline())["payload"]
        cwd = meta.get("cwd") or ""
        agent = Agent("codex", meta["id"], Path(cwd).name or "Codex", cwd,
                      last_activity=stamp, pid=pid)
        limits = None
        # La GUI consulta en cada refresco. Acotar el trabajo por hilo.
        offset = path.stat().st_size - 524288
        if offset > file.tell():
            file.seek(offset)
            file.readline()
        for line in file:
            if b'"event_msg"' not in line and b'"turn_context"' not in line:
                continue
            try:
                item = json.loads(line)
            except ValueError:
                continue
            p = item.get("payload") or {}
            if item.get("type") == "turn_context":
                agent.model, agent.effort = p.get("model"), p.get("effort")
                agent.mode = (p.get("sandbox_policy") or {}).get("type")
                continue
            if item.get("type") != "event_msg":
                continue
            event = p.get("type")
            if event in ("task_started", "turn_started", "exec_command_begin", "agent_message"):
                agent.status = Status.WORKING
            elif event in ("task_complete", "turn_complete", "turn_aborted"):
                agent.status = Status.YOUR_TURN
            elif event == "request_user_input":
                agent.status = Status.QUESTION
            elif event == "exec_approval_request":
                agent.status = Status.PERMISSION
            elif event == "token_count":
                info = p.get("info") or {}
                total = info.get("total_token_usage") or {}
                u = agent.usage
                u.cache_read_tokens = total.get("cached_input_tokens") or 0
                u.input_tokens = max(0, (total.get("input_tokens") or 0) - u.cache_read_tokens)
                u.output_tokens = total.get("output_tokens") or 0
                u.context_size = info.get("model_context_window")
                used = (info.get("last_token_usage") or {}).get("total_tokens")
                if used and u.context_size:
                    u.context_pct = min(100, 100 * used / u.context_size)
                rates = p.get("rate_limits") or {}
                for key in ("primary", "secondary"):
                    win = rates.get(key) or {}
                    prefix = {300: "five_hour", 10080: "seven_day"}.get(win.get("window_minutes"))
                    if prefix:
                        limits = limits or Limits()
                        limits.observed_at = _epoch(item.get("timestamp")) or stamp
                        setattr(limits, prefix + "_pct", win.get("used_percent"))
                        setattr(limits, prefix + "_resets", win.get("resets_at"))
        return agent, limits


RECIENTES = 5    # registros cerrados en los que buscar los límites más recientes


class CodexAdapter(Adapter):
    platform = "codex"
    label = "Codex"

    def __init__(self):
        self._leidas = {}   # ruta -> ((tamaño, fecha), agente, límites)

    def _sesion(self, path, st, pid):
        """Solo se relee si el registro ha cambiado."""
        clave = (st.st_size, st.st_mtime_ns)
        if self._leidas.get(path, (None,))[0] != clave:
            self._leidas[path] = (clave, *read_session(path, st.st_mtime, None))
        _, agent, limits = self._leidas[path]
        agent = copy.deepcopy(agent)    # quien lo recibe lo modifica
        agent.pid = pid
        return agent, copy.copy(limits)

    def collect(self, include_ended=False):
        now = time.time()
        opened = open_files()
        agents, latest = [], None
        registros = []
        for path in sessions().glob("*/*/*/rollout-*.jsonl"):
            try:
                registros.append((path, path.stat()))
            except OSError:
                continue
        # Los límites son de la cuenta: cuentan también los de las últimas sesiones ya cerradas.
        registros.sort(key=lambda r: r[1].st_mtime, reverse=True)
        for i, (path, st) in enumerate(registros):
            try:
                stamp = st.st_mtime
                pid = opened.get(path)
                sale = pid or now - stamp <= (86400 if include_ended else 900)
                if not sale and i >= RECIENTES:
                    continue
                agent, limits = self._sesion(path, st, pid)
                if limits and (not latest or limits.observed_at > latest.observed_at):
                    latest = limits
                if not sale:
                    continue
                if re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", agent.id):
                    hook = read_json(state_dir() / "codex" / f"{agent.id}.json")
                    if isinstance(hook, dict) and hook.get("t", 0) >= stamp - 2:
                        agent.status = Status.__members__.get(hook.get("status"), agent.status)
                if not pid and now - stamp > 900:
                    agent.alive, agent.status = False, Status.ENDED
                agents.append(agent)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                continue
        return agents, latest


def ingest_hook(data):
    """Solo persiste metadatos. Nunca decide permisos ni copia entradas o resultados."""
    from zeroagents import store
    from zeroagents.paths import platform_dir

    sid = data.get("session_id")
    event = data.get("hook_event_name")
    if not isinstance(sid, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", sid):
        return
    directory = platform_dir("codex")
    now = time.time()
    if event in ("SubagentStart", "SubagentStop"):
        start = event == "SubagentStart"
        role = str(data.get("agent_type") or "agente")
        if not re.fullmatch(r"[\w-]{1,64}", role):
            role = "agente"
        store.append_event(directory / f"{sid}.messages.jsonl", {
            "t": now, "sesion": sid, "kind": "encargo" if start else "entrega",
            "de": "Codex" if start else role, "para": role if start else "Codex",
            "texto": "Inicio del subagente" if start else "Fin del subagente, resultado sin verificar",
        })
        return
    status = {"PermissionRequest": "PERMISSION", "UserPromptSubmit": "WORKING",
              "PostToolUse": "WORKING", "Stop": "YOUR_TURN", "Interrupt": "YOUR_TURN"}.get(event)
    if status:
        store.write_atomic(directory / f"{sid}.json", json.dumps({"t": now, "status": status}))
