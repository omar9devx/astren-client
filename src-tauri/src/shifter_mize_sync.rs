//! Native Shift GUI, AstrenMize config, and version-matching Fabric API sync for Astren Client v1.1.
//!
//! Ensures Shift GUI & AstrenMize activate cleanly out-of-the-box by caching and syncing
//! the exact version-matching Fabric API (`Modrinth P7dR8mSH`) into the active instance's `mods/`.

use crate::config_store::ConfigState;
use crate::instances_store::active_instance_dir;
use astren_core::api_client::{download_file_verified, modrinth_project_versions};
use astren_core::astren_launch::{is_supported_mc_1_20_plus, validate_modded_loader};
use serde_json::{Value, json};
use std::fs;
use std::path::Path;

const FABRIC_API_PROJECT_ID: &str = "P7dR8mSH";

pub fn default_shift_gui_config() -> Value {
    json!({
        "enabled": true,
        "keybind": "key.keyboard.right.shift",
        "preset": "clean_pvp",
        "hud_scale": 1.0,
        "widgets": {
            "fps": {"enabled": true, "x": 12, "y": 12},
            "cps": {"enabled": true, "x": 12, "y": 38},
            "ping": {"enabled": true, "x": 12, "y": 64},
            "coords": {"enabled": true, "x": 12, "y": 90},
            "keystrokes": {"enabled": false, "x": 12, "y": 130}
        }
    })
}

pub fn default_mize_config() -> Value {
    json!({
        "enabled": true,
        "preset": "balanced",
        "custom_title_screen": true,
        "smooth_animations": true,
        "fast_world_load": true,
        "reduce_particles": false,
        "entity_culling": true
    })
}

fn read_or_default(path: &Path, default_val: Value) -> Value {
    fs::read_to_string(path)
        .ok()
        .and_then(|s| serde_json::from_str::<Value>(&s).ok())
        .unwrap_or(default_val)
}

fn write_pretty_json(path: &Path, val: &Value) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("Failed to create config dir: {e}"))?;
    }
    let text = serde_json::to_string_pretty(val)
        .map_err(|e| format!("Failed to serialize config JSON: {e}"))?;
    fs::write(path, text.as_bytes()).map_err(|e| format!("Failed to write config JSON: {e}"))
}

fn remove_stale_fabric_apis(mods_dir: &Path, keep_filename: &str) {
    let Ok(entries) = fs::read_dir(mods_dir) else {
        return;
    };
    for entry in entries.flatten() {
        let name = entry.file_name().to_string_lossy().to_string();
        let low = name.to_lowercase();
        if low.starts_with("fabric-api-") && low.ends_with(".jar") && name != keep_filename {
            let _ = fs::remove_file(entry.path());
        }
    }
}

