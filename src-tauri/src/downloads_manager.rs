//! Native Modrinth search, version resolver, and concurrent download manager for Astren Client v1.1.
//!
//! Uses `astren_core::api_client` in-process with SHA-1/SHA-256 verification and atomic writes.

use crate::config_store::ConfigState;
use crate::instances_store::active_instance_dir;
use astren_core::api_client::{
    download_file_verified, modrinth_project_versions, modrinth_search,
};
use serde_json::{Value, json};
use std::collections::HashMap;
use std::sync::{Arc, Mutex};
use std::time::{SystemTime, UNIX_EPOCH};

#[derive(Clone)]
struct DownloadTask {
    id: String,
    title: String,
    filename: String,
    status: String,
    bytes: u64,
    error: Option<String>,
    created_at: u64,
}

#[derive(Default)]
struct DownloadInner {
    workers: u64,
    tasks: HashMap<String, DownloadTask>,
}

#[derive(Clone)]
pub struct DownloadState {
    inner: Arc<Mutex<DownloadInner>>,
}

impl Default for DownloadState {
    fn default() -> Self {
        Self::new()
    }
}

fn now_secs() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

fn sanitize_jar_filename(raw: &str) -> Result<String, String> {
    let clean = raw.trim();
    if clean.is_empty()
        || clean.contains("..")
        || clean.contains('/')
        || clean.contains('\\')
        || clean.contains('\0')
    {
        return Err("Invalid download filename.".into());
    }
    if !clean.ends_with(".jar") {
        return Err("Downloaded mod file must end with '.jar'.".into());
    }
    Ok(clean.to_string())
}

impl DownloadState {
    pub fn new() -> Self {
        Self {
            inner: Arc::new(Mutex::new(DownloadInner {
                workers: 12,
                tasks: HashMap::new(),
            })),
        }
    }

    pub fn snapshot_state(&self) -> Value {
        let Ok(guard) = self.inner.lock() else {
            return json!({"workers": 12, "tasks": [], "active_count": 0});
        };
        let mut items: Vec<Value> = guard
            .tasks
            .values()
            .map(|t| {
                json!({
                    "id": t.id,
                    "title": t.title,
                    "filename": t.filename,
                    "status": t.status,
                    "bytes": t.bytes,
                    "error": t.error,
                    "created_at": t.created_at
                })
            })
            .collect();
        items.sort_by(|a, b| {
            let ta = a.get("created_at").and_then(Value::as_u64).unwrap_or(0);
            let tb = b.get("created_at").and_then(Value::as_u64).unwrap_or(0);
            tb.cmp(&ta)
        });
        let active = guard
            .tasks
            .values()
            .filter(|t| t.status == "downloading")
            .count();
        json!({
            "workers": guard.workers,
            "active_count": active,
            "tasks": items
        })
    }

    pub fn set_workers(&self, workers: u64) -> Value {
        let clamped = workers.clamp(2, 16);
        if let Ok(mut guard) = self.inner.lock() {
            guard.workers = clamped;
        }
        self.snapshot_state()
    }

    pub fn cancel_task(&self, task_id: &str) -> Value {
        if let Ok(mut guard) = self.inner.lock() {
            if let Some(task) = guard.tasks.get_mut(task_id.trim()) {
                if task.status == "downloading" {
                    task.status = "cancelled".into();
                }
            }
        }
        self.snapshot_state()
    }

    pub fn cancel_all(&self) -> Value {
        if let Ok(mut guard) = self.inner.lock() {
            for task in guard.tasks.values_mut() {
                if task.status == "downloading" {
                    task.status = "cancelled".into();
                }
            }
        }
        self.snapshot_state()
    }

    pub fn clear_finished(&self) -> Value {
        if let Ok(mut guard) = self.inner.lock() {
            guard.tasks.retain(|_, t| t.status == "downloading");
        }
        self.snapshot_state()
    }
}

#[tauri::command]
pub fn search_modpacks(
    query: Option<String>,
    mc_version: Option<String>,
    loader: Option<String>,
    offset: Option<u32>,
    project_type: Option<String>,
    sort_by: Option<String>,
    limit: Option<u32>,
) -> Result<Value, String> {
    let data = modrinth_search(
        query.as_deref().unwrap_or(""),
        project_type.as_deref().unwrap_or("mod"),
        mc_version.as_deref().unwrap_or(""),
        loader.as_deref().unwrap_or("all"),
        limit.unwrap_or(20),
        offset.unwrap_or(0),
        sort_by.as_deref().unwrap_or("downloads"),
    )?;
    Ok(json!({
        "ok": true,
        "source": "modrinth",
        "data": data
    }))
}

