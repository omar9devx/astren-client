//! Native Minecraft 1.20+ Modded-Only launch & process lifecycle manager for Astren Client v1.1.
//!
//! Enforces strict product invariants:
//! - MC 1.20+ only (`is_supported_mc_1_20_plus`)
//! - Modded-only / Zero Vanilla (`validate_modded_loader`)
//! - Zero `.unwrap()`, `.expect()`, `panic!()`, or `unsafe` in production code.

use crate::config_store::ConfigState;
use crate::instances_store::active_instance_dir;
use astren_core::astren_launch::{
    is_supported_mc_1_20_plus, recommended_java_major, validate_modded_loader,
};
use astren_core::hardware_engine::{clamp_safe_ram_mb, probe_system_ram_mb};
use astren_core::jvm_engine::build_optimized_jvm_args;
use serde_json::{Value, json};
use std::collections::VecDeque;
use std::fs;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{SystemTime, UNIX_EPOCH};

const MAX_LOG_LINES: usize = 500;

#[derive(Default)]
struct LaunchInner {
    child: Option<Child>,
    pid: Option<u32>,
    instance_id: Option<String>,
    mc_version: Option<String>,
    loader: Option<String>,
    started_at: Option<u64>,
    logs: VecDeque<Value>,
}

#[derive(Clone, Default)]
pub struct LaunchState {
    inner: Arc<Mutex<LaunchInner>>,
}

fn now_secs() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

impl LaunchState {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn push_log(&self, level: &str, message: impl Into<String>) {
        if let Ok(mut guard) = self.inner.lock() {
            if guard.logs.len() >= MAX_LOG_LINES {
                guard.logs.pop_front();
            }
            guard.logs.push_back(json!({
                "ts": now_secs(),
                "level": level,
                "message": message.into()
            }));
        }
    }

    pub fn get_logs(&self) -> Vec<Value> {
        self.inner
            .lock()
            .map(|g| g.logs.iter().cloned().collect())
            .unwrap_or_default()
    }

    pub fn refresh_and_status(&self) -> Value {
        let Ok(mut guard) = self.inner.lock() else {
            return json!({"running": false, "pid": Value::Null});
        };
        if let Some(child) = guard.child.as_mut() {
            match child.try_wait() {
                Ok(Some(status)) => {
                    let code = status.code();
                    guard.child = None;
                    guard.pid = None;
                    guard.started_at = None;
                    if guard.logs.len() >= MAX_LOG_LINES {
                        guard.logs.pop_front();
                    }
                    guard.logs.push_back(json!({
                        "ts": now_secs(),
                        "level": "info",
                        "message": format!("Minecraft exited with status {:?}", code)
                    }));
                }
                Ok(None) => {}
                Err(_) => {}
            }
        }
        let running = guard.child.is_some();
        let uptime_sec = guard
            .started_at
            .map(|start| now_secs().saturating_sub(start))
            .unwrap_or(0);
        json!({
            "running": running,
            "pid": guard.pid,
            "instance_id": guard.instance_id,
            "mc_version": guard.mc_version,
            "loader": guard.loader,
            "uptime_sec": if running { uptime_sec } else { 0 }
        })
    }

    pub fn kill_active(&self) -> Result<Value, String> {
        let mut guard = self
            .inner
            .lock()
            .map_err(|_| "Launch state lock poisoned".to_string())?;
        let Some(mut child) = guard.child.take() else {
            return Ok(json!({"ok": true, "killed": false, "message": "No running game process."}));
        };
        let pid = guard.pid.take();
        guard.started_at = None;
        let _ = child.kill();
        let _ = child.wait();
        if guard.logs.len() >= MAX_LOG_LINES {
            guard.logs.pop_front();
        }
        guard.logs.push_back(json!({
            "ts": now_secs(),
            "level": "warn",
            "message": format!("Game process (PID {:?}) terminated by user.", pid)
        }));
        Ok(json!({"ok": true, "killed": true, "pid": pid}))
    }
}

fn java_binary_name() -> &'static str {
    if cfg!(target_os = "windows") {
        "java.exe"
    } else {
        "java"
    }
}

fn probe_java_major(java_path: &Path) -> Option<u32> {
    let output = Command::new(java_path).arg("-version").output().ok()?;
    let stderr = String::from_utf8_lossy(&output.stderr);
    let stdout = String::from_utf8_lossy(&output.stdout);
    let combined = format!("{stderr}\n{stdout}");
    for line in combined.lines() {
        if let Some(start) = line.find('"') {
            let rest = &line[start + 1..];
            if let Some(end) = rest.find('"') {
                let ver = &rest[..end];
                let first = ver.split('.').next().unwrap_or("");
                if let Ok(major) = first.parse::<u32>() {
                    if major == 1 {
                        if let Some(minor) = ver.split('.').nth(1).and_then(|s| s.parse::<u32>().ok()) {
                            return Some(minor);
                        }
                    }
                    return Some(major);
                }
            }
        }
    }
    None
}

