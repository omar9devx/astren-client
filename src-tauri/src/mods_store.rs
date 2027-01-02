//! Native instance mods manager for Astren Client v1.1 (Tauri v2).
//!
//! Lists, toggles, bulk-enables/disables, deletes, and checks conflicts on
//! mods inside the active instance's `mods/` directory using `astren_core`.

use crate::config_store::ConfigState;
use crate::instances_store::active_instance_dir;
use astren_core::mod_conflict_engine::detect_mod_conflicts_in_dir;
use serde_json::{Value, json};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

fn validate_mod_filename(filename: &str) -> Result<String, String> {
    let clean = filename.trim();
    if clean.is_empty()
        || clean.contains("..")
        || clean.contains('/')
        || clean.contains('\\')
        || clean.contains('\0')
    {
        return Err("Invalid mod filename.".into());
    }
    if !(clean.ends_with(".jar") || clean.ends_with(".jar.disabled")) {
        return Err("Mod file must end with '.jar' or '.jar.disabled'.".into());
    }
    Ok(clean.to_string())
}

fn active_mods_dir(store: &ConfigState) -> Result<PathBuf, String> {
    let dir = active_instance_dir(store)?.join("mods");
    fs::create_dir_all(&dir).map_err(|e| format!("Failed to prepare mods folder: {e}"))?;
    Ok(dir)
}

pub fn list_mods_in_dir(mods_dir: &Path) -> Vec<Value> {
    let Ok(entries) = fs::read_dir(mods_dir) else {
        return Vec::new();
    };
    let mut items: Vec<Value> = Vec::new();
    for entry in entries.flatten() {
        let path = entry.path();
        if !path.is_file() {
            continue;
        }
        let filename = entry.file_name().to_string_lossy().to_string();
        let enabled = if filename.ends_with(".jar") {
            true
        } else if filename.ends_with(".jar.disabled") {
            false
        } else {
            continue;
        };

        let meta = fs::metadata(&path).ok();
        let size_bytes = meta.as_ref().map(|m| m.len()).unwrap_or(0);
        let modified = meta
            .and_then(|m| m.modified().ok())
            .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
            .map(|d| d.as_secs())
            .unwrap_or(0);
        let display_name = filename
            .trim_end_matches(".disabled")
            .trim_end_matches(".jar")
            .to_string();

        items.push(json!({
            "filename": filename,
            "name": display_name,
            "enabled": enabled,
            "size_bytes": size_bytes,
            "modified_at": modified
        }));
    }
    items.sort_by(|a, b| {
        let fa = a.get("filename").and_then(Value::as_str).unwrap_or("");
        let fb = b.get("filename").and_then(Value::as_str).unwrap_or("");
        fa.to_lowercase().cmp(&fb.to_lowercase())
    });
    items
}

pub fn toggle_mod_in_dir(mods_dir: &Path, filename: &str) -> Result<Vec<Value>, String> {
    let clean = validate_mod_filename(filename)?;
    let src = mods_dir.join(&clean);
    if !src.is_file() {
        return Err(format!("Mod '{clean}' not found."));
    }
    let dst_name = if let Some(stripped) = clean.strip_suffix(".disabled") {
        stripped.to_string()
    } else {
        format!("{clean}.disabled")
    };
    let dst = mods_dir.join(dst_name);
    fs::rename(&src, &dst).map_err(|e| format!("Failed to toggle mod '{clean}': {e}"))?;
    Ok(list_mods_in_dir(mods_dir))
}

pub fn set_all_mods_in_dir(mods_dir: &Path, enabled: bool) -> Result<Vec<Value>, String> {
    let entries = fs::read_dir(mods_dir).map_err(|e| format!("Failed to read mods folder: {e}"))?;
    for entry in entries.flatten() {
        let path = entry.path();
        if !path.is_file() {
            continue;
        }
        let name = entry.file_name().to_string_lossy().to_string();
        if enabled {
            if let Some(stripped) = name.strip_suffix(".disabled") {
                if stripped.ends_with(".jar") {
                    let _ = fs::rename(&path, mods_dir.join(stripped));
                }
            }
        } else if name.ends_with(".jar") {
            let _ = fs::rename(&path, mods_dir.join(format!("{name}.disabled")));
        }
    }
    Ok(list_mods_in_dir(mods_dir))
}

