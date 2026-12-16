"""Adaptadores de plataformas. Cada uno traduce las sesiones de un agente (Claude Code, Codex,
OpenCode…) al modelo común. Para añadir otra plataforma, crea un módulo con una clase que
implemente `Adapter` y regístrala en `ADAPTERS`."""

from __future__ import annotations

from zeroagents.adapters.base import Adapter
from zeroagents.adapters.claude_code import ClaudeCodeAdapter
from zeroagents.adapters.codex import CodexAdapter
from zeroagents.adapters.opencode import OpenCodeAdapter

ADAPTERS: dict[str, type[Adapter]] = {
    ClaudeCodeAdapter.platform: ClaudeCodeAdapter,
    CodexAdapter.platform: CodexAdapter,
    OpenCodeAdapter.platform: OpenCodeAdapter,
}