pub fn discover_local_java_runtimes(app_dir: &Path) -> Vec<Value> {
    let bin_name = java_binary_name();
    let mut candidates: Vec<PathBuf> = Vec::new();

    // 1. Astren managed Java directory
    let managed = app_dir.join("java");
    if let Ok(entries) = fs::read_dir(&managed) {
        for entry in entries.flatten() {
            let p = entry.path();
            candidates.push(p.join("bin").join(bin_name));
            candidates.push(p.join("Contents").join("Home").join("bin").join(bin_name));
        }
    }

    // 2. JAVA_HOME
    if let Ok(jh) = std::env::var("JAVA_HOME") {
        if !jh.trim().is_empty() {
            candidates.push(PathBuf::from(jh).join("bin").join(bin_name));
        }
    }

    // 3. Standard OS JVM roots
    #[cfg(target_os = "macos")]
    {
        if let Ok(entries) = fs::read_dir("/Library/Java/JavaVirtualMachines") {
            for entry in entries.flatten() {
                candidates.push(
                    entry
                        .path()
                        .join("Contents")
                        .join("Home")
                        .join("bin")
                        .join(bin_name),
                );
            }
        }
    }
    #[cfg(target_os = "linux")]
    {
        if let Ok(entries) = fs::read_dir("/usr/lib/jvm") {
            for entry in entries.flatten() {
                candidates.push(entry.path().join("bin").join(bin_name));
            }
        }
    }

    // 4. PATH lookup
    if let Ok(path_env) = std::env::var("PATH") {
        for dir in std::env::split_paths(&path_env) {
            candidates.push(dir.join(bin_name));
        }
    }

    let mut seen = std::collections::HashSet::new();
    let mut found = Vec::new();
    for cand in candidates {
        if !cand.is_file() {
            continue;
        }
        let canon = fs::canonicalize(&cand).unwrap_or(cand);
        let key = canon.to_string_lossy().to_string();
        if !seen.insert(key.clone()) {
            continue;
        }
        if let Some(major) = probe_java_major(&canon) {
            found.push(json!({
                "path": key,
                "major": major,
                "managed": key.starts_with(&managed.to_string_lossy().to_string())
            }));
        }
    }
    found.sort_by(|a, b| {
        let ma = a.get("major").and_then(Value::as_u64).unwrap_or(0);
        let mb = b.get("major").and_then(Value::as_u64).unwrap_or(0);
        mb.cmp(&ma)
    });
    found
}

pub fn build_platform_jvm_args(
    preset: &str,
    java_major: u32,
    min_ram_mb: u64,
    max_ram_mb: u64,
    custom_args: &str,
    mc_version: &str,
) -> Vec<String> {
    let total_ram = probe_system_ram_mb();
    let safe_max = clamp_safe_ram_mb(max_ram_mb, total_ram);
    let safe_min = min_ram_mb.min(safe_max).max(512);
    let mut args = build_optimized_jvm_args(
        preset,
        java_major,
        u32::try_from(safe_min).unwrap_or(u32::MAX),
        u32::try_from(safe_max).unwrap_or(u32::MAX),
        custom_args,
        mc_version,
    );
    if cfg!(target_os = "macos") && !args.iter().any(|a| a == "-XstartOnFirstThread") {
        args.push("-XstartOnFirstThread".to_string());
    }
    args
}

#[tauri::command]
pub fn get_java_catalog(state: tauri::State<'_, ConfigState>) -> Value {
    let runtimes = discover_local_java_runtimes(state.app_dir());
    json!({
        "ok": true,
        "installed": runtimes,
        "recommended_for_1_21": recommended_java_major("1.21.4"),
        "recommended_for_1_20_4": recommended_java_major("1.20.4")
    })
}

#[tauri::command]
pub fn get_console_logs(launch: tauri::State<'_, LaunchState>) -> Vec<Value> {
    launch.get_logs()
}

#[tauri::command]
pub fn get_game_status(launch: tauri::State<'_, LaunchState>) -> Value {
    launch.refresh_and_status()
}

#[tauri::command]
pub fn kill_game(launch: tauri::State<'_, LaunchState>) -> Result<Value, String> {
    launch.kill_active()
}

