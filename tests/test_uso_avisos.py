import io
import json

import pytest

from zeroagents import avisos, cli, config, install, store, uso
from zeroagents.model import Limits


@pytest.fixture(autouse=True)
def aislado(tmp_path, monkeypatch):
    monkeypatch.setenv("ZEROAGENTS_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("ZEROAGENTS_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))


def lim(pct, resets, semana=None):
    return {"claude-code": Limits(five_hour_pct=pct, five_hour_resets=resets,
                                  seven_day_pct=semana, seven_day_resets=9e5 if semana else None)}


def titulos(avs):
    return [a[0] for a in avs]


def test_avisa_una_vez_por_nivel_y_al_renovarse():
    assert avisos.revisar(lim(50, 5000), now=100) == []
    assert titulos(avisos.revisar(lim(82, 5000), now=200)) == ["Claude · límite 5 h al 82 %"]
    assert avisos.revisar(lim(90, 5030), now=300) == []            # misma ventana, mismo nivel
    alto = avisos.revisar(lim(96, 5000), now=400)
    assert titulos(alto) == ["Claude · límite 5 h al 96 %"] and alto[0][2]
    assert titulos(avisos.revisar({}, now=5001)) == ["Claude · límite 5 h renovado"]
    assert avisos.revisar({}, now=5002) == []


def test_ventana_nueva_vuelve_a_contar_y_lo_viejo_no_avisa():
    avisos.revisar(lim(85, 5000), now=100)
    assert avisos.revisar({}, now=5000 + avisos.RENOVADO_MAX_S + 1) == []   # ya no interesa
    assert titulos(avisos.revisar(lim(81, 30000), now=20000)) == ["Claude · límite 5 h al 81 %"]
    assert avisos.revisar(lim(99, 100), now=30001 + avisos.RENOVADO_MAX_S) == []   # lectura caducada


def test_salto_directo_y_semanal():
    avs = avisos.revisar(lim(97, 5000, semana=80), now=100)
    assert titulos(avs) == ["Claude · límite 5 h al 97 %", "Claude · límite semanal al 80 %"]


def test_ajuste_apaga_los_avisos(monkeypatch):
    enviados = []
    monkeypatch.setattr("zeroagents.notify.send", lambda *a, **k: enviados.append(a))
    config.set_values("avisos", {"claude-code": False})
    avisos.enviar(lim(99, 9e12))
    assert enviados == []
    config.set_values("avisos", {"claude-code": True})
    avisos.enviar(lim(99, 9e12))
    assert len(enviados) == 1


def test_limite_vencido_cuenta_como_cero():
    x = avisos.al_dia(Limits(five_hour_pct=97, five_hour_resets=50, seven_day_pct=40, seven_day_resets=500), now=100)
    assert (x.five_hour_pct, x.five_hour_resets) == (0.0, None)
    assert (x.seven_day_pct, x.seven_day_resets) == (40, 500)


def test_tail_espera_la_linea_a_medias_y_filtra(tmp_path):
    f = tmp_path / "x.jsonl"
    f.write_bytes(b'{"a":1}\nbasura\n[1]\n{"b":2}\n{"c":')
    t = store.JsonlTail(f)
    assert list(t.iter_new(lambda raw: b'"a"' not in raw)) == [{"b": 2}]
    with f.open("ab") as fh:
        fh.write(b"3}\n")
    assert t.read_new() == [{"c": 3}]


def asistente(rid, dia, salida, modelo="claude-opus-5-6"):
    return json.dumps({"type": "assistant", "requestId": rid, "cwd": "/w/p", "timestamp": f"{dia}T12:00:00Z",
                       "message": {"model": modelo, "usage": {"input_tokens": 1, "cache_creation_input_tokens": 9,
                                                               "cache_read_input_tokens": 100, "output_tokens": salida}}}) + "\n"


