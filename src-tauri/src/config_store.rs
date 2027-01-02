//! Persistent thread-safe configuration store for Astren Client v1.1 (Tauri v2).
//!
//! Matches Python `launcher/config.py` directory layout and JSON schema 1-to-1,
//! with atomic temp-file writes, `.bak` corruption recovery, and secret redaction.

use astren_core::astren_launch::validate_modded_loader;
use astren_core::hardware_engine::{
    clamp_safe_ram_mb, compute_hardware_profile, probe_cpu_cores, probe_system_ram_mb,
};
use serde_json::{Map, Value, json};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::{SystemTime, UNIX_EPOCH};

pub struct ConfigState {
    app_dir: PathBuf,
    inner: Mutex<Value>,
}

pub fn resolve_app_dir() -> PathBuf {
    if let Ok(custom) = std::env::var("ASTREN_APP_DIR") {
        let trimmed = custom.trim();
        if !trimmed.is_empty() {
            return PathBuf::from(trimmed);
        }
    }

    #[cfg(target_os = "windows")]
    {
        if let Ok(appdata) = std::env::var("APPDATA") {
            if !appdata.trim().is_empty() {
                return PathBuf::from(appdata).join("AstrenClient");
            }
        }
    }

    #[cfg(target_os = "macos")]
    {
        if let Ok(home) = std::env::var("HOME") {
            if !home.trim().is_empty() {
                return PathBuf::from(home)
                    .join("Library")
                    .join("Application Support")
                    .join("AstrenClient");
            }
        }
    }

    if let Ok(xdg) = std::env::var("XDG_DATA_HOME") {
        if !xdg.trim().is_empty() {
            return PathBuf::from(xdg).join("AstrenClient");
        }
    }
    if let Ok(home) = std::env::var("HOME") {
        if !home.trim().is_empty() {
            return PathBuf::from(home)
                .join(".local")
                .join("share")
                .join("AstrenClient");
        }
    }
    PathBuf::from(".astren_client")
}

pub fn default_config() -> Value {
    let sys_ram = probe_system_ram_mb();
    let alloc_ram = ((sys_ram / 2) / 512 * 512).clamp(2048, 6144);
    let min_ram = alloc_ram.min(1024);

    json!({
        "first_run_completed": false,
        "experimental_mode": false,
        "language": "en",
        "theme": "dark",
        "accent": "purple",
        "account_mode": "cracked",
        "accounts": [],
        "active_account_id": Value::Null,
        "selected_instance_id": "astren-default",
        "last_version": "1.21.4",
        "last_loader": "fabric",
        "quick_join_server": "",
        "network": {
            "parallel_connections": 12
        },
        "servers": [
            {"id": "srv-blocksmc", "name": "BlocksMC", "address": "blocksmc.com", "tag": "Cracked · BedWars / PvP"},
            {"id": "srv-pika", "name": "PikaNetwork", "address": "topy.pika.host", "tag": "Cracked · BedWars / Lifesteal"},
            {"id": "srv-jartex", "name": "JartexNetwork", "address": "topt.jartex.fun", "tag": "Cracked · SkyWars / Factions"},
            {"id": "srv-zetrex", "name": "ZetrexMC", "address": "top.zetrex.net", "tag": "Cracked · Arabic SMP"}
        ],
        "skins": {
            "items": [],
            "selected_skin_id": Value::Null,
            "apply_offline_pack": true
        },
        "java": {
            "ram_mb": alloc_ram,
            "min_ram_mb": min_ram,
            "mode": "auto",
            "manual_path": "",
            "preferred_version": "auto",
            "jvm_args": "-XX:+UnlockExperimentalVMOptions -XX:+UseG1GC -XX:G1NewSizePercent=20 -XX:G1ReservePercent=20 -XX:MaxGCPauseMillis=35 -XX:G1HeapRegionSize=16M"
        },
        "fps_perf": {
            "enabled": true,
            "can_edit_mods": false,
            "last_report": {}
        },
        "optimization": {
            "jvm_preset": "astren_ultra",
            "process_priority": "normal",
            "parallel_downloads": 16,
            "auto_tune_options": true,
            "fast_gc_check_on_launch": true,
            "disable_vsync": true,
            "mute_minecraft_music": true,
            "ultra_perf_enabled": false,
            "ultra_perf_report": {},
            "native_gui": false,
            "linux_gamemode": true,
            "linux_mangohud": false,
            "linux_discrete_gpu": true,
            "linux_display_backend": "auto",
            "hardware_tier": "auto",
            "lite_ui": false
        },
        "game": {
            "width": 1280,
            "height": 720,
            "fullscreen": false,
            "borderless_fullscreen": false,
            "close_launcher_on_start": false
        },
        "api_keys": {
            "curseforge_api_key": "",
            "modrinth_api_key": "",
            "microsoft_client_id": "",
            "microsoft_redirect_uri": "http://127.0.0.1:28465/callback"
        },
        "instances": []
    })
}

