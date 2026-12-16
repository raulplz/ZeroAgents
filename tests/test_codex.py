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
