//! Junta los agentes de todas las plataformas en una sola vista (port de `monitor.py`).

use crate::model::Snapshot;

#[derive(Default)]
pub struct Monitor;

impl Monitor {
    pub fn new() -> Self { Self }

    pub fn snapshot(&mut self, include_ended: bool) -> Snapshot {
        let local = crate::paths::home().join(".local/bin/zeroagents");
        let mut cmd = std::process::Command::new(if local.is_file() { local } else { "zeroagents".into() });
        cmd.args(["list", "--snapshot"]);
        if include_ended { cmd.arg("--all"); }
        cmd.output().ok().filter(|o| o.status.success())
            .and_then(|o| serde_json::from_slice(&o.stdout).ok()).unwrap_or_default()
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
    let result = std::process::Command::new("python3")
        .env("CODEX_HOME", &dir).env("PYTHONPATH", "../../src").env("ZEROAGENTS_CONFIG", &config)
        .args(["-m", "zeroagents", "list", "--snapshot"]).output().unwrap();
    let snap: Snapshot = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(snap.agents.len(), 1);
    assert_eq!(snap.agents[0].status, crate::model::Status::YourTurn);
    assert_eq!(snap.agents[0].id, "prueba");
    std::fs::remove_dir_all(dir).unwrap();
}
