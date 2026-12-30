//! Native Rust Horizon Engine + Cross-Platform Windows/Linux FPS Optimizer.
//!
//! Offloads Horizon runtime detection, hardware-tuned wgpu/Rayon/GPU env generation,
//! vanilla-compatible options.txt tuning, official Horizon Mods Registry search,
//! and cross-platform Windows/Linux FPS environment tuning into native Rust.

use serde_json::{json, Value};
use std::collections::HashMap;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};

const HORIZON_MODS_INDEX_URL: &str = "https://horizon-rust.github.io/horizon-mods/index.json";
const HORIZON_TARGET_MC: &str = "26.4.1";

fn binary_names() -> (&'static str, &'static str) {
    if cfg!(windows) {
        ("horizon-client.exe", "horizon-prepare.exe")
    } else {
        ("horizon-client", "horizon-prepare")
    }
}

fn clean_win_verbatim_path(p: &Path) -> String {
    let s = p.to_string_lossy().to_string();
    if cfg!(windows) {
        if let Some(stripped) = s.strip_prefix("\\\\?\\UNC\\") {
            return format!("\\\\{}", stripped);
        }
        if let Some(stripped) = s.strip_prefix("\\\\?\\") {
            return stripped.to_string();
        }
    }
    s
}

fn collect_nested_binaries(dir: &Path, target_name: &str, depth: usize, out: &mut Vec<PathBuf>) {
    if depth == 0 {
        return;
    }
    let Ok(entries) = fs::read_dir(dir) else {
        return;
    };
    let mut subdirs: Vec<PathBuf> = entries
        .filter_map(|e| e.ok().map(|x| x.path()))
        .filter(|p| p.is_dir())
        .collect();
    subdirs.sort();
    subdirs.reverse();
    for sd in subdirs {
        out.push(sd.join(target_name));
        collect_nested_binaries(&sd, target_name, depth - 1, out);
    }
}

fn find_in_path(name: &str) -> Option<PathBuf> {
    let path_var = env::var_os("PATH")?;
    for dir in env::split_paths(&path_var) {
        let cand = dir.join(name);
        if cand.is_file() {
            return Some(cand);
        }
    }
    None
}

pub fn cmd_horizon_detect(args: &[String]) {
    let runtimes_dir = args.first().map(PathBuf::from);
    let (client_name, prepare_name) = binary_names();
    let mut candidates: Vec<PathBuf> = Vec::new();

    if let Some(ref rd) = runtimes_dir {
        let hdir = rd.join("horizon");
        candidates.push(hdir.join("current").join(client_name));
        candidates.push(hdir.join(client_name));
        collect_nested_binaries(&hdir, client_name, 3, &mut candidates);
    }

    if let Some(home) = env::var_os("HOME").or_else(|| env::var_os("USERPROFILE")).map(PathBuf::from) {
        if cfg!(windows) {
            let local = env::var_os("LOCALAPPDATA")
                .map(PathBuf::from)
                .unwrap_or_else(|| home.join("AppData").join("Local"));
            candidates.push(local.join("Horizon").join("releases").join("current").join(client_name));
            candidates.push(local.join("Horizon").join(client_name));
        } else {
            candidates.push(home.join(".local/share/horizon/releases/current").join(client_name));
            candidates.push(home.join(".local/bin").join(client_name));
        }
    }

    if let Some(p) = find_in_path(client_name) {
        candidates.push(p);
    }

    for cand in candidates {
        if cand.is_file() {
            let resolved = fs::canonicalize(&cand).unwrap_or(cand);
            let parent = resolved.parent().unwrap_or_else(|| Path::new(""));
            let prep = {
                let beside = parent.join(prepare_name);
                if beside.is_file() {
                    Some(fs::canonicalize(&beside).unwrap_or(beside))
                } else {
                    find_in_path(prepare_name)
                }
            };
            let ver = parent
                .file_name()
                .and_then(|s| s.to_str())
                .unwrap_or("")
                .to_string();
            let out = json!({
                "installed": true,
                "binary_path": clean_win_verbatim_path(&resolved),
                "prepare_path": prep.map(|p| clean_win_verbatim_path(&p)).unwrap_or_default(),
                "version": ver,
                "engine": "rust"
            });
            println!("{}", out);
            return;
        }
    }

    println!(
        "{}",
        json!({
            "installed": false,
            "binary_path": "",
            "prepare_path": "",
            "version": "",
            "engine": "rust"
        })
    );
}