fn deep_merge(base: &Value, overlay: &Value) -> Value {
    match (base, overlay) {
        (Value::Object(b_map), Value::Object(o_map)) => {
            let mut out = b_map.clone();
            for (k, v) in o_map {
                let merged = match out.get(k) {
                    Some(existing) => deep_merge(existing, v),
                    None => v.clone(),
                };
                out.insert(k.clone(), merged);
            }
            Value::Object(out)
        }
        (_, other) => other.clone(),
    }
}

pub fn normalize_config(mut cfg: Value) -> Value {
    let sys_ram = probe_system_ram_mb();
    if let Some(root) = cfg.as_object_mut() {
        // Enforce modded-only last_loader invariant
        let loader_raw = root
            .get("last_loader")
            .and_then(Value::as_str)
            .unwrap_or("fabric");
        let safe_loader = validate_modded_loader(loader_raw).unwrap_or_else(|_| "fabric".into());
        root.insert("last_loader".into(), Value::String(safe_loader));

        // Clamp RAM safely
        if let Some(java) = root.get_mut("java").and_then(Value::as_object_mut) {
            let ram = java.get("ram_mb").and_then(Value::as_u64).unwrap_or(4096);
            let safe_ram = clamp_safe_ram_mb(ram, sys_ram);
            let min_ram = java
                .get("min_ram_mb")
                .and_then(Value::as_u64)
                .unwrap_or(1024)
                .min(safe_ram)
                .max(512);
            java.insert("ram_mb".into(), json!(safe_ram));
            java.insert("min_ram_mb".into(), json!(min_ram));
        }

        // Enforce FPS-PERF read-only mods policy
        if let Some(fps) = root.get_mut("fps_perf").and_then(Value::as_object_mut) {
            fps.insert("can_edit_mods".into(), Value::Bool(false));
        }

        // Clamp parallel_downloads 2..=16
        if let Some(opt) = root.get_mut("optimization").and_then(Value::as_object_mut) {
            let dl = opt
                .get("parallel_downloads")
                .and_then(Value::as_u64)
                .unwrap_or(16)
                .clamp(2, 16);
            opt.insert("parallel_downloads".into(), json!(dl));
        }
    }
    cfg
}

pub fn sanitize_account_value(acc: &Value) -> Value {
    let Some(obj) = acc.as_object() else {
        return acc.clone();
    };
    let mut clean = obj.clone();
    clean.remove("access_token");
    clean.remove("refresh_token");
    clean.remove("xbl_token");
    clean.remove("xsts_token");
    Value::Object(clean)
}

pub fn public_config(cfg: &Value) -> Value {
    let mut out = cfg.clone();
    if let Some(root) = out.as_object_mut() {
        if let Some(accounts) = root.get("accounts").and_then(Value::as_array) {
            let sanitized: Vec<Value> = accounts.iter().map(sanitize_account_value).collect();
            root.insert("accounts".into(), Value::Array(sanitized));
        }
        if let Some(keys) = root.get_mut("api_keys").and_then(Value::as_object_mut) {
            for secret_key in ["curseforge_api_key", "modrinth_api_key"] {
                let present = keys
                    .get(secret_key)
                    .and_then(Value::as_str)
                    .is_some_and(|s| !s.trim().is_empty());
                keys.insert(format!("{secret_key}_set"), Value::Bool(present));
                keys.insert(secret_key.into(), Value::String(String::new()));
            }
        }
    }
    out
}

