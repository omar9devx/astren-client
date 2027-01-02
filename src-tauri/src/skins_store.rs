//! Native local/offline skin manager for Astren Client v1.1 (Tauri v2).
//!
//! Stores validated PNG skin files under `<APP_DIR>/skins/` and syncs metadata
//! in `ConfigState` with zero `.unwrap()` or `unsafe`.

use crate::config_store::ConfigState;
use base64::Engine as _;
use base64::engine::general_purpose::STANDARD as BASE64_STD;
use serde_json::{Value, json};
use std::fs;
use std::time::{SystemTime, UNIX_EPOCH};

const PNG_MAGIC: &[u8; 8] = b"\x89PNG\r\n\x1a\n";
const MAX_SKIN_BYTES: usize = 512 * 1024;

fn now_nanos() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0)
}

fn normalize_model(model: &str) -> &'static str {
    if model.trim().eq_ignore_ascii_case("slim") {
        "slim"
    } else {
        "classic"
    }
}

fn sanitize_skin_name(raw: &str) -> String {
    let clean: String = raw
        .trim()
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || matches!(c, ' ' | '-' | '_'))
        .take(36)
        .collect();
    if clean.trim().is_empty() {
        "Astren Skin".to_string()
    } else {
        clean.trim().to_string()
    }
}

pub fn get_skins_state_impl(store: &ConfigState) -> Result<Value, String> {
    let snap = store.snapshot()?;
    let skins = snap
        .get("skins")
        .cloned()
        .unwrap_or_else(|| json!({"items": [], "selected_skin_id": Value::Null, "apply_offline_pack": true}));
    Ok(skins)
}

pub fn import_skin_base64_impl(
    store: &ConfigState,
    name: &str,
    b64_data: &str,
    model: &str,
) -> Result<Value, String> {
    let raw_b64 = b64_data
        .trim()
        .split_once("base64,")
        .map(|(_, rhs)| rhs)
        .unwrap_or(b64_data.trim());
    let bytes = BASE64_STD
        .decode(raw_b64)
        .map_err(|_| "Invalid Base64 skin image data.".to_string())?;

    if bytes.len() < PNG_MAGIC.len() || &bytes[..8] != PNG_MAGIC {
        return Err("Skin file must be a valid PNG image.".into());
    }
    if bytes.len() > MAX_SKIN_BYTES {
        return Err("Skin PNG exceeds the 512 KB limit.".into());
    }

    let skins_dir = store.app_dir().join("skins");
    fs::create_dir_all(&skins_dir).map_err(|e| format!("Failed to prepare skins dir: {e}"))?;

    let skin_id = format!("skin-{}", now_nanos());
    let filename = format!("{skin_id}.png");
    let file_path = skins_dir.join(&filename);
    fs::write(&file_path, &bytes).map_err(|e| format!("Failed to save skin PNG: {e}"))?;

    let clean_name = sanitize_skin_name(name);
    let norm_model = normalize_model(model);
    let entry = json!({
        "id": skin_id,
        "name": clean_name,
        "model": norm_model,
        "filename": filename,
        "path": file_path.to_string_lossy(),
        "size_bytes": bytes.len()
    });

    store.mutate(|cfg| {
        let Some(root) = cfg.as_object_mut() else {
            return Err("Invalid config root object.".into());
        };
        let skins = root
            .entry("skins")
            .or_insert_with(|| json!({"items": [], "selected_skin_id": Value::Null, "apply_offline_pack": true}));
        let Some(skins_obj) = skins.as_object_mut() else {
            return Err("Invalid skins config object.".into());
        };
        let items = skins_obj
            .entry("items")
            .or_insert_with(|| Value::Array(Vec::new()));
        if let Some(arr) = items.as_array_mut() {
            arr.push(entry.clone());
        }
        skins_obj.insert("selected_skin_id".into(), Value::String(skin_id));
        Ok(())
    })?;

    get_skins_state_impl(store)
}

pub fn select_skin_impl(store: &ConfigState, skin_id: &str) -> Result<Value, String> {
    let target = skin_id.trim();
    store.mutate(|cfg| {
        let Some(skins) = cfg.get_mut("skins").and_then(Value::as_object_mut) else {
            return Err("Skins section missing.".into());
        };
        let exists = skins
            .get("items")
            .and_then(Value::as_array)
            .is_some_and(|arr| arr.iter().any(|s| s.get("id").and_then(Value::as_str) == Some(target)));
        if !exists {
            return Err(format!("Skin '{target}' not found."));
        }
        skins.insert("selected_skin_id".into(), Value::String(target.to_string()));
        Ok(())
    })?;
    get_skins_state_impl(store)
}