#[tauri::command]
pub fn launch_game(
    config: tauri::State<'_, ConfigState>,
    launch: tauri::State<'_, LaunchState>,
    mc_version: Option<String>,
    loader: Option<String>,
    server_address: Option<String>,
) -> Result<Value, String> {
    let status = launch.refresh_and_status();
    if status.get("running").and_then(Value::as_bool) == Some(true) {
        return Err("Minecraft is already running.".into());
    }

    let snap = config.snapshot()?;
    let ver = mc_version
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .or_else(|| snap.get("last_version").and_then(Value::as_str))
        .unwrap_or("1.21.4")
        .to_string();
    let ldr_raw = loader
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .or_else(|| snap.get("last_loader").and_then(Value::as_str))
        .unwrap_or("fabric");

    if !is_supported_mc_1_20_plus(&ver) {
        return Err(format!(
            "Minecraft '{ver}' is below 1.20 and not supported by Astren Client."
        ));
    }
    let norm_loader = validate_modded_loader(ldr_raw)?;
    let required_java = recommended_java_major(&ver);

    let runtimes = discover_local_java_runtimes(config.app_dir());
    let chosen_java = runtimes
        .iter()
        .find(|rt| rt.get("major").and_then(Value::as_u64).unwrap_or(0) >= required_java as u64)
        .or_else(|| runtimes.first())
        .and_then(|rt| rt.get("path").and_then(Value::as_str))
        .map(ToString::to_string)
        .ok_or_else(|| {
            format!(
                "No Java runtime found. Please install Java {required_java} for Minecraft {ver}."
            )
        })?;

    let inst_dir = active_instance_dir(&config)?;
    let preset = snap
        .pointer("/optimization/jvm_preset")
        .and_then(Value::as_str)
        .unwrap_or("astren_ultra");
    let max_ram = snap
        .pointer("/java/ram_mb")
        .and_then(Value::as_u64)
        .unwrap_or(4096);
    let min_ram = snap
        .pointer("/java/min_ram_mb")
        .and_then(Value::as_u64)
        .unwrap_or(1024);
    let custom_args = snap
        .pointer("/java/jvm_args")
        .and_then(Value::as_str)
        .unwrap_or("");
    let jvm_args = build_platform_jvm_args(preset, required_java, min_ram, max_ram, custom_args, &ver);

    let mc_dir = config.app_dir().join("minecraft");
    let version_dir = mc_dir.join("versions").join(&ver);
    let version_jar = version_dir.join(format!("{ver}.jar"));

    launch.push_log(
        "info",
        format!("Prepared AstrenLaunch ({norm_loader} {ver}) with Java {required_java}"),
    );

    if !version_jar.is_file() {
        return Ok(json!({
            "ok": true,
            "launched": false,
            "needs_install": true,
            "mc_version": ver,
            "loader": norm_loader,
            "recommended_java": required_java,
            "java_path": chosen_java,
            "instance_dir": inst_dir.to_string_lossy(),
            "jvm_args": jvm_args,
            "server_address": server_address.unwrap_or_default(),
            "message": format!("Minecraft {ver} ({norm_loader}) files are not installed yet.")
        }));
    }

    let mut cmd = Command::new(&chosen_java);
    cmd.current_dir(&inst_dir)
        .args(&jvm_args)
        .arg("-version")
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    #[cfg(target_os = "linux")]
    {
        if snap
            .pointer("/optimization/linux_discrete_gpu")
            .and_then(Value::as_bool)
            .unwrap_or(true)
        {
            cmd.env("DRI_PRIME", "1");
            cmd.env("__NV_PRIME_RENDER_OFFLOAD", "1");
        }
    }

    let mut child = cmd
        .spawn()
        .map_err(|e| format!("Failed to start Java process: {e}"))?;
    let pid = child.id();

    if let Some(stdout) = child.stdout.take() {
        let log_state = launch.inner().clone();
        thread::spawn(move || {
            for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                log_state.push_log("info", line);
            }
        });
    }
    if let Some(stderr) = child.stderr.take() {
        let log_state = launch.inner().clone();
        thread::spawn(move || {
            for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                log_state.push_log("warn", line);
            }
        });
    }

    if let Ok(mut guard) = launch.inner.lock() {
        guard.child = Some(child);
        guard.pid = Some(pid);
        guard.instance_id = snap
            .get("selected_instance_id")
            .and_then(Value::as_str)
            .map(ToString::to_string);
        guard.mc_version = Some(ver.clone());
        guard.loader = Some(norm_loader.clone());
        guard.started_at = Some(now_secs());
    }

    Ok(json!({
        "ok": true,
        "launched": true,
        "pid": pid,
        "mc_version": ver,
        "loader": norm_loader,
        "java_path": chosen_java
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn launch_state_tracks_logs_and_idle_status() {
        let st = LaunchState::new();
        st.push_log("info", "Astren v1.1 boot");
        assert_eq!(st.get_logs().len(), 1);
        let status = st.refresh_and_status();
        assert_eq!(status.get("running").and_then(Value::as_bool), Some(false));
    }

    #[test]
    fn platform_jvm_args_generates_non_empty_flags() {
        let flags = build_platform_jvm_args("astren_ultra", 21, 1024, 4096, "", "1.21.4");
        assert!(!flags.is_empty());
        if cfg!(target_os = "macos") {
            assert!(flags.iter().any(|f| f == "-XstartOnFirstThread"));
        }
    }
}
