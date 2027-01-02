//! Native modded-only MC 1.20+ instance manager for Astren Client v1.1 (Tauri v2).
//!
//! Enforces Astren Client's strict invariants:
//! - Minecraft 1.20+ only (`is_supported_mc_1_20_plus`)
//! - Modded-only / Zero Vanilla (`validate_modded_loader`)
//! - Path-traversal-safe instance directories under `<APP_DIR>/instances/<id>`

use crate::config_store::ConfigState;
use astren_core::astren_launch::{is_supported_mc_1_20_plus, validate_modded_loader};
use serde_json::{Value, json};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

pub fn sanitize_instance_id(raw: &str) -> String {
    let mut out = String::new();
    let mut prev_dash = false;
    for ch in raw.trim().chars() {
        let low = ch.to_ascii_lowercase();
        if low.is_ascii_alphanumeric() {
            out.push(low);
            prev_dash = false;
        } else if !prev_dash && !out.is_empty() {
            out.push('-');
            prev_dash = true;
        }
    }
    while out.ends_with('-') {
        out.pop();
    }
    if out.is_empty() {
        "astren-instance".to_string()
    } else {
        out.chars().take(48).collect()
    }
}

fn ensure_instance_dirs(base: &Path) -> Result<(), String> {
    for sub in ["", "mods", "config", "resourcepacks", "shaderpacks", "saves", "screenshots"] {
        let dir = if sub.is_empty() {
            base.to_path_buf()
        } else {
            base.join(sub)
        };
        fs::create_dir_all(&dir).map_err(|e| format!("Failed to create instance folder: {e}"))?;
    }
    Ok(())
}

fn count_mods_in_dir(mods_dir: &Path) -> (usize, usize) {
    let Ok(entries) = fs::read_dir(mods_dir) else {
        return (0, 0);
    };
    let mut enabled = 0usize;
    let mut disabled = 0usize;
    for entry in entries.flatten() {
        if !entry.path().is_file() {
            continue;
        }
        let name = entry.file_name().to_string_lossy().to_string();
        if name.ends_with(".jar") {
            enabled += 1;
        } else if name.ends_with(".jar.disabled") {
            disabled += 1;
        }
    }
    (enabled, disabled)
}

fn copy_dir_recursive(src: &Path, dst: &Path) -> Result<(), String> {
    fs::create_dir_all(dst).map_err(|e| format!("Failed to create destination dir: {e}"))?;
    let entries = fs::read_dir(src).map_err(|e| format!("Failed to read source dir: {e}"))?;
    for entry in entries.flatten() {
        let from = entry.path();
        let to = dst.join(entry.file_name());
        if from.is_dir() {
            copy_dir_recursive(&from, &to)?;
        } else if from.is_file() {
            fs::copy(&from, &to).map_err(|e| format!("Failed to copy instance file: {e}"))?;
        }
    }
    Ok(())
}

pub fn active_instance_dir(store: &ConfigState) -> Result<PathBuf, String> {
    let snap = store.snapshot()?;
    let selected = snap
        .get("selected_instance_id")
        .and_then(Value::as_str)
        .unwrap_or("astren-default");
    let safe_id = sanitize_instance_id(selected);
    let dir = store.instances_dir().join(safe_id);
    ensure_instance_dirs(&dir)?;
    Ok(dir)
}

pub fn list_instances_impl(store: &ConfigState) -> Result<Vec<Value>, String> {
    let snap = store.snapshot()?;
    let selected_id = snap
        .get("selected_instance_id")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_string();
    let instances = snap
        .get("instances")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();

    let mut enriched = Vec::with_capacity(instances.len());
    for mut inst in instances {
        if let Some(obj) = inst.as_object_mut() {
            let id = obj
                .get("id")
                .and_then(Value::as_str)
                .unwrap_or("astren-default")
                .to_string();
            let mods_dir = store.instances_dir().join(sanitize_instance_id(&id)).join("mods");
            let (enabled, disabled) = count_mods_in_dir(&mods_dir);
            obj.insert("mods_count".into(), json!(enabled + disabled));
            obj.insert("mods_enabled".into(), json!(enabled));
            obj.insert("mods_disabled".into(), json!(disabled));
            obj.insert("selected".into(), json!(id == selected_id));
        }
        enriched.push(inst);
    }
    Ok(enriched)
}