pub fn set_skin_model_impl(store: &ConfigState, skin_id: &str, model: &str) -> Result<Value, String> {
    let target = skin_id.trim();
    let norm = normalize_model(model);
    store.mutate(|cfg| {
        let Some(items) = cfg
            .pointer_mut("/skins/items")
            .and_then(Value::as_array_mut)
        else {
            return Err("Skins list missing.".into());
        };
        let Some(entry) = items
            .iter_mut()
            .find(|s| s.get("id").and_then(Value::as_str) == Some(target))
        else {
            return Err(format!("Skin '{target}' not found."));
        };
        if let Some(obj) = entry.as_object_mut() {
            obj.insert("model".into(), Value::String(norm.to_string()));
        }
        Ok(())
    })?;
    get_skins_state_impl(store)
}

pub fn delete_skin_impl(store: &ConfigState, skin_id: &str) -> Result<Value, String> {
    let target = skin_id.trim();
    let removed_file = store.mutate(|cfg| {
        let Some(skins) = cfg.get_mut("skins").and_then(Value::as_object_mut) else {
            return Err("Skins section missing.".into());
        };
        let Some(arr) = skins.get_mut("items").and_then(Value::as_array_mut) else {
            return Err("Skins list missing.".into());
        };
        let fname = arr
            .iter()
            .find(|s| s.get("id").and_then(Value::as_str) == Some(target))
            .and_then(|s| s.get("filename"))
            .and_then(Value::as_str)
            .map(ToString::to_string);
        arr.retain(|s| s.get("id").and_then(Value::as_str) != Some(target));
        let next_id = arr
            .first()
            .and_then(|s| s.get("id").and_then(Value::as_str))
            .map(ToString::to_string);
        if skins.get("selected_skin_id").and_then(Value::as_str) == Some(target) {
            skins.insert(
                "selected_skin_id".into(),
                next_id.map(Value::String).unwrap_or(Value::Null),
            );
        }
        Ok(fname)
    })?;

    if let Some(fname) = removed_file {
        if !fname.contains("..") && !fname.contains('/') && !fname.contains('\\') {
            let _ = fs::remove_file(store.app_dir().join("skins").join(fname));
        }
    }
    get_skins_state_impl(store)
}

#[tauri::command]
pub fn get_skins_state(state: tauri::State<'_, ConfigState>) -> Result<Value, String> {
    get_skins_state_impl(&state)
}

#[tauri::command]
pub fn import_skin_base64(
    state: tauri::State<'_, ConfigState>,
    name: String,
    b64_data: String,
    model: Option<String>,
) -> Result<Value, String> {
    import_skin_base64_impl(&state, &name, &b64_data, model.as_deref().unwrap_or("classic"))
}

#[tauri::command]
pub fn select_skin(
    state: tauri::State<'_, ConfigState>,
    skin_id: String,
) -> Result<Value, String> {
    select_skin_impl(&state, &skin_id)
}

#[tauri::command]
pub fn set_skin_model(
    state: tauri::State<'_, ConfigState>,
    skin_id: String,
    model: String,
) -> Result<Value, String> {
    set_skin_model_impl(&state, &skin_id, &model)
}

#[tauri::command]
pub fn delete_skin(
    state: tauri::State<'_, ConfigState>,
    skin_id: String,
) -> Result<Value, String> {
    delete_skin_impl(&state, &skin_id)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    fn temp_dir(tag: &str) -> PathBuf {
        std::env::temp_dir().join(format!("astren_skins_{tag}_{}", now_nanos()))
    }

    #[test]
    fn skin_import_rejects_non_png_and_supports_crud() {
        let dir = temp_dir("crud");
        let store = ConfigState::load_at(dir.clone());
        let bad = BASE64_STD.encode(b"not a png");
        assert!(import_skin_base64_impl(&store, "Bad", &bad, "classic").is_err());

        let mut fake_png = PNG_MAGIC.to_vec();
        fake_png.extend_from_slice(&[0u8; 32]);
        let good = BASE64_STD.encode(&fake_png);
        let st = import_skin_base64_impl(&store, "OmarSkin", &good, "slim").ok();
        assert!(st.is_some());
        let id = st
            .as_ref()
            .and_then(|v| v.get("selected_skin_id"))
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string();
        assert!(!id.is_empty());
        assert!(set_skin_model_impl(&store, &id, "classic").is_ok());
        assert!(select_skin_impl(&store, &id).is_ok());
        let after = delete_skin_impl(&store, &id).ok();
        assert_eq!(
            after
                .as_ref()
                .and_then(|v| v.get("items"))
                .and_then(Value::as_array)
                .map(Vec::len),
            Some(0)
        );
        let _ = fs::remove_dir_all(dir);
    }
}