#[tauri::command]
pub fn get_modpack_versions(
    project_id: String,
    mc_version: Option<String>,
    loader: Option<String>,
) -> Result<Value, String> {
    let versions = modrinth_project_versions(
        &project_id,
        mc_version.as_deref().unwrap_or(""),
        loader.as_deref().unwrap_or("all"),
    )?;
    Ok(json!({
        "ok": true,
        "project_id": project_id,
        "versions": versions
    }))
}

#[tauri::command]
pub fn install_mod_from_url(
    config: tauri::State<'_, ConfigState>,
    downloads: tauri::State<'_, DownloadState>,
    title: String,
    download_url: String,
    filename: String,
    expected_sha1: Option<String>,
    expected_sha256: Option<String>,
) -> Result<Value, String> {
    let safe_name = sanitize_jar_filename(&filename)?;
    let mods_dir = active_instance_dir(&config)?.join("mods");
    let dest = mods_dir.join(&safe_name);
    let task_id = format!("dl-{}", now_secs());

    if let Ok(mut guard) = downloads.inner.lock() {
        guard.tasks.insert(
            task_id.clone(),
            DownloadTask {
                id: task_id.clone(),
                title: title.clone(),
                filename: safe_name.clone(),
                status: "downloading".into(),
                bytes: 0,
                error: None,
                created_at: now_secs(),
            },
        );
    }

    match download_file_verified(
        &download_url,
        &dest,
        expected_sha1.as_deref(),
        expected_sha256.as_deref(),
    ) {
        Ok(bytes) => {
            if let Ok(mut guard) = downloads.inner.lock() {
                if let Some(t) = guard.tasks.get_mut(&task_id) {
                    t.status = "completed".into();
                    t.bytes = bytes;
                }
            }
            Ok(json!({
                "ok": true,
                "task_id": task_id,
                "filename": safe_name,
                "bytes": bytes,
                "path": dest.to_string_lossy()
            }))
        }
        Err(err) => {
            if let Ok(mut guard) = downloads.inner.lock() {
                if let Some(t) = guard.tasks.get_mut(&task_id) {
                    t.status = "failed".into();
                    t.error = Some(err.clone());
                }
            }
            Err(err)
        }
    }
}

#[tauri::command]
pub fn get_downloads_state(downloads: tauri::State<'_, DownloadState>) -> Value {
    downloads.snapshot_state()
}

#[tauri::command]
pub fn cancel_download(downloads: tauri::State<'_, DownloadState>, task_id: String) -> Value {
    downloads.cancel_task(&task_id)
}

#[tauri::command]
pub fn cancel_all_downloads(downloads: tauri::State<'_, DownloadState>) -> Value {
    downloads.cancel_all()
}

#[tauri::command]
pub fn clear_finished_downloads(downloads: tauri::State<'_, DownloadState>) -> Value {
    downloads.clear_finished()
}

#[tauri::command]
pub fn set_parallel_downloads(
    config: tauri::State<'_, ConfigState>,
    downloads: tauri::State<'_, DownloadState>,
    workers: u64,
) -> Result<Value, String> {
    let clamped = workers.clamp(2, 16);
    let _ = config.set_dotted("optimization.parallel_downloads", json!(clamped))?;
    Ok(downloads.set_workers(clamped))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn download_filename_blocks_traversal_and_non_jar() {
        assert!(sanitize_jar_filename("../bad.jar").is_err());
        assert!(sanitize_jar_filename("dir/mod.jar").is_err());
        assert!(sanitize_jar_filename("script.exe").is_err());
        assert!(sanitize_jar_filename("fabric-api-0.110.jar").is_ok());
    }

    #[test]
    fn download_state_clamps_workers_and_clears() {
        let st = DownloadState::new();
        let updated = st.set_workers(99);
        assert_eq!(updated.get("workers").and_then(Value::as_u64), Some(16));
        let cleared = st.clear_finished();
        assert_eq!(cleared.get("active_count").and_then(Value::as_u64), Some(0));
    }
}