pub fn create_instance_impl(
    store: &ConfigState,
    name: &str,
    mc_version: &str,
    loader: &str,
) -> Result<Value, String> {
    let clean_name = name.trim();
    if clean_name.is_empty() {
        return Err("Instance name cannot be empty.".into());
    }
    let clean_ver = mc_version.trim();
    if !is_supported_mc_1_20_plus(clean_ver) {
        return Err(format!(
            "Minecraft '{clean_ver}' is below 1.20 and not supported by Astren Client."
        ));
    }
    let norm_loader = validate_modded_loader(loader)?;
    let now_sec = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);

    let created = store.mutate(|cfg| {
        let Some(root) = cfg.as_object_mut() else {
            return Err("Invalid config root object.".into());
        };
        let instances = root
            .entry("instances")
            .or_insert_with(|| Value::Array(Vec::new()));
        let Some(list) = instances.as_array_mut() else {
            return Err("Invalid instances list in config.".into());
        };

        let base_id = sanitize_instance_id(clean_name);
        let mut candidate = base_id.clone();
        let mut suffix = 2usize;
        while list
            .iter()
            .any(|it| it.get("id").and_then(Value::as_str) == Some(candidate.as_str()))
        {
            candidate = format!("{base_id}-{suffix}");
            suffix += 1;
        }

        let inst_dir = store.instances_dir().join(&candidate);
        ensure_instance_dirs(&inst_dir)?;

        let record = json!({
            "id": candidate,
            "name": clean_name,
            "mc_version": clean_ver,
            "loader": norm_loader,
            "created_at": now_sec,
            "path": inst_dir.to_string_lossy()
        });
        list.push(record.clone());
        root.insert("selected_instance_id".into(), Value::String(candidate));
        root.insert("last_version".into(), Value::String(clean_ver.to_string()));
        root.insert("last_loader".into(), Value::String(norm_loader));
        Ok(record)
    })?;

    Ok(created)
}

pub fn select_instance_impl(store: &ConfigState, instance_id: &str) -> Result<Value, String> {
    let target = instance_id.trim();
    store.mutate(|cfg| {
        let Some(root) = cfg.as_object_mut() else {
            return Err("Invalid config root object.".into());
        };
        let found = root
            .get("instances")
            .and_then(Value::as_array)
            .and_then(|list| {
                list.iter()
                    .find(|it| it.get("id").and_then(Value::as_str) == Some(target))
                    .cloned()
            })
            .ok_or_else(|| format!("Instance '{target}' not found."))?;

        root.insert("selected_instance_id".into(), Value::String(target.to_string()));
        if let Some(ver) = found.get("mc_version").and_then(Value::as_str) {
            root.insert("last_version".into(), Value::String(ver.to_string()));
        }
        if let Some(ldr) = found.get("loader").and_then(Value::as_str) {
            root.insert("last_loader".into(), Value::String(ldr.to_string()));
        }
        Ok(found)
    })
}

pub fn update_instance_impl(
    store: &ConfigState,
    instance_id: &str,
    mc_version: Option<&str>,
    loader: Option<&str>,
) -> Result<Value, String> {
    let target = instance_id.trim();
    let new_ver = match mc_version.map(str::trim).filter(|s| !s.is_empty()) {
        Some(v) => {
            if !is_supported_mc_1_20_plus(v) {
                return Err(format!(
                    "Minecraft '{v}' is below 1.20 and not supported by Astren Client."
                ));
            }
            Some(v.to_string())
        }
        None => None,
    };
    let new_loader = match loader.map(str::trim).filter(|s| !s.is_empty()) {
        Some(l) => Some(validate_modded_loader(l)?),
        None => None,
    };

    store.mutate(|cfg| {
        let Some(root) = cfg.as_object_mut() else {
            return Err("Invalid config root object.".into());
        };
        let Some(list) = root.get_mut("instances").and_then(Value::as_array_mut) else {
            return Err("Invalid instances list in config.".into());
        };
        let Some(entry) = list
            .iter_mut()
            .find(|it| it.get("id").and_then(Value::as_str) == Some(target))
        else {
            return Err(format!("Instance '{target}' not found."));
        };
        if let Some(obj) = entry.as_object_mut() {
            if let Some(v) = &new_ver {
                obj.insert("mc_version".into(), Value::String(v.clone()));
            }
            if let Some(l) = &new_loader {
                obj.insert("loader".into(), Value::String(l.clone()));
            }
        }
        Ok(entry.clone())
    })
}

