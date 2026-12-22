# ❄ ZeroAgents

Panel Frost de tus agentes de IA en local: Claude Code, Codex CLI y OpenCode (con DeepSeek, OpenRouter o modelos locales de Ollama, LM Studio o llama.cpp), todos a la vez. La terminal en Python y la aplicación de escritorio en Rust (Tauri 2 y Leptos) usan el mismo lector de sesiones. El modo Work prepara un equipo y su plan a partir de una descripción.

## Instalación

Necesitas Python 3.11 o superior con uv y al menos uno de los agentes: Claude Code, Codex CLI u OpenCode. La GUI necesita Rust, Trunk y cargo-tauri. Usa mise para la cadena de herramientas del proyecto.

```bash
./install.sh ambas --build
zeroagents install   # solo si usas Claude Code: conecta sus hooks y su statusline
zeroagents doctor
zeroagents list
zeroagents --work
```

Puedes instalar solo la terminal con `./install.sh tui` o el escritorio con `./install.sh gui --build`. Ambos usan el comando Python. Si ya hay otra instalación del comando, comprueba su ruta con `command -v zeroagents`. Para retirar una interfaz usa `./uninstall.sh gui` o `./uninstall.sh tui --keep-cli`. Revisa los hooks opcionales antes de retirar el comando.

## Monitor

Abre `zeroagents` o `zeroagents-gui`. En la terminal pulsa `w` para entrar en Work, `u` para el uso, `s` para los ajustes, `a` para mostrar sesiones antiguas, `f` para enfocar una ventana cuando se conoce el proceso y `q` para salir. Para scripts usa `zeroagents list --json`.

La GUI sigue el tema de ZerØLayer (`~/.config/zerolayer/theme.json`). Con un tema de la familia ZERØ Dot (`zero-dot`, `zero-dot-green`, `-amber`, `-ice`, `-red`, `-paper`) cambia al estilo Dot (`gui/ui/dot.css`): trama de puntos, Departure Mono a tamaños nítidos, cajas de 1 px y medidores de puntos. Con otro tema se queda en Frost. La fuente incluida es un recorte de Departure Mono con licencia SIL OFL 1.1 (`gui/ui/fuentes/OFL.txt`).

El lector consulta metadatos de los registros locales en `$CODEX_HOME/sessions` (por defecto `~/.codex/sessions`). El formato interno puede cambiar. Se lee la cabecera y hasta 512 KiB del final por sesión, y solo cuando el registro cambia. Algunos datos pueden faltar. Sin un proceso identificable se considera reciente una sesión durante 15 minutos. Con `--all` se incluyen las últimas 24 horas. Los estados de actividad son aproximados. El contexto es una estimación a partir del último uso disponible. Los límites solo se muestran si el registro identifica sus ventanas. El coste queda sin estimar.

### Plataformas

- **Claude Code**: estado, modelo, tokens y límites de 5 h y semanales salen de sus hooks y de la statusline, que `zeroagents install` conecta envolviendo la tuya (`zeroagents uninstall` la deja como estaba). Sin `install` no aparece.
- **Codex CLI**: se lee de sus registros, como se explica arriba; los límites, de los eventos de uso.
- **OpenCode**: se lee de `~/.local/share/opencode` (o `$XDG_DATA_HOME/opencode`), en la base `opencode.db` de las versiones nuevas o en `storage/` de las antiguas. Solo metadatos: título, carpeta, modelo, tokens y coste; nunca el texto. Con un proveedor local (Ollama, LM Studio, llama.cpp…) el modelo sale como «modelo · local». OpenCode no da límites de cuenta. El formato no está documentado y puede cambiar: lo que no se entienda se ignora. Con otra carpeta, `ZEROAGENTS_OPENCODE_DIR`.

Si un lector falla, el resto sigue y el error va a stderr. `zeroagents doctor` dice qué plataformas encuentra.

### Ajustes

Tú decides qué agentes salen y de cuáles se ven los límites de 5 h y semanales en la cabecera. En la terminal, `s` abre los ajustes (espacio marca, Tab cambia de lista); en la GUI, la vista Ajustes (`5`); desde la línea de órdenes:

```bash
zeroagents ajustes                        # cómo está
zeroagents ajustes limites codex=no       # sin los límites de Codex
zeroagents ajustes agentes opencode=no    # sin las sesiones de OpenCode
zeroagents ajustes avisos codex=no        # sin avisos al acercarte a los límites de Codex
```

