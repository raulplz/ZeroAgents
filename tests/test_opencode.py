import json
import sqlite3
import time

from zeroagents.adapters import opencode
from zeroagents.adapters.opencode import OpenCodeAdapter
from zeroagents.model import Status

MARCADO = "<img src=https://example.invalid/x>"


def _msg(role, completed=True, **kw):
    t = {"created": int(time.time() * 1000)}
    if completed:
        t["completed"] = t["created"]
    return dict(role=role, time=t, **kw)


def _db(path, sesiones):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE session (id TEXT, title TEXT, directory TEXT, parent_id TEXT, "
                "time_created INTEGER, time_updated INTEGER)")
    con.execute("CREATE TABLE message (id TEXT, session_id TEXT, time_created INTEGER, data TEXT)")
    for i, (sid, titulo, cwd, padre, msgs) in enumerate(sesiones):
        ahora = int(time.time() * 1000) - i
        con.execute("INSERT INTO session VALUES (?,?,?,?,?,?)", (sid, titulo, cwd, padre, ahora, ahora))
        for j, m in enumerate(msgs):
            con.execute("INSERT INTO message VALUES (?,?,?,?)", (f"{sid}-{j}", sid, ahora + j, json.dumps(m)))
    con.execute("INSERT INTO message VALUES ('roto','s1',0,'{')")
    con.commit()
    con.close()


def test_sqlite(tmp_path, monkeypatch):
    monkeypatch.setenv("ZEROAGENTS_OPENCODE_DIR", str(tmp_path))
    monkeypatch.setattr(opencode, "procesos", lambda: {str(tmp_path.resolve()): 4242})
    tok = {"input": 100, "output": 20, "reasoning": 5, "cache": {"read": 50, "write": 10}}
    _db(tmp_path / "opencode.db", [
        ("s1", "arreglar tests " + MARCADO, str(tmp_path), None, [
            _msg("user", content="privado"),
            _msg("assistant", modelID="deepseek-chat", providerID="deepseek", tokens=tok, cost=0.01, mode="build"),
            _msg("user", content="privado"),
        ]),
        ("hijo", "subagente", str(tmp_path), "s1", []),
        ("s2", "modelo local", "/no/existe", None, [
            _msg("assistant", completed=False, modelID="qwen3:8b", providerID="ollama", tokens=tok),
        ]),
    ])
    agents, limits = OpenCodeAdapter().collect()
    assert limits is None
    por_id = {a.id: a for a in agents}
    assert set(por_id) == {"s1", "s2"}               # el subagente no sale como agente aparte
    s1, s2 = por_id["s1"], por_id["s2"]
    assert s1.pid == 4242 and s1.subagents == 1 and s1.status == Status.WORKING
    assert s1.model == "deepseek-chat" and s1.mode == "build"
    assert s1.usage.input_tokens == 110 and s1.usage.output_tokens == 25 and s1.usage.cache_read_tokens == 50
    assert s2.model == "qwen3:8b · local" and s2.status == Status.WORKING
    assert "privado" not in repr(agents)
    assert s1.name.endswith(MARCADO)                  # el título se guarda tal cual: se pinta como texto plano


def test_formato_antiguo(tmp_path, monkeypatch):
    monkeypatch.setenv("ZEROAGENTS_OPENCODE_DIR", str(tmp_path))
    monkeypatch.setattr(opencode, "procesos", lambda: {})
    st = tmp_path / "storage"
    (st / "session/proyecto").mkdir(parents=True)
    (st / "message/ses_1").mkdir(parents=True)
    (st / "session/proyecto/ses_1.json").write_text(json.dumps(
        {"id": "ses_1", "title": "viejo", "directory": str(tmp_path), "time": {"updated": int(time.time() * 1000)}}))
    (st / "session/proyecto/roto.json").write_text("{")
    (st / "message/ses_1/msg_1.json").write_text(json.dumps(
        _msg("assistant", modelID="claude-x", providerID="anthropic", tokens={"input": 3, "output": 4})))
    agents, _ = OpenCodeAdapter().collect()
    assert len(agents) == 1 and agents[0].status == Status.YOUR_TURN
    assert agents[0].model == "claude-x · anthropic" and agents[0].usage.output_tokens == 4


def test_sin_datos_y_esquema_raro(tmp_path, monkeypatch):
    monkeypatch.setenv("ZEROAGENTS_OPENCODE_DIR", str(tmp_path))
    assert OpenCodeAdapter().collect() == ([], None)
    con = sqlite3.connect(tmp_path / "opencode.db")
    con.execute("CREATE TABLE session (otra TEXT)")
    con.execute("CREATE TABLE message (otra TEXT)")
    con.commit()
    con.close()
    assert OpenCodeAdapter().collect() == ([], None)


def test_vieja_sin_proceso_termina(tmp_path, monkeypatch):
    monkeypatch.setenv("ZEROAGENTS_OPENCODE_DIR", str(tmp_path))
    monkeypatch.setattr(opencode, "procesos", lambda: {})
    _db(tmp_path / "opencode.db", [("s1", "t", str(tmp_path), None, [_msg("assistant")])])
    hace = int((time.time() - 3 * 3600) * 1000)
    con = sqlite3.connect(tmp_path / "opencode.db")
    con.execute("UPDATE session SET time_updated = ?", (hace,))
    con.commit()
    con.close()
    assert OpenCodeAdapter().collect()[0] == []
    agents, _ = OpenCodeAdapter().collect(include_ended=True)
    assert len(agents) == 1 and agents[0].status == Status.ENDED