pub fn copy_instance_impl(store: &ConfigState, instance_id: &str) -> Result<Value, String> {
    let target = instance_id.trim();
    let snap = store.snapshot()?;
    let source = snap
        .get("instances")
        .and_then(Value::as_array)
        .and_then(|list| {
            list.iter()
                .find(|it| it.get("id").and_then(Value::as_str) == Some(target))
                .cloned()
        })
        .ok_or_else(|| format!("Instance '{target}' not found."))?;

    let src_name = source
        .get("name")
        .and_then(Value::as_str)
        .unwrap_or(target);
    let src_ver = source
        .get("mc_version")
        .and_then(Value::as_str)
        .unwrap_or("1.21.4");
    let src_loader = source
        .get("loader")
        .and_then(Value::as_str)
        .unwrap_or("fabric");

    let created = create_instance_impl(store, &format!("{src_name} Copy"), src_ver, src_loader)?;
    let new_id = created
        .get("id")
        .and_then(Value::as_str)
        .unwrap_or("astren-copy");
    let src_dir = store.instances_dir().join(sanitize_instance_id(target));
    let dst_dir = store.instances_dir().join(sanitize_instance_id(new_id));
    if src_dir.is_dir() {
        copy_dir_recursive(&src_dir, &dst_dir)?;
    }
    Ok(created)
}

pub fn delete_instance_impl(store: &ConfigState, instance_id: &str) -> Result<Vec<Value>, String> {
    let target = instance_id.trim();
    let safe_id = sanitize_instance_id(target);
    store.mutate(|cfg| {
        let Some(root) = cfg.as_object_mut() else {
            return Err("Invalid config root object.".into());
        };
        let Some(list) = root.get_mut("instances").and_then(Value::as_array_mut) else {
            return Err("Invalid instances list in config.".into());
        };
        let before = list.len();
        list.retain(|it| it.get("id").and_then(Value::as_str) != Some(target));
        if list.len() == before {
            return Err(format!("Instance '{target}' not found."));
        }
        let next_id = list
            .first()
            .and_then(|it| it.get("id").and_then(Value::as_str))
            .map(ToString::to_string)
            .unwrap_or_else(|| "astren-default".to_string());
        if root.get("selected_instance_id").and_then(Value::as_str) == Some(target) {
            root.insert("selected_instance_id".into(), Value::String(next_id));
        }
        Ok(())
    })?;

    let dir = store.instances_dir().join(safe_id);
    if dir.is_dir() {
        let _ = fs::remove_dir_all(dir);
    }
    list_instances_impl(store)
}

#[tauri::command]
pub fn list_instances(state: tauri::State<'_, ConfigState>) -> Result<Vec<Value>, String> {
    list_instances_impl(&state)
}

#[tauri::command]
pub fn create_instance(
    state: tauri::State<'_, ConfigState>,
    name: String,
    mc_version: String,
    loader: Option<String>,
) -> Result<Value, String> {
    create_instance_impl(&state, &name, &mc_version, loader.as_deref().unwrap_or("fabric"))
}

#[tauri::command]
pub fn select_instance(
    state: tauri::State<'_, ConfigState>,
    instance_id: String,
) -> Result<Value, String> {
    select_instance_impl(&state, &instance_id)
}

#[tauri::command]
pub fn update_instance(
    state: tauri::State<'_, ConfigState>,
    instance_id: String,
    mc_version: Option<String>,
    loader: Option<String>,
) -> Result<Value, String> {
    update_instance_impl(&state, &instance_id, mc_version.as_deref(), loader.as_deref())
}

#[tauri::command]
pub fn copy_instance(
    state: tauri::State<'_, ConfigState>,
    instance_id: String,
) -> Result<Value, String> {
    copy_instance_impl(&state, &instance_id)
}

#[tauri::command]
pub fn delete_instance(
    state: tauri::State<'_, ConfigState>,
    instance_id: String,
) -> Result<Vec<Value>, String> {
    delete_instance_impl(&state, &instance_id)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp_dir(tag: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        std::env::temp_dir().join(format!("astren_inst_{tag}_{nanos}"))
    }

    #[test]
    fn instances_enforce_1_20_plus_and_modded_only() {
        let dir = temp_dir("guard");
        let store = ConfigState::load_at(dir.clone());
        assert!(create_instance_impl(&store, "Old", "1.19.4", "fabric").is_err());
        assert!(create_instance_impl(&store, "Vanilla", "1.21.4", "vanilla").is_err());

        let inst = create_instance_impl(&store, "PvP 1.21", "1.21.4", "fabric").ok();
        assert!(inst.is_some());
        let id = inst
            .as_ref()
            .and_then(|v| v.get("id"))
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string();
        assert!(update_instance_impl(&store, &id, Some("1.21.5"), Some("neoforge")).is_ok());
        assert!(copy_instance_impl(&store, &id).is_ok());
        let list = list_instances_impl(&store).unwrap_or_default();
        assert_eq!(list.len(), 2);
        let after_del = delete_instance_impl(&store, &id).unwrap_or_default();
        assert_eq!(after_del.len(), 1);
        let _ = fs::remove_dir_all(dir);
    }
}