pub fn cmd_horizon_perf_env(args: &[String]) {
    let os_kind = args
        .first()
        .map(|s| s.as_str())
        .unwrap_or(if cfg!(windows) {
            "windows"
        } else if cfg!(target_os = "macos") {
            "macos"
        } else {
            "linux"
        });
    let cores: usize = args
        .get(1)
        .and_then(|s| s.parse().ok())
        .unwrap_or_else(|| std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4));
    let disable_vsync = args.get(2).map(|s| s != "0" && s != "false").unwrap_or(true);
    let discrete_gpu = args.get(3).map(|s| s != "0" && s != "false").unwrap_or(true);

    let rayon_threads = if cores >= 4 { (cores - 1).max(2) } else { cores.max(1) };
    let mut env_map: HashMap<String, String> = HashMap::new();
    let mut boosts: Vec<String> = vec!["wgpu:high-perf".into(), format!("rayon:{}t", rayon_threads)];

    env_map.insert("WGPU_POWER_PREF".into(), "high".into());
    env_map.insert("RAYON_NUM_THREADS".into(), rayon_threads.to_string());
    env_map.insert("RUST_LOG".into(), "warn".into());

    match os_kind {
        "linux" => {
            env_map.insert("MESA_GLSL_CACHE_DISABLE".into(), "0".into());
            env_map.insert("MESA_SHADER_CACHE_MAX_SIZE".into(), "2G".into());
            env_map.insert("RADV_PERFTEST".into(), "gpl".into());
            env_map.insert("__GL_MaxFramesAllowed".into(), "1".into());
            if discrete_gpu {
                env_map.insert("DRI_PRIME".into(), "1".into());
                env_map.insert("__NV_PRIME_RENDER_OFFLOAD".into(), "1".into());
                env_map.insert("__GLX_VENDOR_LIBRARY_NAME".into(), "nvidia".into());
                env_map.insert("__VK_LAYER_NV_optimus".into(), "NVIDIA_only".into());
                boosts.push("discrete-gpu".into());
            }
            if disable_vsync {
                env_map.insert("vblank_mode".into(), "0".into());
                env_map.insert("__GL_SYNC_TO_VBLANK".into(), "0".into());
                env_map.insert("MESA_VK_WSI_PRESENT_MODE".into(), "immediate".into());
                boosts.push("no-vsync".into());
            }
        }
        "windows" => {
            env_map.insert("WGPU_BACKEND".into(), "vulkan,dx12".into());
            env_map.insert("DXGI_PRESENT_ALLOW_TEARING".into(), "1".into());
            env_map.insert("__GL_MaxFramesAllowed".into(), "1".into());
            if disable_vsync {
                env_map.insert("WGL_SWAP_CONTROL".into(), "0".into());
                env_map.insert("NVIDIA_VSYNC".into(), "0".into());
                env_map.insert("MESA_VK_WSI_PRESENT_MODE".into(), "immediate".into());
                boosts.push("no-vsync".into());
            }
            boosts.push("vulkan/dx12".into());
        }
        "macos" => {
            env_map.insert("WGPU_BACKEND".into(), "metal".into());
            env_map.insert("MTL_HUD_ENABLED".into(), "0".into());
            boosts.push("metal".into());
        }
        _ => {}
    }

    println!(
        "{}",
        json!({
            "env": env_map,
            "boosts": boosts,
            "rayon_threads": rayon_threads,
            "engine": "rust"
        })
    );
}

pub fn cmd_horizon_tune_options(args: &[String]) {
    let Some(game_dir) = args.first() else {
        println!("{}", json!({"ok": false, "error": "missing game_dir"}));
        return;
    };
    let total_ram_mb: usize = args.get(1).and_then(|s| s.parse().ok()).unwrap_or(8192);
    let cpu_cores: usize = args
        .get(2)
        .and_then(|s| s.parse().ok())
        .unwrap_or_else(|| std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4));
    let disable_vsync = args.get(3).map(|s| s != "0" && s != "false").unwrap_or(true);

    let (rd, sim_d, particles, shadows, clouds) = if total_ram_mb <= 4096 || cpu_cores <= 2 {
        ("8", "6", "2", "false", "false")
    } else if total_ram_mb <= 8192 || cpu_cores <= 4 {
        ("12", "8", "1", "false", "fast")
    } else if total_ram_mb <= 16384 {
        ("16", "10", "1", "true", "fast")
    } else {
        ("24", "12", "0", "true", "fancy")
    };

    let desired: [(&str, &str); 9] = [
        ("renderDistance", rd),
        ("simulationDistance", sim_d),
        ("enableVsync", if disable_vsync { "false" } else { "true" }),
        ("maxFps", "260"),
        ("particles", particles),
        ("entityShadows", shadows),
        ("renderClouds", clouds),
        ("mipmapLevels", "4"),
        ("bobView", "false"),
    ];

    let opts_path = Path::new(game_dir).join("options.txt");
    if let Some(parent) = opts_path.parent() {
        let _ = fs::create_dir_all(parent);
    }

    let mut existing: HashMap<String, String> = HashMap::new();
    let mut order: Vec<String> = Vec::new();
    if let Ok(content) = fs::read_to_string(&opts_path) {
        for line in content.lines() {
            if let Some((k, v)) = line.split_once(':') {
                let key = k.trim().to_string();
                if !existing.contains_key(&key) {
                    order.push(key.clone());
                }
                existing.insert(key, v.trim().to_string());
            }
        }
    }

    let mut applied: HashMap<String, String> = HashMap::new();
    for (k, v) in desired {
        let force = k == "enableVsync" || k == "maxFps";
        if force || !existing.contains_key(k) {
            if !existing.contains_key(k) {
                order.push(k.to_string());
            }
            existing.insert(k.to_string(), v.to_string());
            applied.insert(k.to_string(), v.to_string());
        }
    }

    let mut out_buf = String::with_capacity(order.len() * 24);
    for k in &order {
        if let Some(v) = existing.get(k) {
            out_buf.push_str(k);
            out_buf.push(':');
            out_buf.push_str(v);
            out_buf.push('\n');
        }
    }

    let tmp_path = opts_path.with_extension("txt.tmp");
    let ok = fs::write(&tmp_path, &out_buf)
        .and_then(|_| fs::rename(&tmp_path, &opts_path))
        .is_ok();

    println!("{}", json!({"ok": ok, "applied": applied, "engine": "rust"}));
}

