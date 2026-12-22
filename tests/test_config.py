import json

from zeroagents import config, monitor
from zeroagents.model import Limits


class Falso:
    def __init__(self, platform, limits=None, falla=False):
        self.platform, self.limits, self.falla = platform, limits, falla

    def collect(self, include_ended=False):
        if self.falla:
            raise RuntimeError("roto")
        return [], self.limits


def test_load_y_set(tmp_path, monkeypatch):
    p = tmp_path / "config.json"
    monkeypatch.setenv("ZEROAGENTS_CONFIG", str(p))
    assert config.load() == {"agentes": {}, "limites": {}, "avisos": {}}
    p.write_text('{"agentes": {"codex": "no", "opencode": false}, "limites": 3}')
    cfg = config.load()
    assert cfg == {"agentes": {"opencode": False}, "limites": {}, "avisos": {}}   # solo booleanos
    assert config.enabled(cfg, "agentes", "claude-code") and not config.enabled(cfg, "agentes", "opencode")
    config.set_values("limites", {"codex": False})
    assert json.loads(p.read_text())["limites"] == {"codex": False}
    p.write_text("{")
    assert config.load() == {"agentes": {}, "limites": {}, "avisos": {}}


def test_monitor_filtra(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ZEROAGENTS_CONFIG", str(tmp_path / "config.json"))
    m = monitor.Monitor()
    lim = Limits(five_hour_pct=10)
    m.adapters = [Falso("claude-code", lim), Falso("codex", lim), Falso("opencode", falla=True)]
    assert set(m.snapshot().limits) == {"claude-code", "codex"}
    assert "opencode: roto" in capsys.readouterr().err   # un lector roto no tumba el resto
    config.set_values("limites", {"codex": False})
    config.set_values("agentes", {"claude-code": False})
    assert set(m.snapshot().limits) == set()
    config.set_values("agentes", {"claude-code": True})
    assert set(m.snapshot().limits) == {"claude-code"}