pub fn sync_fabric_api_for_instance(
    app_dir: &Path,
    mods_dir: &Path,
    mc_version: &str,
    loader: &str,
) -> Result<Value, String> {
    let ldr = loader.trim().to_lowercase();
    if ldr != "fabric" && ldr != "quilt" {
        return Ok(json!({"ok": true, "skipped": true, "reason": "Fabric API only applies to Fabric/Quilt."}));
    }

    let cache_dir = app_dir.join("cache").join("fabric-api").join(mc_version);
    let _ = fs::create_dir_all(&cache_dir);

    // Check cache first
    if let Ok(entries) = fs::read_dir(&cache_dir) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_file() {
                let fname = entry.file_name().to_string_lossy().to_string();
                if fname.to_lowercase().starts_with("fabric-api-") && fname.ends_with(".jar") {
                    let _ = fs::create_dir_all(mods_dir);
                    remove_stale_fabric_apis(mods_dir, &fname);
                    let dest = mods_dir.join(&fname);
                    if !dest.is_file() {
                        fs::copy(&p, &dest)
                            .map_err(|e| format!("Failed to copy cached Fabric API: {e}"))?;
                    }
                    return Ok(json!({
                        "ok": true,
                        "cached": true,
                        "filename": fname,
                        "mc_version": mc_version
                    }));
                }
            }
        }
    }

    let versions = modrinth_project_versions(FABRIC_API_PROJECT_ID, mc_version, "fabric")?;
    let first = versions
        .as_array()
        .and_then(|arr| arr.first())
        .ok_or_else(|| format!("No Fabric API release found on Modrinth for MC {mc_version}."))?;
    let files = first
        .get("files")
        .and_then(Value::as_array)
        .ok_or_else(|| "Fabric API version has no files.".to_string())?;
    let primary = files
        .iter()
        .find(|f| f.get("primary").and_then(Value::as_bool) == Some(true))
        .or_else(|| files.first())
        .ok_or_else(|| "Fabric API primary file missing.".to_string())?;

    let url = primary
        .get("url")
        .and_then(Value::as_str)
        .ok_or_else(|| "Fabric API download URL missing.".to_string())?;
    let filename = primary
        .get("filename")
        .and_then(Value::as_str)
        .ok_or_else(|| "Fabric API filename missing.".to_string())?;
    if filename.contains("..") || filename.contains('/') || filename.contains('\\') {
        return Err("Invalid Fabric API filename returned by Modrinth.".into());
    }
    let sha1 = primary
        .pointer("/hashes/sha1")
        .and_then(Value::as_str);

    let cached_path = cache_dir.join(filename);
    download_file_verified(url, &cached_path, sha1, None)?;

    let _ = fs::create_dir_all(mods_dir);
    remove_stale_fabric_apis(mods_dir, filename);
    let dest = mods_dir.join(filename);
    fs::copy(&cached_path, &dest).map_err(|e| format!("Failed to install Fabric API: {e}"))?;

    Ok(json!({
        "ok": true,
        "cached": false,
        "filename": filename,
        "mc_version": mc_version
    }))
}

#[tauri::command]
pub fn get_shift_gui_config(state: tauri::State<'_, ConfigState>) -> Result<Value, String> {
    let path = active_instance_dir(&state)?
        .join("config")
        .join("astren_shifter.json");
    Ok(read_or_default(&path, default_shift_gui_config()))
}

#[tauri::command]
pub fn save_shift_gui_config(
    state: tauri::State<'_, ConfigState>,
    cfg: Value,
) -> Result<Value, String> {
    if !cfg.is_object() {
        return Err("Shift GUI config must be a JSON object.".into());
    }
    let path = active_instance_dir(&state)?
        .join("config")
        .join("astren_shifter.json");
    write_pretty_json(&path, &cfg)?;
    Ok(cfg)
}

#[tauri::command]
pub fn reset_shift_gui_layout(state: tauri::State<'_, ConfigState>) -> Result<Value, String> {
    let def = default_shift_gui_config();
    let path = active_instance_dir(&state)?
        .join("config")
        .join("astren_shifter.json");
    write_pretty_json(&path, &def)?;
    Ok(def)
}

#[tauri::command]
pub fn get_mize_config(state: tauri::State<'_, ConfigState>) -> Result<Value, String> {
    let path = active_instance_dir(&state)?
        .join("config")
        .join("astren_mize.json");
    Ok(read_or_default(&path, default_mize_config()))
}

#[tauri::command]
pub fn save_mize_config(
    state: tauri::State<'_, ConfigState>,
    cfg: Value,
) -> Result<Value, String> {
    if !cfg.is_object() {
        return Err("AstrenMize config must be a JSON object.".into());
    }
    let path = active_instance_dir(&state)?
        .join("config")
        .join("astren_mize.json");
    write_pretty_json(&path, &cfg)?;
    Ok(cfg)
}