pub fn cmd_horizon_search_mods(args: &[String]) {
    let query = args.first().map(|s| s.trim().to_lowercase()).unwrap_or_default();
    let project_type = args.get(1).map(|s| s.trim().to_lowercase()).unwrap_or_else(|| "all".into());
    let category = args.get(2).map(|s| s.trim().to_lowercase()).unwrap_or_else(|| "all".into());
    let sort_by = args.get(3).map(|s| s.trim().to_lowercase()).unwrap_or_else(|| "downloads".into());
    let offset: usize = args.get(4).and_then(|s| s.parse().ok()).unwrap_or(0);
    let limit: usize = args.get(5).and_then(|s| s.parse().ok()).unwrap_or(20).clamp(1, 100);

    let agent = ureq::AgentBuilder::new()
        .timeout(std::time::Duration::from_secs(12))
        .user_agent("AstrenClient/1.0.0 (+https://github.com/omar9devx/astren-client)")
        .build();

    let resp = match agent.get(HORIZON_MODS_INDEX_URL).call() {
        Ok(r) => r,
        Err(e) => {
            println!(
                "{}",
                json!({
                    "source": "horizon",
                    "horizon_registry": true,
                    "items": [],
                    "total": 0,
                    "requires_key": false,
                    "error": format!("Horizon registry unreachable: {}", e),
                    "engine": "rust"
                })
            );
            return;
        }
    };

    let body = match resp.into_string() {
        Ok(s) => s,
        Err(e) => {
            println!(
                "{}",
                json!({
                    "source": "horizon",
                    "horizon_registry": true,
                    "items": [],
                    "total": 0,
                    "requires_key": false,
                    "error": format!("Failed to read Horizon registry response: {}", e),
                    "engine": "rust"
                })
            );
            return;
        }
    };

    let raw_val: Value = match serde_json::from_str(&body) {
        Ok(v) => v,
        Err(e) => {
            println!(
                "{}",
                json!({
                    "source": "horizon",
                    "horizon_registry": true,
                    "items": [],
                    "total": 0,
                    "requires_key": false,
                    "error": format!("Invalid JSON from Horizon registry: {}", e),
                    "engine": "rust"
                })
            );
            return;
        }
    };

    let mut raw_entries: Vec<(String, Value)> = Vec::new();
    if let Some(arr) = raw_val.as_array() {
        for v in arr {
            raw_entries.push((String::new(), v.clone()));
        }
    } else if let Some(obj) = raw_val.as_object() {
        let container = obj
            .get("projects")
            .or_else(|| obj.get("mods"))
            .or_else(|| obj.get("items"))
            .or_else(|| obj.get("packages"));
        if let Some(Value::Array(arr)) = container {
            for v in arr {
                raw_entries.push((String::new(), v.clone()));
            }
        } else if let Some(Value::Object(map)) = container {
            for (k, v) in map {
                raw_entries.push((k.clone(), v.clone()));
            }
        }
    }

    let mut items: Vec<Value> = Vec::new();
    for (fallback_id, entry) in raw_entries {
        let pid = entry
            .get("id")
            .or_else(|| entry.get("slug"))
            .and_then(|v| v.as_str())
            .unwrap_or(&fallback_id)
            .trim()
            .to_string();
        if pid.is_empty() {
            continue;
        }
        let title = entry
            .get("name")
            .or_else(|| entry.get("title"))
            .and_then(|v| v.as_str())
            .unwrap_or(&pid)
            .trim()
            .to_string();
        let desc = entry
            .get("summary")
            .or_else(|| entry.get("description"))
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .trim()
            .to_string();
        let raw_kind = entry
            .get("kind")
            .or_else(|| entry.get("type"))
            .and_then(|v| v.as_str())
            .unwrap_or("mod")
            .to_lowercase();
        let kind = match raw_kind.as_str() {
            "resource_pack" | "resource-pack" => "resourcepack",
            "shader_pack" | "shader-pack" | "hshader" => "shader",
            "modpack" | "hpack" => "modpack",
            _ => "mod",
        };

        let latest = entry
            .get("versions")
            .and_then(|v| v.as_array())
            .and_then(|a| a.first());
        let dl_url = latest
            .and_then(|l| l.get("url").or_else(|| l.get("download_url")).and_then(|v| v.as_str()))
            .or_else(|| entry.get("download_url").or_else(|| entry.get("url")).and_then(|v| v.as_str()))
            .unwrap_or("")
            .to_string();
        let filename = latest
            .and_then(|l| l.get("filename").or_else(|| l.get("file")).and_then(|v| v.as_str()))
            .or_else(|| entry.get("filename").and_then(|v| v.as_str()))
            .map(|s| s.to_string())
            .unwrap_or_else(|| {
                dl_url
                    .rsplit('/')
                    .next()
                    .filter(|s| !s.is_empty())
                    .map(|s| s.to_string())
                    .unwrap_or_else(|| format!("{}.hmod", pid))
            });
        let sha256 = latest
            .and_then(|l| l.get("sha256").and_then(|v| v.as_str()))
            .or_else(|| entry.get("sha256").and_then(|v| v.as_str()))
            .unwrap_or("")
            .to_string();
        let ver = latest
            .and_then(|l| l.get("version").and_then(|v| v.as_str()))
            .or_else(|| entry.get("version").and_then(|v| v.as_str()))
            .unwrap_or("latest")
            .to_string();
        let downloads = entry.get("downloads").and_then(|v| v.as_u64()).unwrap_or(0);
        let official = entry.get("official").and_then(|v| v.as_bool()).unwrap_or(false);
        let author = entry
            .get("author")
            .and_then(|v| v.as_str())
            .unwrap_or("Horizon Community")
            .to_string();
        let tags: Vec<String> = entry
            .get("tags")
            .or_else(|| entry.get("categories"))
            .and_then(|v| v.as_array())
            .map(|a| a.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).take(6).collect())
            .unwrap_or_default();

        if !query.is_empty() {
            let hay = format!(
                "{} {} {} {} {}",
                title.to_lowercase(),
                desc.to_lowercase(),
                pid.to_lowercase(),
                author.to_lowercase(),
                tags.join(" ").to_lowercase()
            );
            if !hay.contains(&query) {
                continue;
            }
        }
        if !project_type.is_empty() && project_type != "all" && kind != project_type {
            continue;
        }
        if !category.is_empty() && category != "all" && !tags.iter().any(|t| t.to_lowercase().contains(&category)) {
            continue;
        }

        items.push(json!({
            "source": "horizon",
            "project_id": pid,
            "slug": pid,
            "title": title,
            "description": desc,
            "author": author,
            "icon_url": entry.get("icon_url").or_else(|| entry.get("icon")).and_then(|v| v.as_str()).unwrap_or(""),
            "downloads": downloads,
            "project_type": kind,
            "categories": tags,
            "loaders": ["horizon"],
            "versions": [HORIZON_TARGET_MC],
            "latest_version": ver,
            "download_url": dl_url,
            "filename": filename,
            "sha256": sha256,
            "official": official,
            "page_url": format!("https://playhorizon.dev/mods/{}", pid)
        }));
    }

    if sort_by == "name" {
        items.sort_by(|a, b| {
            let ta = a["title"].as_str().unwrap_or("").to_lowercase();
            let tb = b["title"].as_str().unwrap_or("").to_lowercase();
            ta.cmp(&tb)
        });
    } else {
        items.sort_by(|a, b| {
            let oa = a["official"].as_bool().unwrap_or(false);
            let ob = b["official"].as_bool().unwrap_or(false);
            let da = a["downloads"].as_u64().unwrap_or(0);
            let db = b["downloads"].as_u64().unwrap_or(0);
            ob.cmp(&oa).then_with(|| db.cmp(&da))
        });
    }

    let total = items.len();
    let page: Vec<Value> = items.into_iter().skip(offset).take(limit).collect();

    println!(
        "{}",
        json!({
            "source": "horizon",
            "horizon_registry": true,
            "registry_url": "https://playhorizon.dev/mods",
            "items": page,
            "total": total,
            "requires_key": false,
            "error": "",
            "engine": "rust"
        })
    );
}
