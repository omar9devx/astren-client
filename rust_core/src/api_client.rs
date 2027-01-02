//! Native Concurrent Modrinth & Mojang API Client in Rust.

use serde_json::{Value, json};
use sha1::{Digest as Sha1Digest, Sha1};
use sha2::Sha256;
use std::fs::{self, File};
use std::io::{Read, Write};
use std::path::Path;
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

fn build_pooled_agent(timeout_ms: u64, max_idle: usize) -> ureq::Agent {
    ureq::AgentBuilder::new()
        .timeout_connect(Duration::from_millis(timeout_ms.min(8000)))
        .timeout_read(Duration::from_millis(timeout_ms))
        .max_idle_connections(max_idle.max(4))
        .max_idle_connections_per_host(max_idle.max(4))
        .user_agent("AstrenClient/1.1.0 (Rust Native Core)")
        .build()
}

fn http_get_json_with_agent(agent: &ureq::Agent, url: &str) -> Result<Value, String> {
    let resp = agent
        .get(url)
        .call()
        .map_err(|e| format!("HTTP error: {e}"))?;
    let body = resp
        .into_string()
        .map_err(|e| format!("Body read error: {e}"))?;
    serde_json::from_str(&body).map_err(|e| format!("JSON parse error: {e}"))
}

fn http_get_json(url: &str, timeout_ms: u64) -> Result<Value, String> {
    let agent = build_pooled_agent(timeout_ms, 4);
    http_get_json_with_agent(&agent, url)
}

pub fn url_encode_simple(s: &str) -> String {
    let mut out = String::with_capacity(s.len() * 2);
    for b in s.bytes() {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => {
                out.push(b as char);
            }
            b' ' => out.push_str("%20"),
            _ => out.push_str(&format!("%{b:02X}")),
        }
    }
    out
}

pub fn modrinth_search(
    query: &str,
    project_type: &str,
    mc_version: &str,
    loader: &str,
    limit: u32,
    offset: u32,
    sort_by: &str,
) -> Result<Value, String> {
    let mut facet_groups: Vec<String> = Vec::new();
    let ptype = project_type.trim().to_lowercase();
    if !ptype.is_empty() && ptype != "all" {
        facet_groups.push(format!("[\"project_type:{ptype}\"]"));
    }
    let ver = mc_version.trim();
    if !ver.is_empty() && ver != "all" {
        facet_groups.push(format!("[\"versions:{ver}\"]"));
    }
    let ldr = loader.trim().to_lowercase();
    if !ldr.is_empty() && ldr != "all" {
        facet_groups.push(format!("[\"categories:{ldr}\"]"));
    }

    let safe_limit = limit.clamp(1, 50);
    let safe_sort = match sort_by.trim().to_lowercase().as_str() {
        "relevance" | "downloads" | "follows" | "newest" | "updated" => {
            sort_by.trim().to_lowercase()
        }
        _ => "downloads".to_string(),
    };

    let mut url = format!(
        "https://api.modrinth.com/v2/search?query={}&limit={}&offset={}&index={}",
        url_encode_simple(query.trim()),
        safe_limit,
        offset,
        safe_sort
    );
    if !facet_groups.is_empty() {
        let facets = format!("[{}]", facet_groups.join(","));
        url.push_str("&facets=");
        url.push_str(&url_encode_simple(&facets));
    }
    http_get_json(&url, 12000)
}

pub fn modrinth_project_versions(
    project_id: &str,
    mc_version: &str,
    loader: &str,
) -> Result<Value, String> {
    let clean_id = project_id.trim();
    if clean_id.is_empty() {
        return Err("Project ID cannot be empty.".into());
    }
    let mut params: Vec<String> = Vec::new();
    let ver = mc_version.trim();
    if !ver.is_empty() && ver != "all" {
        params.push(format!(
            "game_versions={}",
            url_encode_simple(&format!("[\"{ver}\"]"))
        ));
    }
    let ldr = loader.trim().to_lowercase();
    if !ldr.is_empty() && ldr != "all" {
        params.push(format!(
            "loaders={}",
            url_encode_simple(&format!("[\"{ldr}\"]"))
        ));
    }
    let mut url = format!(
        "https://api.modrinth.com/v2/project/{}/version",
        url_encode_simple(clean_id)
    );
    if !params.is_empty() {
        url.push('?');
        url.push_str(&params.join("&"));
    }
    http_get_json(&url, 12000)
}

fn hex_lower(bytes: &[u8]) -> String {
    let mut s = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        s.push_str(&format!("{b:02x}"));
    }
    s
}