def test_uso_incremental_y_sin_repetir(tmp_path):
    f = tmp_path / "claude/projects/-w-p/s1.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text(asistente("r1", "2026-12-20", 5) * 2 + asistente("r2", "2026-12-21", 7)
                 + asistente("r9", "2026-12-21", 7, "<synthetic>"))
    uso.actualizar()
    with f.open("a") as fh:
        fh.write(asistente("r2", "2026-12-21", 7) + asistente("r3", "2026-12-21", 1))
    r = uso.resumen(uso.actualizar(), dias=3, hoy="2026-12-22")
    assert [d["salida"] for d in r["dias"]] == [5, 8, 0]
    assert r["total"] == {"entrada": 30, "salida": 13, "cache": 300, "peticiones": 3}
    f.unlink()    # Claude Code borra las antiguas: lo sumado se queda
    assert uso.resumen(uso.actualizar(), dias=3, hoy="2026-12-22")["total"]["peticiones"] == 3
    assert "Opus 5.6" in uso.texto(r) and "/w/p" in uso.texto(r)
    assert uso.texto(uso.resumen({}, dias=3)) == "No hay uso registrado en esos días."


def test_uso_codex_resta_los_acumulados(tmp_path):
    f = tmp_path / "codex/sessions/2026/12/20/rollout-a.jsonl"
    f.parent.mkdir(parents=True)

    def linea(tipo, payload, dia="2026-12-20"):
        return json.dumps({"timestamp": f"{dia}T12:00:00Z", "type": tipo, "payload": payload}) + "\n"

    def cuenta(ent, cache, sal, dia="2026-12-20"):
        return linea("event_msg", {"type": "token_count", "info": {"total_token_usage": {
            "input_tokens": ent, "cached_input_tokens": cache, "output_tokens": sal}}}, dia)

    f.write_text(linea("session_meta", {"id": "a", "cwd": "/w/c"}) + linea("turn_context", {"model": "gpt-x"})
                 + cuenta(100, 40, 5) + cuenta(100, 40, 5) + cuenta(300, 140, 15, "2026-12-21") + cuenta(10, 0, 1, "2026-12-21"))
    r = uso.resumen(uso.actualizar(), dias=3, hoy="2026-12-22")
    assert [(d["entrada"], d["salida"], d["cache"]) for d in r["dias"]] == [(60, 5, 40), (110, 11, 100), (0, 0, 0)]
    assert r["modelos"][0]["modelo"] == "gpt-x" and r["proyectos"][0]["carpeta"] == "/w/c"


def test_stream_responde_una_linea_por_peticion(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("abiertas\ntodas\n"))
    assert cli.main(["list", "--stream"]) == 0
    lineas = capsys.readouterr().out.splitlines()
    assert len(lineas) == 2 and all("agents" in json.loads(x) for x in lineas)


def test_install_no_notify_llega_a_la_statusline(tmp_path):
    s = tmp_path / "claude/settings.json"
    s.parent.mkdir(parents=True)
    s.write_text(json.dumps({"statusLine": {"type": "command", "command": "mia.sh"}}))

    def comando():
        return json.loads(s.read_text())["statusLine"]["command"]

    install.install(notify=False)
    assert comando().endswith(" statusline --no-notify --chain mia.sh")
    install.install(notify=False)
    assert comando().count("--no-notify") == 1
    install.install()
    assert comando().endswith(" statusline --chain mia.sh")
    install.uninstall()
    assert comando() == "mia.sh"


def test_pantalla_de_uso(monkeypatch):
    import asyncio

    from zeroagents.tui import ZeroAgents
    from zeroagents.uso_tui import UsoScreen

    async def comprobar():
        app = ZeroAgents()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            await pilot.press("u")
            assert isinstance(app.screen, UsoScreen)
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert "No hay uso" in str(app.screen.query_one("#uso-texto").render())
            await pilot.press("d")
            assert app.screen.dias == 30
            await pilot.press("escape")
            assert not isinstance(app.screen, UsoScreen)

    asyncio.run(comprobar())