pub fn delete_mod_in_dir(mods_dir: &Path, filename: &str) -> Result<Vec<Value>, String> {
    let clean = validate_mod_filename(filename)?;
    let target = mods_dir.join(&clean);
    if !target.is_file() {
        return Err(format!("Mod '{clean}' not found."));
    }
    fs::remove_file(&target).map_err(|e| format!("Failed to delete mod '{clean}': {e}"))?;
    Ok(list_mods_in_dir(mods_dir))
}

pub fn disable_mods_in_dir(mods_dir: &Path, filenames: &[String]) -> Result<Vec<Value>, String> {
    for raw in filenames {
        if let Ok(clean) = validate_mod_filename(raw) {
            if clean.ends_with(".jar") {
                let src = mods_dir.join(&clean);
                if src.is_file() {
                    let _ = fs::rename(&src, mods_dir.join(format!("{clean}.disabled")));
                }
            }
        }
    }
    Ok(list_mods_in_dir(mods_dir))
}

#[tauri::command]
pub fn list_instance_mods(state: tauri::State<'_, ConfigState>) -> Result<Vec<Value>, String> {
    let dir = active_mods_dir(&state)?;
    Ok(list_mods_in_dir(&dir))
}

#[tauri::command]
pub fn toggle_instance_mod(
    state: tauri::State<'_, ConfigState>,
    filename: String,
) -> Result<Vec<Value>, String> {
    let dir = active_mods_dir(&state)?;
    toggle_mod_in_dir(&dir, &filename)
}

#[tauri::command]
pub fn set_all_instance_mods_enabled(
    state: tauri::State<'_, ConfigState>,
    enabled: bool,
) -> Result<Vec<Value>, String> {
    let dir = active_mods_dir(&state)?;
    set_all_mods_in_dir(&dir, enabled)
}

#[tauri::command]
pub fn delete_instance_mod(
    state: tauri::State<'_, ConfigState>,
    filename: String,
) -> Result<Vec<Value>, String> {
    let dir = active_mods_dir(&state)?;
    delete_mod_in_dir(&dir, &filename)
}

#[tauri::command]
pub fn check_mod_conflicts(state: tauri::State<'_, ConfigState>) -> Result<Value, String> {
    let dir = active_mods_dir(&state)?;
    Ok(detect_mod_conflicts_in_dir(&dir))
}

#[tauri::command]
pub fn disable_conflicting_mods(
    state: tauri::State<'_, ConfigState>,
    filenames: Vec<String>,
) -> Result<Vec<Value>, String> {
    let dir = active_mods_dir(&state)?;
    disable_mods_in_dir(&dir, &filenames)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::SystemTime;

    fn temp_mods(tag: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!("astren_mods_{tag}_{nanos}"));
        let _ = fs::create_dir_all(&dir);
        dir
    }

    #[test]
    fn mod_filename_blocks_path_traversal() {
        assert!(validate_mod_filename("../evil.jar").is_err());
        assert!(validate_mod_filename("sub/mod.jar").is_err());
        assert!(validate_mod_filename("readme.txt").is_err());
        assert!(validate_mod_filename("sodium-0.6.jar").is_ok());
        assert!(validate_mod_filename("sodium-0.6.jar.disabled").is_ok());
    }

    #[test]
    fn toggle_bulk_and_delete_mods_work_cleanly() {
        let dir = temp_mods("ops");
        let _ = fs::write(dir.join("sodium.jar"), b"fake");
        let _ = fs::write(dir.join("lithium.jar"), b"fake");

        let toggled = toggle_mod_in_dir(&dir, "sodium.jar").unwrap_or_default();
        assert_eq!(toggled.len(), 2);
        let sodium_enabled = toggled
            .iter()
            .find(|m| m.get("name").and_then(Value::as_str) == Some("sodium"))
            .and_then(|m| m.get("enabled"))
            .and_then(Value::as_bool);
        assert_eq!(sodium_enabled, Some(false));

        let all_on = set_all_mods_in_dir(&dir, true).unwrap_or_default();
        assert!(all_on.iter().all(|m| m.get("enabled").and_then(Value::as_bool) == Some(true)));

        let after_del = delete_mod_in_dir(&dir, "lithium.jar").unwrap_or_default();
        assert_eq!(after_del.len(), 1);
        let _ = fs::remove_dir_all(dir);
    }
}