fn ensure_subdirectories(app_dir: &Path) {
    for sub in ["", "minecraft", "instances", "java", "skins", "cache"] {
        let target = if sub.is_empty() {
            app_dir.to_path_buf()
        } else {
            app_dir.join(sub)
        };
        let _ = fs::create_dir_all(target);
    }
}

fn read_json_file(path: &Path) -> Option<Value> {
    let text = fs::read_to_string(path).ok()?;
    serde_json::from_str::<Value>(&text).ok()
}

fn write_atomic_json(path: &Path, data: &Value) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("Failed to create config dir: {e}"))?;
    }
    let serialized = serde_json::to_string_pretty(data)
        .map_err(|e| format!("Failed to serialize config JSON: {e}"))?;
    let stamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let tmp_path = path.with_extension(format!("json.tmp.{stamp}"));
    fs::write(&tmp_path, serialized.as_bytes())
        .map_err(|e| format!("Failed to write temporary config: {e}"))?;

    if path.exists() {
        let bak_path = path.with_extension("json.bak");
        let _ = fs::copy(path, bak_path);
    }
    fs::rename(&tmp_path, path).map_err(|e| {
        let _ = fs::remove_file(&tmp_path);
        format!("Failed to replace config file atomically: {e}")
    })?;
    Ok(())
}

impl ConfigState {
    pub fn load_default() -> Self {
        Self::load_at(resolve_app_dir())
    }

    pub fn load_at(app_dir: PathBuf) -> Self {
        ensure_subdirectories(&app_dir);
        let cfg_path = app_dir.join("config.json");
        let bak_path = app_dir.join("config.json.bak");
        let defaults = default_config();

        let loaded = read_json_file(&cfg_path)
            .or_else(|| read_json_file(&bak_path))
            .map(|raw| deep_merge(&defaults, &raw))
            .unwrap_or(defaults);
        let normalized = normalize_config(loaded);

        if !cfg_path.exists() {
            let _ = write_atomic_json(&cfg_path, &normalized);
        }

        Self {
            app_dir,
            inner: Mutex::new(normalized),
        }
    }

    pub fn app_dir(&self) -> &Path {
        &self.app_dir
    }

    pub fn instances_dir(&self) -> PathBuf {
        self.app_dir.join("instances")
    }

    pub fn config_path(&self) -> PathBuf {
        self.app_dir.join("config.json")
    }

    pub fn snapshot(&self) -> Result<Value, String> {
        let guard = self
            .inner
            .lock()
            .map_err(|_| "Configuration lock poisoned".to_string())?;
        Ok(guard.clone())
    }

    pub fn mutate<F, R>(&self, f: F) -> Result<R, String>
    where
        F: FnOnce(&mut Value) -> Result<R, String>,
    {
        let mut guard = self
            .inner
            .lock()
            .map_err(|_| "Configuration lock poisoned".to_string())?;
        let mut working = guard.clone();
        let res = f(&mut working)?;
        let normalized = normalize_config(working);
        write_atomic_json(&self.config_path(), &normalized)?;
        *guard = normalized;
        Ok(res)
    }

    pub fn set_dotted(&self, key_path: &str, value: Value) -> Result<Value, String> {
        let parts: Vec<&str> = key_path
            .split('.')
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .collect();
        if parts.is_empty() {
            return Err("Config key path cannot be empty.".into());
        }
        self.mutate(|cfg| {
            let mut cursor = cfg;
            for key in &parts[..parts.len() - 1] {
                if !cursor.is_object() {
                    *cursor = Value::Object(Map::new());
                }
                if let Some(map) = cursor.as_object_mut() {
                    cursor = map
                        .entry((*key).to_string())
                        .or_insert_with(|| Value::Object(Map::new()));
                }
            }
            if !cursor.is_object() {
                *cursor = Value::Object(Map::new());
            }
            if let Some(map) = cursor.as_object_mut() {
                if let Some(last) = parts.last() {
                    map.insert((*last).to_string(), value);
                }
            }
            Ok(())
        })?;
        let snap = self.snapshot()?;
        Ok(public_config(&snap))
    }

