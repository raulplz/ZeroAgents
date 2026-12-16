"""Diseño de equipos con Codex CLI en modo de solo lectura."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from zeroagents.work import plan as P

SYSTEM_PROMPT = """\
Eres el ARQUITECTO DE EQUIPOS de ZeroAgents. Recibes la descripción de un proyecto de software
y diseñas el equipo de agentes de IA que lo construirá con los subagentes de Codex, además del
planteamiento del proyecto. No escribes código ni archivos: devuelves solo el JSON pedido.

## Ciclo de vida que debe seguir el equipo
1. Toma de requisitos: definición de requisitos y documentación (docs/requisitos.md).
2. Diseño de arquitectura: arquitectura de infraestructura (docs/infraestructura.md, docker-compose.yml…)
   y arquitectura del software (docs/arquitectura.md, contrato de API como api/openapi.yaml si hay API).
3. Implementación: desarrollo de código y refactorización.
4. Pruebas QA: unitarias, E2E y UAT, y documentación final (README, informe de pruebas).

## Cómo diseñar el equipo
- Un agente por RESPONSABILIDAD, no por fase. Puede haber varios desarrolladores (backend, frontend,
  datos/IA…) o dos arquitectos (infraestructura y software) si el proyecto lo justifica. Ni más agentes
  de los necesarios ni menos: un proyecto pequeño puede tener 3-4; uno grande, 6-9.
- No incluyas al líder: es el PRODUCT OWNER del equipo (dueño del backlog, prioriza por valor, define y
  comprueba los criterios de aceptación, acepta o rechaza entregas y coordina). Lo crea ZeroAgents; tú
  eliges su modelo y esfuerzo en "lead". El humano es el cliente (stakeholder): aprueba los puntos de control.
- Cada agente tiene un rol claro (title) y responsabilidades concretas (description + outputs). Los
  que construyen son los developers del equipo, cada uno en su especialidad.
- Quien prueba no es quien programa. Si hay datos personales, credenciales o red, incluye seguridad.
- Cada artefacto tiene UN dueño (outputs). Los demás solo lo leen (inputs). Así no se pisan.
- Rutas de artefactos relativas a la raíz del proyecto.

## Modelo y esfuerzo de cada agente (decisión de coste)
Si está permitido, default hereda el modelo de Codex. Ajusta el esfuerzo a la dificultad.
Modelos permitidos esta vez: {models}.

## System prompt de cada agente
Escríbelo en español, en segunda persona, con estas piezas: rol, objetivo, contexto del proyecto,
entradas (qué lee), pasos, salidas con formato, restricciones (qué NO hace), criterio de terminado y
qué hacer si falta información (preguntar al líder o anotar la suposición en docs/decisiones.md, nunca
inventar). Herramientas: solo las que necesita (un analista no necesita Bash).

## Tareas y puntos de control
- Tareas pequeñas y comprobables (T01, T02…), cada una con un responsable del equipo, su fase,
  dependencias (blocked_by) sin ciclos y un criterio de terminado.
- Puntos de control al acabar requisitos y arquitectura con human_approval=true (el humano aprueba).
  Después de implementación y QA, condiciones comprobables (pruebas en verde, UAT superado).

## Proyecto
- Respeta lo que pida el usuario (tecnologías, límites, idioma). Si algo no está claro, decide algo
  razonable, anótalo en assumptions y pon la duda en open_questions.
- Por defecto: todo en local, sin servicios de pago ni credenciales reales.
- Si la carpeta del proyecto ya tiene contenido, revisa solo el código necesario. Evita archivos de credenciales, historiales y datos privados.
"""


@dataclass
class ArchitectResult:
    plan: dict
    cost_usd: float | None
    duration_ms: int | None
    session_id: str | None


class ArchitectError(RuntimeError):
    pass


def build_command(schema: Path, output: Path, model: str, effort: str) -> list[str]:
    if not P.valid_model(model):
        raise ArchitectError("Usa default o un modelo gpt-… disponible en tu cuenta.")
    if effort not in P.EFFORTS:
        raise ArchitectError("Esfuerzo no válido.")
    return ["codex", "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
            "-c", f'model_reasoning_effort="{effort}"',
            *(["--model", model] if model != "default" else []),
            "--output-schema", str(schema), "--output-last-message", str(output), "-"]


def run(prompt: str, directory: Path, models: tuple[str, ...] = P.DEFAULT_MODELS,
        model: str = "default", effort: str = "high", timeout: int = 900) -> ArchitectResult:
    if not shutil.which("codex"):
        raise ArchitectError("Falta Codex CLI en PATH.")
    directory.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        schema, output = Path(tmp) / "schema.json", Path(tmp) / "plan.json"
        schema.write_text(json.dumps(P.schema(models)))
        cmd = build_command(schema, output, model, effort)
        try:
            out = subprocess.run(cmd, cwd=directory, capture_output=True, text=True, timeout=timeout,
                                 input=SYSTEM_PROMPT.format(models=", ".join(models)) + "\n" + prompt)
            if out.returncode:
                raise ArchitectError(f"Codex terminó con código {out.returncode}. Comprueba codex login status.")
            result = json.loads(output.read_text())
            errors = P.validate(result, models)
        except subprocess.TimeoutExpired as exc:
            raise ArchitectError(f"Codex superó {timeout} s.") from exc
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise ArchitectError("No se pudo obtener un plan válido de Codex.") from exc
    if errors:
        raise ArchitectError("Plan incoherente: " + ", ".join(errors))
    return ArchitectResult(result, None, int(1000 * (time.monotonic() - start)), None)
