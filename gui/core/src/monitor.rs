//! Junta los agentes de todas las plataformas en una sola vista (port de `monitor.py`).

use std::io::{BufRead, BufReader, Write};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};

use crate::model::Snapshot;

/// Habla con `zeroagents list --stream`: un solo proceso que recuerda lo ya leído. Lanzar uno
/// nuevo en cada refresco releía enteras las transcripciones, que llegan a cientos de MB.
pub struct Monitor {
    /// Programa y argumentos previos a `list`.
    cli: Vec<String>,
    lector: Option<Lector>,
}

struct Lector {
    child: Child,
    entrada: ChildStdin,
    salida: BufReader<ChildStdout>,
}

impl Lector {
    fn pedir(&mut self, include_ended: bool) -> Option<Snapshot> {
        self.entrada.write_all(if include_ended { b"todas\n" } else { b"abiertas\n" }).ok()?;
        self.entrada.flush().ok()?;
        let mut linea = String::new();
        self.salida.read_line(&mut linea).ok()?;
        serde_json::from_str(&linea).ok()
    }
}

impl Drop for Lector {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

impl Default for Monitor {
    fn default() -> Self {
        Self::new()
    }
}

impl Monitor {
    pub fn new() -> Self {
        let local = crate::paths::home().join(".local/bin/zeroagents");
        let cli = if local.is_file() { local.to_string_lossy().into_owned() } else { "zeroagents".into() };
        Self::con(vec![cli])
    }

    pub fn con(cli: Vec<String>) -> Self {
        Self { cli, lector: None }
    }

    fn orden(&self) -> Command {
        let mut cmd = Command::new(&self.cli[0]);
        cmd.args(&self.cli[1..]).arg("list");
        cmd
    }

    fn abrir(&self) -> Option<Lector> {
        let mut child =
            self.orden().arg("--stream").stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().ok()?;
        let (entrada, salida) = (child.stdin.take()?, BufReader::new(child.stdout.take()?));
        Some(Lector { child, entrada, salida })
    }

    pub fn snapshot(&mut self, include_ended: bool) -> Snapshot {
        if self.lector.is_none() {
            self.lector = self.abrir();
        }
        if let Some(snap) = self.lector.as_mut().and_then(|l| l.pedir(include_ended)) {
            return snap;
        }
        // Murió o es un comando anterior a `--stream`: una lectura suelta y se reintenta después.
        self.lector = None;
        let mut cmd = self.orden();
        cmd.arg("--snapshot");
        if include_ended {
            cmd.arg("--all");
        }
        cmd.output()
            .ok()
            .filter(|o| o.status.success())
            .and_then(|o| serde_json::from_slice(&o.stdout).ok())
            .unwrap_or_default()
    }
}

/// Primero lo que te necesita; dentro de cada estado, lo más reciente.
pub fn sort_agents(agents: &mut [crate::model::Agent]) {
    agents.sort_by(|a, b| {
        a.status
            .rank()
            .cmp(&b.status.rank())
            .then(b.last_activity.unwrap_or(0.0).total_cmp(&a.last_activity.unwrap_or(0.0)))
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::{Agent, Status};

    #[test]
    fn ordena_por_urgencia_y_luego_por_actividad() {
        let a = |id: &str, status, t| Agent { id: id.into(), status, last_activity: Some(t), ..Agent::default() };
        let mut list = vec![
            a("viejo", Status::Working, 1.0),
            a("turno", Status::YourTurn, 9.0),
            a("nuevo", Status::Working, 5.0),
            a("permiso", Status::Permission, 0.0),
        ];
        sort_agents(&mut list);
        let ids: Vec<&str> = list.iter().map(|a| a.id.as_str()).collect();
        assert_eq!(ids, ["permiso", "nuevo", "viejo", "turno"]);
    }
}

#[test]
fn codex_cli_compatible() {
    let dir = std::env::temp_dir().join(format!("za-codex-{}", std::process::id()));
    let sessions = dir.join("sessions/2026/12/14");
    std::fs::create_dir_all(&sessions).unwrap();
    std::fs::write(sessions.join("rollout-test.jsonl"), concat!(
        r#"{"type":"session_meta","payload":{"id":"prueba","cwd":"/tmp/demo"}}"#, "\n",
        r#"{"type":"event_msg","payload":{"type":"task_complete"}}"#, "\n"
    )).unwrap();
    // Solo Codex: las sesiones reales de Claude Code u OpenCode del equipo no cuentan aquí.
    let config = dir.join("config.json");
    std::fs::write(&config, r#"{"agentes": {"claude-code": false, "opencode": false}}"#).unwrap();
    let var = |k: &str, v: &std::path::Path| format!("{k}={}", v.display());
    let mut monitor = Monitor::con(vec![
        "env".into(),
        var("CODEX_HOME", &dir),
        var("ZEROAGENTS_STATE_DIR", &dir.join("state")),
        var("ZEROAGENTS_CONFIG", &config),
        "PYTHONPATH=../../src".into(),
        "python3".into(),
        "-m".into(),
        "zeroagents".into(),
    ]);
    let snap = monitor.snapshot(false);
    let pid = monitor.lector.as_ref().expect("el lector sigue abierto").child.id();
    assert_eq!(snap.agents.len(), 1);
    assert_eq!(snap.agents[0].status, crate::model::Status::YourTurn);
    assert_eq!(snap.agents[0].id, "prueba");
    // El segundo refresco usa el mismo proceso; si se cae, se abre otro.
    assert_eq!(monitor.snapshot(true).agents.len(), 1);
    assert_eq!(monitor.lector.as_ref().unwrap().child.id(), pid);
    monitor.lector.as_mut().unwrap().child.kill().unwrap();
    monitor.lector.as_mut().unwrap().child.wait().unwrap();
    assert_eq!(monitor.snapshot(false).agents.len(), 1);
    assert_eq!(monitor.snapshot(false).agents.len(), 1);
    assert_ne!(monitor.lector.as_ref().unwrap().child.id(), pid);
    drop(monitor);
    std::fs::remove_dir_all(dir).unwrap();
}
