from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

from zeroagents.work import plan as P
from zeroagents.work.scaffold import LEAD_PROMPT_FILE

KICKOFF = f"Lee {LEAD_PROMPT_FILE.as_posix()} y sigue sus instrucciones."


def lead_command(data: dict, permission_mode: str | None = None) -> list[str]:
    lead = data["plan"]["lead"]
    sandbox = "workspace-write" if permission_mode == "acceptEdits" else "read-only"
    effort = lead.get("effort", "medium")
    if effort not in P.EFFORTS:
        effort = "medium"
    cmd = ["codex", "--sandbox", sandbox, "--ask-for-approval", "on-request",
           "-c", f'model_reasoning_effort="{effort}"']
    model = lead.get("model", "default")
    if model.startswith("gpt-"):
        cmd += ["--model", model]
    return cmd + [KICKOFF]


def launch(directory: Path, permission_mode: str | None = None) -> str:
    """Abre la terminal con el líder. Devuelve la orden que ha usado."""
    data = P.load(directory)
    if not data:
        raise RuntimeError(f"No hay plan en {directory / P.PLAN_FILE}. Crea uno con `zeroagents work new`.")
    if permission_mode is None:   # lo elegido al crear el proyecto (formulario del panel)
        permission_mode = (data.get("launch") or {}).get("permission_mode")
        if permission_mode == "default":
            permission_mode = None
    if not (directory / LEAD_PROMPT_FILE).exists():
        raise RuntimeError(f"Falta {LEAD_PROMPT_FILE}.")
    inner = lead_command(data, permission_mode)
    title = f"ZeroAgents · {data['plan']['project']['name']}"
    if shutil.which("xdg-terminal-exec"):
        cmd = ["xdg-terminal-exec", f"--dir={directory}", f"--title={title}", "--", *inner]
        if shutil.which("uwsm-app"):     # como lanza las apps Omarchy
            cmd = ["uwsm-app", "--", *cmd]
    elif term := os.environ.get("TERMINAL"):
        cmd = [term, "-e", *inner]
    else:
        raise RuntimeError("No encuentro una terminal (xdg-terminal-exec o $TERMINAL). Ejecuta a mano:\n"
                           f"cd {shlex.quote(str(directory))} && {shlex.join(inner)}")
    subprocess.Popen(cmd, cwd=directory, start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return shlex.join(inner)