pub fn download_file_verified(
    url: &str,
    dest_path: &Path,
    expected_sha1: Option<&str>,
    expected_sha256: Option<&str>,
) -> Result<u64, String> {
    let trimmed_url = url.trim();
    if !(trimmed_url.starts_with("https://") || trimmed_url.starts_with("http://")) {
        return Err("Download URL must use http:// or https://.".into());
    }
    if let Some(parent) = dest_path.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("Failed to create destination folder: {e}"))?;
    }

    let agent = build_pooled_agent(30000, 4);
    let resp = agent
        .get(trimmed_url)
        .call()
        .map_err(|e| format!("Download request failed: {e}"))?;

    let stamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let tmp_path = dest_path.with_extension(format!("part.{stamp}"));
    let mut out = File::create(&tmp_path).map_err(|e| format!("Failed to create temp file: {e}"))?;

    let mut reader = resp.into_reader();
    let mut buf = [0u8; 32 * 1024];
    let mut total_bytes: u64 = 0;
    let mut sha1_hasher = Sha1::new();
    let mut sha256_hasher = Sha256::new();

    loop {
        let n = reader.read(&mut buf).map_err(|e| {
            let _ = fs::remove_file(&tmp_path);
            format!("Download stream error: {e}")
        })?;
        if n == 0 {
            break;
        }
        let chunk = &buf[..n];
        out.write_all(chunk).map_err(|e| {
            let _ = fs::remove_file(&tmp_path);
            format!("File write error: {e}")
        })?;
        sha1_hasher.update(chunk);
        sha256_hasher.update(chunk);
        total_bytes = total_bytes.saturating_add(n as u64);
    }
    out.flush().map_err(|e| {
        let _ = fs::remove_file(&tmp_path);
        format!("File flush error: {e}")
    })?;
    drop(out);

    if let Some(exp1) = expected_sha1.map(str::trim).filter(|s| !s.is_empty()) {
        let got1 = hex_lower(&sha1_hasher.finalize());
        if !got1.eq_ignore_ascii_case(exp1) {
            let _ = fs::remove_file(&tmp_path);
            return Err(format!("SHA-1 mismatch: expected {exp1}, got {got1}"));
        }
    }
    if let Some(exp256) = expected_sha256.map(str::trim).filter(|s| !s.is_empty()) {
        let got256 = hex_lower(&sha256_hasher.finalize());
        if !got256.eq_ignore_ascii_case(exp256) {
            let _ = fs::remove_file(&tmp_path);
            return Err(format!("SHA-256 mismatch: expected {exp256}, got {got256}"));
        }
    }

    fs::rename(&tmp_path, dest_path).map_err(|e| {
        let _ = fs::remove_file(&tmp_path);
        format!("Failed to finalize downloaded file: {e}")
    })?;
    Ok(total_bytes)
}

pub fn cmd_modrinth_search(args: &[String]) {
    let query = args.first().map(|s| s.as_str()).unwrap_or("");
    let project_type = args.get(1).map(|s| s.as_str()).unwrap_or("mod");
    let limit = args
        .get(2)
        .and_then(|s| s.parse::<u32>().ok())
        .unwrap_or(20)
        .clamp(1, 50);
    match modrinth_search(query, project_type, "", "", limit, 0, "downloads") {
        Ok(val) => println!("{}", json!({ "ok": true, "data": val })),
        Err(e) => println!("{}", json!({ "ok": false, "error": e })),
    }
}

pub fn cmd_modrinth_resolve_batch(args: &[String]) {
    if args.len() < 3 {
        eprintln!("Usage: modrinth-resolve-batch <mc_version> <loader> <slugs_json_array>");
        std::process::exit(1);
    }
    let mc_ver = args[0].clone();
    let loader = args[1].to_lowercase();
    let slugs: Vec<String> = match serde_json::from_str(&args[2]) {
        Ok(v) => v,
        Err(_) => {
            println!("{}", json!({ "ok": false, "resolved": [] }));
            return;
        }
    };

    let workers = slugs.len().clamp(1, 10);
    let queue = Arc::new(Mutex::new(slugs));
    let results: Arc<Mutex<Vec<Value>>> = Arc::new(Mutex::new(Vec::new()));
    let shared_agent = build_pooled_agent(10000, workers * 2);
    let mut handles = Vec::with_capacity(workers);

    for _ in 0..workers {
        let q = Arc::clone(&queue);
        let res = Arc::clone(&results);
        let mv = mc_ver.clone();
        let ld = loader.clone();
        let agent = shared_agent.clone();
        handles.push(thread::spawn(move || loop {
            let slug = {
                let mut guard = match q.lock() {
                    Ok(g) => g,
                    Err(_) => break,
                };
                match guard.pop() {
                    Some(s) => s,
                    None => break,
                }
            };
            let url = format!(
                "https://api.modrinth.com/v2/project/{}/version?game_versions={}&loaders={}",
                url_encode_simple(&slug),
                url_encode_simple(&format!("[\"{mv}\"]")),
                url_encode_simple(&format!("[\"{ld}\"]"))
            );
            if let Ok(Value::Array(versions)) = http_get_json_with_agent(&agent, &url) {
                if let Some(first) = versions.first() {
                    let files = first.get("files").and_then(|f| f.as_array());
                    let primary = files.and_then(|arr| {
                        arr.iter()
                            .find(|f| f.get("primary").and_then(|b| b.as_bool()) == Some(true))
                            .or_else(|| arr.first())
                    });
                    if let Some(pf) = primary {
                        let item = json!({
                            "slug": slug,
                            "version_id": first.get("id").and_then(|v| v.as_str()).unwrap_or(""),
                            "version_number": first.get("version_number").and_then(|v| v.as_str()).unwrap_or(""),
                            "filename": pf.get("filename").and_then(|v| v.as_str()).unwrap_or(""),
                            "url": pf.get("url").and_then(|v| v.as_str()).unwrap_or(""),
                            "sha1": pf.get("hashes").and_then(|h| h.get("sha1")).and_then(|v| v.as_str()).unwrap_or(""),
                            "size": pf.get("size").and_then(|v| v.as_u64()).unwrap_or(0),
                        });
                        if let Ok(mut out) = res.lock() {
                            out.push(item);
                        }
                    }
                }
            }
        }));
    }
    for h in handles {
        let _ = h.join();
    }
    let final_list = results
        .lock()
        .map(|g| g.clone())
        .unwrap_or_default();
    println!(
        "{}",
        json!({ "ok": true, "count": final_list.len(), "resolved": final_list })
    );
}