Se guardan en `~/.config/zeroagents/config.json` (o `ZEROAGENTS_CONFIG`) y se aplican al momento en la terminal, la GUI y `list --json`. Por defecto sale todo.

### Uso

`zeroagents uso` suma los tokens por día, modelo y carpeta de Claude Code y Codex (`--dias 30`, `--json`). También está en la terminal (`u`) y en la GUI (vista Uso, `4`). Los «nuevos» son entrada, escritura en caché y salida; la caché releída va aparte. Solo se guardan sumas, en `uso.json` de la carpeta de estado: la primera vez lee todos los registros y después solo lo nuevo, y conserva lo ya sumado aunque el agente borre sus registros antiguos. OpenCode no se incluye.

### Avisos de límites

Una notificación al llegar al 80 % y al 95 % del límite de 5 h o del semanal, y otra cuando se renueva. En Claude Code los comprueba la statusline, sin tener nada abierto; en Codex, y para el aviso de renovación, hace falta la terminal o la GUI abierta (en Claude Code también lo da la siguiente actualización de la statusline). `zeroagents install --no-notify` los quita junto con el resto de avisos de Claude Code.

### Avisos y eventos opcionales

Para Codex, revisa [extras/hooks.json](extras/hooks.json) e integra sus eventos en tu archivo de hooks de Codex sin sobrescribir otros. La plantilla presupone que el ejecutable está en `~/.local/bin`. Revisa las definiciones en `/hooks` según la [guía de OpenAI](https://developers.openai.com/codex/hooks/). El monitor básico funciona sin estos permisos.

Los hooks registran cambios de estado y el inicio o fin de un subagente. No aprueban acciones ni guardan prompts o respuestas. La GUI avisa de las esperas de Codex y OpenCode; de las de Claude Code, solo si sus hooks no notifican ya. Para ver los eventos globales usa `zeroagents messages --all-sessions -f`. Un evento de fin no demuestra que la tarea haya tenido éxito.

## Modo Work

En la terminal pulsa `n` dentro de Work. Describe el proyecto, elige una carpeta y pulsa «Diseñar equipo». El arquitecto invoca [codex exec](https://developers.openai.com/codex/noninteractive/) en modo de solo lectura y valida el JSON del plan. Usa una carpeta nueva y una descripción sin datos sensibles. Las llamadas utilizan tu cuenta de Codex.

```bash
zeroagents work new "Contador de palabras en Python con pruebas" -d ~/proyectos/contador
zeroagents work show ~/proyectos/contador
zeroagents work start ~/proyectos/contador --permission-mode acceptEdits
zeroagents messages -f ~/proyectos/contador
```

- `default` hereda el modelo de Codex. Con `--models` puedes indicar identificadores gpt-… disponibles en tu cuenta, separados por comas. El arquitecto admite `--architect-model` y `--architect-effort low|medium|high`.
- Revisa `docs/PLAN.md` con `p`, las reglas en `docs/EQUIPO.md` y los [perfiles de Codex](https://developers.openai.com/codex/subagents/) en `.codex/agents/`. Las indicaciones de herramientas del plan son orientativas. Comprueba los permisos efectivos. Se conservan los documentos existentes y se respalda el plan JSON previo.
- Pulsa `l` para abrir al Product Owner en otra terminal. El modo `acceptEdits` permite escribir en el espacio de trabajo. El modo `default` comienza en solo lectura. El líder debe pedir permiso antes de delegar y respetar los puntos de control.
- El líder mantiene `.zeroagents/status.json` con el estado por tarea, por ejemplo `{"T01":"completed","T02":"in_progress","T03":"pending"}`. La tecla `m` muestra los resúmenes que el líder registre en `.zeroagents/mensajes.jsonl`. No se garantiza una transcripción completa.
- Mantén privados los registros locales, el prompt guardado en `.zeroagents/team.json` y cualquier dato sensible. Los planes antiguos con instrucciones de otro proveedor requieren revisión antes de abrirlos.

## Verificación

```bash
uv run pytest -q
cd gui
mise exec -- cargo test --workspace
mise exec -- cargo tauri build --no-bundle
```

Aísla HOME, CODEX_HOME, los directorios de uv y todas las variables XDG al probar instaladores. Verificados los lectores de Claude Code y Codex con sesiones reales, el de OpenCode con datos de prueba (aún no con una instalación real), el intercambio Python/Rust, la escritura de perfiles y la compilación. La prueba del arquitecto simula la respuesta de Codex. Sigue pendiente validar el ciclo completo con delegación y avisos reales.

## Licencia

MIT
