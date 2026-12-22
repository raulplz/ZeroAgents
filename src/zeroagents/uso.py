"""Historial de uso: tokens por día, modelo y proyecto, de los registros de Claude Code y Codex.

Solo se guardan sumas (nunca texto) en `uso.json`. De cada registro se recuerda hasta dónde se
leyó, así que las siguientes veces solo se lee lo nuevo. Claude Code borra sus transcripciones
antiguas; lo ya sumado se conserva.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from zeroagents import store
from zeroagents.paths import claude_dir, state_dir

VERSION = 1
CAMPOS = ("entrada", "salida", "cache", "peticiones")   # el orden en que se guardan
RIDS = 64   # una respuesta ocupa varias líneas seguidas con el mismo uso


def path() -> Path:
    return state_dir() / "uso.json"


def _dia(ts: str | None) -> str | None:
    try:
        return datetime.fromisoformat((ts or "").replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d")
    except ValueError:
        return None


def _sumar(reg: dict, dia: str, modelo: str, valores: tuple[int, int, int, int]) -> None:
    fila = reg["dias"].setdefault(dia, {}).setdefault(modelo, [0, 0, 0, 0])
    for i, v in enumerate(valores):
        fila[i] += v


def _claude(reg: dict, d: dict) -> None:
    if not reg.get("cwd") and d.get("cwd"):
        reg["cwd"] = d["cwd"]
    msg = d.get("message") or {}
    uso, modelo, dia = msg.get("usage"), msg.get("model") or "", _dia(d.get("timestamp"))
    if d.get("type") != "assistant" or not uso or not dia or modelo.startswith("<"):
        return
    rid = d.get("requestId") or msg.get("id")
    if rid in reg["rids"]:
        return
    reg["rids"] = [*reg["rids"], rid][-RIDS:]
    _sumar(reg, dia, modelo or "?", (
        (uso.get("input_tokens") or 0) + (uso.get("cache_creation_input_tokens") or 0),
        uso.get("output_tokens") or 0, uso.get("cache_read_input_tokens") or 0, 1))


def _codex(reg: dict, d: dict) -> None:
    p = d.get("payload") or {}
    if d.get("type") == "session_meta":
        reg["cwd"] = reg.get("cwd") or p.get("cwd")
    elif d.get("type") == "turn_context":
        reg["modelo"] = p.get("model") or reg.get("modelo")
    elif p.get("type") == "token_count":
        total = (p.get("info") or {}).get("total_token_usage") or {}
        dia = _dia(d.get("timestamp"))
        if not total or not dia:
            return
        cache = total.get("cached_input_tokens") or 0
        ahora = [max(0, (total.get("input_tokens") or 0) - cache), total.get("output_tokens") or 0, cache]
        antes = reg.get("total") or [0, 0, 0]
        if ahora == antes:
            return
        # El registro da acumulados; si bajan, el contador ha vuelto a empezar.
        base = antes if all(a >= b for a, b in zip(ahora, antes)) else [0, 0, 0]
        reg["total"] = ahora
        _sumar(reg, dia, reg.get("modelo") or "?", (*(a - b for a, b in zip(ahora, base)), 1))


FUENTES = {
    "claude-code": (lambda: (claude_dir() / "projects").glob("**/*.jsonl"), _claude,
                    lambda raw: b'"usage"' in raw or b'"cwd"' in raw[:2000]),
    "codex": (lambda: _codex_dir().glob("*/*/*/rollout-*.jsonl"), _codex,
              lambda raw: b'"token_count"' in raw or b'"turn_context"' in raw or b'"session_meta"' in raw),
}


def _codex_dir() -> Path:
    from zeroagents.adapters.codex import sessions

    return sessions()


def _actualizar(data: dict) -> None:
    if data.get("version") != VERSION:
        data.clear()
        data["version"] = VERSION
    archivos = data.setdefault("archivos", {})
    for plataforma, (buscar, aplicar, interesa) in FUENTES.items():
        for f in buscar():
            try:
                size = f.stat().st_size
            except OSError:
                continue
            reg = archivos.get(str(f))
            if reg and reg["offset"] == size:
                continue
            if not reg or size < reg["offset"]:
                reg = {"plataforma": plataforma, "offset": 0, "cwd": None, "dias": {}, "rids": []}
            tail = store.JsonlTail(f)
            tail.offset = reg["offset"]
            for d in tail.iter_new(interesa):
                try:
                    aplicar(reg, d)
                except (TypeError, AttributeError, ValueError):
                    continue    # una línea con otro formato no estropea el resto
            reg["offset"] = tail.offset
            archivos[str(f)] = reg


def actualizar() -> dict:
    return store.update_json(path(), _actualizar)


def _vacio() -> dict:
    return dict.fromkeys(CAMPOS, 0)


def _acumular(dest: dict, fila: list[int]) -> None:
    for campo, v in zip(CAMPOS, fila):
        dest[campo] += v


def resumen(data: dict, dias: int = 14, hoy: str | None = None) -> dict:
    """Sumas de los últimos `dias` días (con los días sin uso a cero)."""
    fin = datetime.strptime(hoy, "%Y-%m-%d") if hoy else datetime.now()
    fechas = [(fin - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(dias - 1, -1, -1)]
    por_dia = {f: _vacio() for f in fechas}
    modelos: dict = defaultdict(_vacio)
    proyectos: dict = defaultdict(_vacio)
    total = _vacio()
    for reg in (data.get("archivos") or {}).values():
        for dia, filas in reg["dias"].items():
            if dia not in por_dia:
                continue
            for modelo, fila in filas.items():
                for dest in (por_dia[dia], modelos[(reg["plataforma"], modelo)],
                             proyectos[reg.get("cwd") or "?"], total):
                    _acumular(dest, fila)

    def nuevos(x: dict) -> int:
        return x["entrada"] + x["salida"]

    return {
        "actualizado": time.time(),
        "total": total,
        "dias": [{"dia": f, **v} for f, v in por_dia.items()],
        "modelos": sorted(({"plataforma": p, "modelo": m, **v} for (p, m), v in modelos.items()),
                          key=nuevos, reverse=True),
        "proyectos": sorted(({"carpeta": c, **v} for c, v in proyectos.items()), key=nuevos, reverse=True),
    }


def texto(r: dict) -> str:
    from zeroagents import fmt

    def tabla(titulo: str, filas: list[tuple]) -> list[str]:
        filas = [(titulo, "NUEVOS", "SALIDA", "CACHÉ", "PETICIONES"), *filas]
        anchos = [max(len(f[i]) for f in filas) for i in range(5)]
        return ["  ".join([f[0].ljust(anchos[0]), *(c.rjust(a) for c, a in zip(f[1:], anchos[1:]))]) for f in filas]

    def cifras(x: dict) -> tuple:
        return (fmt.tokens(x["entrada"] + x["salida"]), fmt.tokens(x["salida"]), fmt.tokens(x["cache"]),
                str(x["peticiones"] or "—"))

    if not r["total"]["peticiones"]:
        return "No hay uso registrado en esos días."
    tope = max(d["entrada"] + d["salida"] for d in r["dias"]) or 1
    dias = []
    for d in r["dias"]:
        n = d["entrada"] + d["salida"]
        fecha = datetime.strptime(d["dia"], "%Y-%m-%d")
        nombre = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")[fecha.weekday()]
        dias.append(f"{nombre} {fecha:%d/%m}  {'━' * round(24 * n / tope):<24} {fmt.tokens(n)}")
    modelos = [(f"{fmt.PLATFORMS.get(m['plataforma'], m['plataforma'])} · {fmt.model(m['modelo'])}", *cifras(m))
               for m in r["modelos"]]
    proyectos = [(fmt.clip(fmt.place(p["carpeta"]), 48), *cifras(p)) for p in r["proyectos"][:10]]
    return "\n".join([*dias, "", *tabla("MODELO", [*modelos, ("Total", *cifras(r["total"]))]), "",
                      *tabla("CARPETA", proyectos), "",
                      "Nuevos = entrada, escritura en caché y salida. La caché releída va aparte."])


def como_json(r: dict) -> str:
    return json.dumps(r, ensure_ascii=False)