#[tauri::command]
pub fn apply_mize_preset(
    state: tauri::State<'_, ConfigState>,
    preset_id: String,
) -> Result<Value, String> {
    let preset = match preset_id.trim().to_lowercase().as_str() {
        "ultra_low_end" => json!({
            "enabled": true,
            "preset": "ultra_low_end",
            "custom_title_screen": true,
            "smooth_animations": false,
            "fast_world_load": true,
            "reduce_particles": true,
            "entity_culling": true
        }),
        "competitive" => json!({
            "enabled": true,
            "preset": "competitive",
            "custom_title_screen": true,
            "smooth_animations": true,
            "fast_world_load": true,
            "reduce_particles": true,
            "entity_culling": true
        }),
        _ => default_mize_config(),
    };
    let path = active_instance_dir(&state)?
        .join("config")
        .join("astren_mize.json");
    write_pretty_json(&path, &preset)?;
    Ok(preset)
}

#[tauri::command]
pub fn sync_internal_mods(
    state: tauri::State<'_, ConfigState>,
    mc_version: Option<String>,
    loader: Option<String>,
) -> Result<Value, String> {
    let snap = state.snapshot()?;
    let ver = mc_version
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .or_else(|| snap.get("last_version").and_then(Value::as_str))
        .unwrap_or("1.21.4")
        .to_string();
    if !is_supported_mc_1_20_plus(&ver) {
        return Err(format!("Minecraft '{ver}' is below 1.20."));
    }
    let norm_loader = validate_modded_loader(
        loader
            .as_deref()
            .filter(|s| !s.trim().is_empty())
            .or_else(|| snap.get("last_loader").and_then(Value::as_str))
            .unwrap_or("fabric"),
    )?;

    let mods_dir = active_instance_dir(&state)?.join("mods");
    let fabric_api_res = sync_fabric_api_for_instance(state.app_dir(), &mods_dir, &ver, &norm_loader)?;

    // Also sync any prebuilt internal Shifter/Mize JARs cached under <APP_DIR>/cache/internal_mods/
    let internal_cache = state.app_dir().join("cache").join("internal_mods");
    let mut synced_internal: Vec<String> = Vec::new();
    if let Ok(entries) = fs::read_dir(&internal_cache) {
        let _ = fs::create_dir_all(&mods_dir);
        for entry in entries.flatten() {
            let p = entry.path();
            if !p.is_file() {
                continue;
            }
            let fname = entry.file_name().to_string_lossy().to_string();
            if fname.ends_with(".jar") && fname.contains(&ver) {
                let dest = mods_dir.join(&fname);
                if fs::copy(&p, &dest).is_ok() {
                    synced_internal.push(fname);
                }
            }
        }
    }

    Ok(json!({
        "ok": true,
        "mc_version": ver,
        "loader": norm_loader,
        "fabric_api": fabric_api_res,
        "synced_internal_jars": synced_internal
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    #[test]
    fn default_shifter_and_mize_configs_are_valid_objects() {
        let s = default_shift_gui_config();
        assert_eq!(s.get("enabled").and_then(Value::as_bool), Some(true));
        let m = default_mize_config();
        assert_eq!(m.get("preset").and_then(Value::as_str), Some("balanced"));
    }

    #[test]
    fn stale_fabric_api_cleanup_removes_only_mismatched_jars() {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!("astren_fapi_{nanos}"));
        let _ = fs::create_dir_all(&dir);
        let _ = fs::write(dir.join("fabric-api-0.90.0+1.20.4.jar"), b"old");
        let _ = fs::write(dir.join("fabric-api-0.115.0+1.21.4.jar"), b"new");
        let _ = fs::write(dir.join("sodium-0.6.jar"), b"keep");

        remove_stale_fabric_apis(&dir, "fabric-api-0.115.0+1.21.4.jar");
        assert!(!dir.join("fabric-api-0.90.0+1.20.4.jar").exists());
        assert!(dir.join("fabric-api-0.115.0+1.21.4.jar").exists());
        assert!(dir.join("sodium-0.6.jar").exists());
        let _ = fs::remove_dir_all(dir);
    }
}