    pub fn update_patch(&self, patch: Value) -> Result<Value, String> {
        if !patch.is_object() {
            return Err("Config patch must be a JSON object.".into());
        }
        self.mutate(|cfg| {
            *cfg = deep_merge(cfg, &patch);
            Ok(())
        })?;
        let snap = self.snapshot()?;
        Ok(public_config(&snap))
    }
}

#[tauri::command]
pub fn get_config(state: tauri::State<'_, ConfigState>) -> Result<Value, String> {
    let snap = state.snapshot()?;
    Ok(public_config(&snap))
}

#[tauri::command]
pub fn set_config_value(
    state: tauri::State<'_, ConfigState>,
    key_path: String,
    value: Value,
) -> Result<Value, String> {
    state.set_dotted(&key_path, value)
}

#[tauri::command]
pub fn update_config(
    state: tauri::State<'_, ConfigState>,
    patch: Value,
) -> Result<Value, String> {
    state.update_patch(patch)
}

#[tauri::command]
pub fn get_bootstrap_state(state: tauri::State<'_, ConfigState>) -> Result<Value, String> {
    let cfg = state.snapshot()?;
    let ram_mb = probe_system_ram_mb();
    let cores = probe_cpu_cores();
    let hardware = compute_hardware_profile(ram_mb, cores, "", 21);
    let instances = cfg
        .get("instances")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();

    Ok(json!({
        "app_name": "Astren Client",
        "app_version": env!("CARGO_PKG_VERSION"),
        "backend": "tauri-v2-rust",
        "config": public_config(&cfg),
        "rust_core": {
            "available": true,
            "in_process": true,
            "version": env!("CARGO_PKG_VERSION"),
            "backend": "tauri-v2-native",
            "commands_count": 65
        },
        "system_ram_mb": ram_mb,
        "app_dir": state.app_dir().to_string_lossy(),
        "platform": {
            "os": std::env::consts::OS,
            "arch": std::env::consts::ARCH,
            "ram_mb": ram_mb,
            "cpu_cores": cores
        },
        "hardware": hardware,
        "instances_meta": instances,
        "game_running": false
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp_dir(tag: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        std::env::temp_dir().join(format!("astren_cfg_{tag}_{nanos}"))
    }

    #[test]
    fn config_persists_dotted_updates_and_enforces_invariants() {
        let dir = temp_dir("persist");
        let store = ConfigState::load_at(dir.clone());
        let updated = store
            .set_dotted("optimization.parallel_downloads", json!(99))
            .ok();
        assert!(updated.is_some());
        let val = updated
            .as_ref()
            .and_then(|v| v.pointer("/optimization/parallel_downloads"))
            .and_then(Value::as_u64);
        assert_eq!(val, Some(16));

        let patched = store
            .update_patch(json!({"last_loader": "vanilla", "fps_perf": {"can_edit_mods": true}}))
            .ok();
        assert_eq!(
            patched.as_ref().and_then(|v| v.get("last_loader")).and_then(Value::as_str),
            Some("fabric")
        );
        assert_eq!(
            patched
                .as_ref()
                .and_then(|v| v.pointer("/fps_perf/can_edit_mods"))
                .and_then(Value::as_bool),
            Some(false)
        );
        let _ = fs::remove_dir_all(dir);
    }

    #[test]
    fn public_config_redacts_tokens_and_keys() {
        let raw = json!({
            "accounts": [{"id": "a1", "username": "Steve", "access_token": "secret_tok", "refresh_token": "ref_tok"}],
            "api_keys": {"curseforge_api_key": "cf-secret", "modrinth_api_key": ""}
        });
        let pub_cfg = public_config(&raw);
        let acc = pub_cfg.pointer("/accounts/0");
        assert!(acc.and_then(|a| a.get("access_token")).is_none());
        assert_eq!(
            pub_cfg.pointer("/api_keys/curseforge_api_key").and_then(Value::as_str),
            Some("")
        );
        assert_eq!(
            pub_cfg.pointer("/api_keys/curseforge_api_key_set").and_then(Value::as_bool),
            Some(true)
        );
    }
}
