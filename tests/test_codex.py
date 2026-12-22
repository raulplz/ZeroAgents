import json
from zeroagents.adapters.codex import CodexAdapter
from zeroagents.model import Status


def test_rollout(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    path = tmp_path / "sessions/2026/12/14/rollout-test.jsonl"
    path.parent.mkdir(parents=True)
    records = [
        ("session_meta", {"id": "test", "cwd": "/tmp/demo"}),
        ("turn_context", {"model": "gpt-test", "effort": "medium"}),
        ("event_msg", {"type": "task_started"}),
        ("event_msg", {"type": "token_count", "info": {"total_token_usage":
            {"input_tokens": 25, "cached_input_tokens": 15}}, "rate_limits":
            {"primary": {"window_minutes": 300, "used_percent": 20}}}),
        ("event_msg", {"type": "task_complete", "last_agent_message": "privado"}),
    ]
    path.write_text("".join(json.dumps(dict(type=k, payload=p))+"\n" for k,p in records)+"{")
    agents, limits = CodexAdapter().collect()
    assert len(agents) == 1 and agents[0].status == Status.YOUR_TURN
    assert agents[0].usage.input_tokens == 10 and limits.five_hour_pct == 20
    assert "privado" not in repr(agents)


def test_hooks_privados(tmp_path, monkeypatch):
    from zeroagents.adapters.codex import ingest_hook
    monkeypatch.setenv("ZEROAGENTS_STATE_DIR", str(tmp_path))
    for sid in ("hilo", "../otro"):
        for event in ("PermissionRequest", "SubagentStart", "SubagentStop"):
            ingest_hook(dict(session_id=sid, hook_event_name=event, agent_type="qa",
                             last_assistant_message="privado", tool_input="privado"))
    assert not (tmp_path / "otro.json").exists()
    assert json.loads((tmp_path / "codex/hilo.json").read_text())["status"] == "PERMISSION"
    log = (tmp_path / "codex/hilo.messages.jsonl").read_text()
    assert len(log.splitlines()) == 2 and "privado" not in log


def test_m_en_descripcion(tmp_path, monkeypatch):
    import asyncio
    from zeroagents.tui import ZeroAgents
    from zeroagents.work_tui import NewProject
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setenv("ZEROAGENTS_STATE_DIR", str(tmp_path / "state"))

    async def comprobar():
        app = ZeroAgents(work=True)
        async with app.run_test(size=(135, 45)) as pilot:
            await pilot.pause()
            await pilot.press("n")
            assert isinstance(app.screen, NewProject)
            app.screen.query_one("#prompt").focus()
            await pilot.press("m")
            assert isinstance(app.screen, NewProject)
            assert app.screen.query_one("#prompt").text == "m"

    asyncio.run(comprobar())


def test_solo_relee_si_cambia(tmp_path, monkeypatch):
    from zeroagents.adapters import codex
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setenv("ZEROAGENTS_STATE_DIR", str(tmp_path / "state"))
    path = tmp_path / "sessions/2026/12/14/rollout-test.jsonl"
    path.parent.mkdir(parents=True)
    evento = lambda t: json.dumps({"type": "event_msg", "payload": {"type": t}}) + "\n"
    path.write_text(json.dumps({"type": "session_meta", "payload": {"id": "a", "cwd": "/x"}}) + "\n" + evento("task_started"))
    lecturas = []
    real = codex.read_session
    monkeypatch.setattr(codex, "read_session", lambda *a: lecturas.append(1) or real(*a))
    c = CodexAdapter()
    c.collect()[0][0].status = Status.ENDED     # tocar lo devuelto no ensucia la caché
    assert c.collect()[0][0].status == Status.WORKING and len(lecturas) == 1
    with path.open("a") as fh:
        fh.write(evento("task_complete"))
    assert c.collect()[0][0].status == Status.YOUR_TURN and len(lecturas) == 2


def test_limites_de_una_sesion_ya_cerrada(tmp_path, monkeypatch):
    import os
    import time
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setenv("ZEROAGENTS_STATE_DIR", str(tmp_path / "state"))
    now = time.time()
    for nombre, hace, visto, pct in (("abierta", 60, "2026-12-14T10:00:00Z", 3), ("cerrada", 3600, "2026-12-14T11:30:00Z", 99)):
        f = tmp_path / f"sessions/2026/12/14/rollout-{nombre}.jsonl"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"type": "session_meta", "payload": {"id": nombre, "cwd": "/x"}}) + "\n" + json.dumps(
            {"timestamp": visto, "type": "event_msg", "payload": {"type": "token_count", "rate_limits": {
                "primary": {"window_minutes": 300, "used_percent": pct, "resets_at": now + 9000}}}}) + "\n")
        os.utime(f, (now - hace, now - hace))
    agents, limits = CodexAdapter().collect()
    assert [a.id for a in agents] == ["abierta"] and limits.five_hour_pct == 99
