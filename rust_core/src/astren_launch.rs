//! AstrenLaunch — Native Rust 1.20+ Modded-Only Minecraft Launch & Install Engine (Phase 1).
//!
//! Designed as a zero-legacy, high-throughput replacement for `minecraft-launcher-lib`:
//! - Strictly supports Minecraft **1.20+** (1.20.x, 1.21.x, 26.x+, and 23w12a+ snapshots).
//! - Strictly **Modded-Only** (NO Vanilla launch/install target — AstrenClient requires a mod loader).
//! - Phase 1 native installers: **Fabric** & **Quilt** (parallel HTTP keep-alive + parallel SHA-1 + multi-mirror failover).
//! - Phase 2 roadmap: NeoForge / Forge `install_profile.json` processors & Microsoft OAuth2.
//!
//! Commands exposed via `astren-core`:
//! - `astren-launch-info`
//! - `astren-launch-plan <mc_version> <loader> [mc_dir]`
//! - `astren-launch-install <mc_version> <loader> <mc_dir> [workers]`
//! - `astren-launch-verify <mc_dir> <version_id>`
//! - `astren-launch-cmd <json_or_--stdin>`

use serde_json::{json, Value};
use sha1::{Digest, Sha1};
use std::collections::{HashMap, HashSet};
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::process::Command;
use std::time::{Duration, Instant};

const MANIFEST_MIRRORS: &[&str] = &[
    "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json",
    "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json",
    "https://bmclapi2.bangbang93.com/mc/game/version_manifest_v2.json",
];

const FABRIC_META_BASE: &str = "https://meta.fabricmc.net/v2";
const QUILT_META_BASE: &str = "https://meta.quiltmc.org/v3";
const NEOFORGE_VERSIONS_URL: &str = "https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge";
const NEOFORGE_LEGACY_1201_URL: &str = "https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/forge";
const NEOFORGE_MAVEN_BASE: &str = "https://maven.neoforged.net/releases";
const FORGE_PROMOS_URL: &str = "https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json";
const FORGE_MAVEN_BASE: &str = "https://maven.minecraftforge.net";
const ASSET_MIRRORS: &[&str] = &[
    "https://resources.download.minecraft.net",
    "https://bmclapi2.bangbang93.com/assets",
];

/// Strictly allow only Minecraft 1.20.0+ (1.20.x, 1.21.x, 26.x+, and 23w12a+ snapshots).
pub fn is_supported_mc_1_20_plus(mc_version: &str) -> bool {
    let v = mc_version.trim();
    if v.is_empty() {
        return false;
    }
    let parts: Vec<&str> = v.split('.').collect();
    if parts.len() >= 2 {
        if let (Ok(major), Ok(minor)) = (parts[0].parse::<u32>(), parts[1].parse::<u32>()) {
            return major >= 26 || (major == 1 && minor >= 20);
        }
    }
    // Snapshot format: YYwWWa (e.g. 23w12a, 24w14a, 26w01a)
    if v.len() >= 5 {
        let bytes = v.as_bytes();
        if bytes[2] == b'w' {
            if let (Ok(yr), Ok(wk)) = (v[0..2].parse::<u32>(), v[3..5].parse::<u32>()) {
                return yr > 23 || (yr == 23 && wk >= 12);
            }
        }
    }
    false
}

/// Strictly reject Vanilla — AstrenClient is a modded-only client.
pub fn validate_modded_loader(loader: &str) -> Result<String, String> {
    let clean = loader.trim().to_lowercase();
    match clean.as_str() {
        "" | "vanilla" => Err(
            "AstrenLaunch does not support Vanilla. AstrenClient is modded-only; choose Fabric, Quilt, NeoForge, or Forge.".to_string(),
        ),
        "fabric" | "quilt" | "neoforge" | "forge" => Ok(clean),
        other => Err(format!(
            "Unsupported mod loader '{}'. Supported loaders: fabric, quilt, neoforge, forge.",
            other
        )),
    }
}

pub fn recommended_java_major(mc_version: &str) -> u32 {
    let v = mc_version.trim();
    let parts: Vec<&str> = v.split('.').collect();
    if parts.len() >= 2 {
        if let (Ok(major), Ok(minor)) = (parts[0].parse::<u32>(), parts[1].parse::<u32>()) {
            let patch = parts.get(2).and_then(|p| p.parse::<u32>().ok()).unwrap_or(0);
            if major >= 26 || (major == 1 && (minor >= 21 || (minor == 20 && patch >= 5))) {
                return 21;
            }
            return 17;
        }
    }
    21
}

fn current_os_name() -> &'static str {
    if cfg!(windows) {
        "windows"
    } else if cfg!(target_os = "macos") {
        "osx"
    } else {
        "linux"
    }
}

fn current_arch_name() -> &'static str {
    if cfg!(target_arch = "aarch64") {
        "arm64"
    } else if cfg!(target_arch = "x86") {
        "x86"
    } else {
        "x64"
    }
}

fn clean_win_path(p: &Path) -> String {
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

fn rule_matches(rule: &Value, features: &HashMap<String, bool>) -> bool {
    if let Some(os_obj) = rule.get("os").and_then(|v| v.as_object()) {
        if let Some(name) = os_obj.get("name").and_then(|v| v.as_str()) {
            if name != current_os_name() {
                return false;
            }
        }
        if let Some(arch) = os_obj.get("arch").and_then(|v| v.as_str()) {
            let cur = current_arch_name();
            let ok = match arch {
                "x86" => cur == "x86",
                "x86_64" | "x64" | "amd64" => cur == "x64",
                "arm64" | "aarch64" => cur == "arm64",
                _ => true,
            };
            if !ok {
                return false;
            }
        }
    }
    if let Some(feats) = rule.get("features").and_then(|v| v.as_object()) {
        for (k, v) in feats {
            let expected = v.as_bool().unwrap_or(false);
            let actual = features.get(k).copied().unwrap_or(false);
            if actual != expected {
                return false;
            }
        }
    }
    true
}

fn rules_allow(rules_opt: Option<&Value>, features: &HashMap<String, bool>) -> bool {
    let Some(rules) = rules_opt.and_then(|v| v.as_array()) else {
        return true;
    };
    if rules.is_empty() {
        return true;
    }
    let mut allowed = false;
    for rule in rules {
        if rule_matches(rule, features) {
            let action = rule.get("action").and_then(|v| v.as_str()).unwrap_or("allow");
            allowed = action == "allow";
        }
    }
    allowed
}

pub fn maven_coord_to_relpath(coord: &str) -> Option<String> {
    let mut parts = coord.split(':');
    let group = parts.next()?.replace('.', "/");
    let artifact = parts.next()?;
    let version_raw = parts.next()?;
    let (version, ext_from_ver) = match version_raw.split_once('@') {
        Some((v, e)) => (v, Some(e)),
        None => (version_raw, None),
    };
    let (classifier, ext) = match parts.next() {
        Some(c_raw) => match c_raw.split_once('@') {
            Some((c, e)) => (Some(c), e),
            None => (Some(c_raw), ext_from_ver.unwrap_or("jar")),
        },
        None => (None, ext_from_ver.unwrap_or("jar")),
    };
    let filename = match classifier {
        Some(c) if !c.is_empty() => format!("{}-{}-{}.{}", artifact, version, c, ext),
        _ => format!("{}-{}.{}", artifact, version, ext),
    };
    Some(format!("{}/{}/{}/{}", group, artifact, version, filename))
}

fn make_http_agent() -> ureq::Agent {
    ureq::AgentBuilder::new()
        .timeout_connect(Duration::from_secs(10))
        .timeout_read(Duration::from_secs(30))
        .user_agent("AstrenLaunch/1.0 (AstrenClient Rust Engine)")
        .build()
}

fn fetch_json_mirrors(agent: &ureq::Agent, urls: &[String]) -> Result<Value, String> {
    let mut last_err = String::from("No URLs provided");
    for url in urls {
        for attempt in 0..2 {
            match agent.get(url).call() {
                Ok(resp) => {
                    let mut body = String::new();
                    if resp.into_reader().read_to_string(&mut body).is_ok() {
                        match serde_json::from_str::<Value>(&body) {
                            Ok(val) => return Ok(val),
                            Err(e) => last_err = format!("JSON parse error from {}: {}", url, e),
                        }
                    }
                }
                Err(e) => {
                    last_err = format!("HTTP error from {}: {}", url, e);
                }
            }
            if attempt == 0 {
                thread::sleep(Duration::from_millis(180));
            }
        }
    }
    Err(last_err)
}

fn file_sha1_hex(path: &Path) -> Option<String> {
    let mut f = File::open(path).ok()?;
    let mut hasher = Sha1::new();
    let mut buf = [0u8; 65536];
    loop {
        let n = f.read(&mut buf).ok()?;
        if n == 0 {
            break;
        }
        hasher.update(&buf[..n]);
    }
    let digest = hasher.finalize();
    let mut hex = String::with_capacity(40);
    for b in digest {
        hex.push_str(&format!("{:02x}", b));
    }
    Some(hex)
}

fn auto_worker_count(requested: usize) -> usize {
    if requested > 0 {
        return requested.clamp(2, 32);
    }
    let cores = thread::available_parallelism().map(|n| n.get()).unwrap_or(8);
    (cores * 2).clamp(8, 32)
}

fn is_file_valid(path: &Path, expected_sha1: Option<&str>, expected_size: Option<u64>) -> bool {
    is_file_valid_mode(path, expected_sha1, expected_size, false)
}

/// Fast-stat mode trusts exact size match for immutable content-addressed Mojang asset objects
/// (`assets/objects/<2-hex>/<sha1>`), cutting warm asset scans from seconds to ~10ms.
fn is_file_valid_mode(
    path: &Path,
    expected_sha1: Option<&str>,
    expected_size: Option<u64>,
    fast_stat_assets: bool,
) -> bool {
    let Ok(meta) = fs::metadata(path) else {
        return false;
    };
    if !meta.is_file() || meta.len() == 0 {
        return false;
    }
    if let Some(sz) = expected_size {
        if sz > 0 && meta.len() != sz {
            return false;
        }
        if fast_stat_assets && sz > 0 && meta.len() == sz {
            return true;
        }
    }
    if let Some(sha) = expected_sha1 {
        if sha.len() == 40 {
            if let Some(actual) = file_sha1_hex(path) {
                return actual.eq_ignore_ascii_case(sha);
            }
            return false;
        }
    }
    true
}

#[derive(Clone)]
struct FetchTask {
    dest: PathBuf,
    urls: Vec<String>,
    sha1: Option<String>,
    size: Option<u64>,
}

/// Shared adaptive mirror circuit-breaker: tracks per-host consecutive failures & cooldowns
/// so a slow/down CDN never causes thousands of repeated timeouts across parallel workers.
struct MirrorHealth {
    hosts: Mutex<HashMap<String, (u32, Option<Instant>)>>,
}

impl MirrorHealth {
    fn new() -> Self {
        Self {
            hosts: Mutex::new(HashMap::new()),
        }
    }

    fn host_of(url: &str) -> String {
        let rest = url
            .strip_prefix("https://")
            .or_else(|| url.strip_prefix("http://"))
            .unwrap_or(url);
        rest.split('/').next().unwrap_or(rest).to_lowercase()
    }

    fn is_cooled_down(&self, url: &str) -> bool {
        let host = Self::host_of(url);
        if let Ok(map) = self.hosts.lock() {
            if let Some((fails, until)) = map.get(&host) {
                if *fails >= 3 {
                    if let Some(t) = until {
                        if Instant::now() < *t {
                            return true;
                        }
                    }
                }
            }
        }
        false
    }

    fn record_success(&self, url: &str) {
        let host = Self::host_of(url);
        if let Ok(mut map) = self.hosts.lock() {
            map.insert(host, (0, None));
        }
    }

    fn record_failure(&self, url: &str) {
        let host = Self::host_of(url);
        if let Ok(mut map) = self.hosts.lock() {
            let entry = map.entry(host).or_insert((0, None));
            entry.0 = entry.0.saturating_add(1);
            if entry.0 >= 3 {
                entry.1 = Some(Instant::now() + Duration::from_secs(30));
            }
        }
    }

    fn order_urls(&self, urls: &[String]) -> Vec<String> {
        let mut healthy: Vec<String> = Vec::with_capacity(urls.len());
        let mut cooled: Vec<String> = Vec::new();
        for u in urls {
            if self.is_cooled_down(u) {
                cooled.push(u.clone());
            } else {
                healthy.push(u.clone());
            }
        }
        healthy.extend(cooled);
        healthy
    }
}

fn emit_progress(stage: &str, current: usize, total: usize) {
    let ev = json!({
        "type": "progress",
        "stage": stage,
        "current": current,
        "total": total
    });
    let _ = writeln!(io::stderr(), "{}", ev);
}

fn temp_part_path(dest: &Path) -> PathBuf {
    let mut os = dest.as_os_str().to_os_string();
    os.push(".astren.part");
    PathBuf::from(os)
}

fn download_one_task(agent: &ureq::Agent, task: &FetchTask) -> Result<bool, String> {
    let health = MirrorHealth::new();
    download_one_task_turbo(agent, task, &health, false).map(|(dl, _)| dl)
}

fn download_one_task_turbo(
    agent: &ureq::Agent,
    task: &FetchTask,
    health: &MirrorHealth,
    fast_stat_assets: bool,
) -> Result<(bool, u64), String> {
    if is_file_valid_mode(&task.dest, task.sha1.as_deref(), task.size, fast_stat_assets) {
        return Ok((false, 0)); // already valid, skipped
    }
    if let Some(parent) = task.dest.parent() {
        fs::create_dir_all(parent)
            .map_err(|e| format!("Failed creating dir {}: {}", parent.display(), e))?;
    }
    let part_path = temp_part_path(&task.dest);
    let mut last_err = String::from("No download mirrors available");
    let ordered_urls = health.order_urls(&task.urls);

    for url in &ordered_urls {
        let max_attempts = if health.is_cooled_down(url) { 1 } else { 3 };
        for attempt in 0..max_attempts {
            match agent.get(url).call() {
                Ok(resp) => {
                    let mut reader = resp.into_reader();
                    let mut hasher = Sha1::new();
                    let mut out = match File::create(&part_path) {
                        Ok(f) => f,
                        Err(e) => {
                            last_err = format!("Create {}: {}", part_path.display(), e);
                            break;
                        }
                    };
                    // 256 KB streaming buffer reduces syscall overhead on fast NVMe & fiber links
                    let mut buf = vec![0u8; 262144];
                    let mut io_ok = true;
                    let mut bytes_written: u64 = 0;
                    loop {
                        match reader.read(&mut buf) {
                            Ok(0) => break,
                            Ok(n) => {
                                hasher.update(&buf[..n]);
                                if let Err(e) = out.write_all(&buf[..n]) {
                                    last_err = format!("Write {}: {}", part_path.display(), e);
                                    io_ok = false;
                                    break;
                                }
                                bytes_written = bytes_written.saturating_add(n as u64);
                            }
                            Err(e) => {
                                last_err = format!("Stream {}: {}", url, e);
                                io_ok = false;
                                break;
                            }
                        }
                    }
                    let _ = out.flush();
                    drop(out);

                    if io_ok {
                        let mut sha_ok = true;
                        if let Some(expected) = task.sha1.as_deref() {
                            if expected.len() == 40 {
                                let digest = hasher.finalize();
                                let mut hex = String::with_capacity(40);
                                for b in digest {
                                    hex.push_str(&format!("{:02x}", b));
                                }
                                if !hex.eq_ignore_ascii_case(expected) {
                                    sha_ok = false;
                                    last_err = format!(
                                        "SHA-1 mismatch for {} (expected {}, got {})",
                                        task.dest.display(),
                                        expected,
                                        hex
                                    );
                                }
                            }
                        }
                        if sha_ok {
                            if task.dest.exists() {
                                let _ = fs::remove_file(&task.dest);
                            }
                            if let Err(e) = fs::rename(&part_path, &task.dest) {
                                last_err = format!("Rename {}: {}", task.dest.display(), e);
                            } else {
                                health.record_success(url);
                                return Ok((true, bytes_written));
                            }
                        }
                    }
                    let _ = fs::remove_file(&part_path);
                    health.record_failure(url);
                }
                Err(e) => {
                    last_err = format!("GET {}: {}", url, e);
                    health.record_failure(url);
                }
            }
            thread::sleep(Duration::from_millis(100 * (attempt + 1) as u64));
        }
    }
    let _ = fs::remove_file(&part_path);
    Err(last_err)
}

fn run_parallel_downloads(
    tasks: Vec<FetchTask>,
    workers: usize,
    stage: &str,
) -> Result<(usize, usize), String> {
    let fast_stat = stage.contains("assets");
    run_parallel_downloads_turbo(tasks, workers, stage, fast_stat).map(|(dl, sk, _)| (dl, sk))
}

fn run_parallel_downloads_turbo(
    mut tasks: Vec<FetchTask>,
    workers: usize,
    stage: &str,
    fast_stat_assets: bool,
) -> Result<(usize, usize, u64), String> {
    let total = tasks.len();
    if total == 0 {
        return Ok((0, 0, 0));
    }
    // Longest-Processing-Time-First (LPT): sort ascending so Vec::pop() dispatches largest files first
    tasks.sort_by_key(|t| t.size.unwrap_or(0));

    let num_workers = auto_worker_count(workers).min(total);
    let queue = Arc::new(Mutex::new(tasks));
    let health = Arc::new(MirrorHealth::new());
    let completed = Arc::new(AtomicUsize::new(0));
    let downloaded = Arc::new(AtomicUsize::new(0));
    let skipped = Arc::new(AtomicUsize::new(0));
    let total_bytes = Arc::new(AtomicU64::new(0));
    let first_err: Arc<Mutex<Option<String>>> = Arc::new(Mutex::new(None));

    emit_progress(stage, 0, total);

    thread::scope(|scope| {
        for _ in 0..num_workers {
            let q = Arc::clone(&queue);
            let h = Arc::clone(&health);
            let comp = Arc::clone(&completed);
            let dl = Arc::clone(&downloaded);
            let sk = Arc::clone(&skipped);
            let tb = Arc::clone(&total_bytes);
            let err_slot = Arc::clone(&first_err);
            let stage_str = stage.to_string();

            scope.spawn(move || {
                let agent = make_http_agent();
                loop {
                    if err_slot.lock().ok().and_then(|g| g.clone()).is_some() {
                        break;
                    }
                    let next_task = {
                        let mut guard = match q.lock() {
                            Ok(g) => g,
                            Err(_) => break,
                        };
                        guard.pop()
                    };
                    let Some(task) = next_task else {
                        break;
                    };
                    match download_one_task_turbo(&agent, &task, &h, fast_stat_assets) {
                        Ok((true, bytes)) => {
                            dl.fetch_add(1, Ordering::Relaxed);
                            tb.fetch_add(bytes, Ordering::Relaxed);
                        }
                        Ok((false, _)) => {
                            sk.fetch_add(1, Ordering::Relaxed);
                        }
                        Err(e) => {
                            if let Ok(mut g) = err_slot.lock() {
                                if g.is_none() {
                                    *g = Some(e);
                                }
                            }
                            break;
                        }
                    }
                    let done = comp.fetch_add(1, Ordering::Relaxed) + 1;
                    if done == total || done % 20 == 0 {
                        emit_progress(&stage_str, done, total);
                    }
                }
            });
        }
    });

    if let Some(err) = first_err.lock().ok().and_then(|g| g.clone()) {
        return Err(err);
    }
    Ok((
        downloaded.load(Ordering::Relaxed),
        skipped.load(Ordering::Relaxed),
        total_bytes.load(Ordering::Relaxed),
    ))
}

fn resolve_mojang_version_json(agent: &ureq::Agent, mc_version: &str) -> Result<Value, String> {
    let manifest_urls: Vec<String> = MANIFEST_MIRRORS.iter().map(|s| s.to_string()).collect();
    let manifest = fetch_json_mirrors(agent, &manifest_urls)?;
    let versions = manifest
        .get("versions")
        .and_then(|v| v.as_array())
        .ok_or_else(|| "Malformed Mojang version_manifest_v2.json".to_string())?;

    let mut ver_url: Option<String> = None;
    for item in versions {
        if item.get("id").and_then(|v| v.as_str()) == Some(mc_version) {
            ver_url = item.get("url").and_then(|v| v.as_str()).map(|s| s.to_string());
            break;
        }
    }
    let primary_url = ver_url.ok_or_else(|| format!("Minecraft version '{}' not found in Mojang manifest", mc_version))?;
    let mut mirrors = vec![primary_url.clone()];
    if primary_url.contains("piston-meta.mojang.com") {
        mirrors.push(primary_url.replace("piston-meta.mojang.com", "bmclapi2.bangbang93.com"));
    }
    fetch_json_mirrors(agent, &mirrors)
}

fn resolve_loader_profile_json(
    agent: &ureq::Agent,
    mc_version: &str,
    loader: &str,
) -> Result<(String, Value), String> {
    match loader {
        "fabric" => {
            let list_url = format!("{}/versions/loader/{}", FABRIC_META_BASE, mc_version);
            let entries = fetch_json_mirrors(agent, &[list_url])?;
            let arr = entries
                .as_array()
                .ok_or_else(|| format!("Fabric does not list loaders for Minecraft {}", mc_version))?;
            if arr.is_empty() {
                return Err(format!("No Fabric loader available for Minecraft {}", mc_version));
            }
            // Prefer first stable loader, otherwise latest loader
            let chosen = arr
                .iter()
                .find(|e| {
                    e.get("loader")
                        .and_then(|l| l.get("stable"))
                        .and_then(|s| s.as_bool())
                        .unwrap_or(false)
                })
                .unwrap_or(&arr[0]);
            let loader_ver = chosen
                .get("loader")
                .and_then(|l| l.get("version"))
                .and_then(|v| v.as_str())
                .ok_or_else(|| "Malformed Fabric loader version entry".to_string())?;
            let profile_url = format!(
                "{}/versions/loader/{}/{}/profile/json",
                FABRIC_META_BASE, mc_version, loader_ver
            );
            let profile = fetch_json_mirrors(agent, &[profile_url])?;
            let version_id = profile
                .get("id")
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
                .unwrap_or_else(|| format!("fabric-loader-{}-{}", loader_ver, mc_version));
            Ok((version_id, profile))
        }
        "quilt" => {
            let list_url = format!("{}/versions/loader/{}", QUILT_META_BASE, mc_version);
            let entries = fetch_json_mirrors(agent, &[list_url])?;
            let arr = entries
                .as_array()
                .ok_or_else(|| format!("Quilt does not list loaders for Minecraft {}", mc_version))?;
            if arr.is_empty() {
                return Err(format!("No Quilt loader available for Minecraft {}", mc_version));
            }
            let loader_ver = arr[0]
                .get("loader")
                .and_then(|l| l.get("version"))
                .and_then(|v| v.as_str())
                .ok_or_else(|| "Malformed Quilt loader version entry".to_string())?;
            let profile_url = format!(
                "{}/versions/loader/{}/{}/profile/json",
                QUILT_META_BASE, mc_version, loader_ver
            );
            let profile = fetch_json_mirrors(agent, &[profile_url])?;
            let version_id = profile
                .get("id")
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
                .unwrap_or_else(|| format!("quilt-loader-{}-{}", loader_ver, mc_version));
            Ok((version_id, profile))
        }
        "neoforge" | "forge" => Err(format!(
            "Loader '{}' installer processors are scheduled for AstrenLaunch Phase 2; use Phase 1 native engine for Fabric/Quilt.",
            loader
        )),
        other => Err(format!("Unsupported loader '{}'", other)),
    }
}

fn collect_library_tasks(
    ver_json: &Value,
    mc_dir: &Path,
    features: &HashMap<String, bool>,
    out: &mut Vec<FetchTask>,
    seen_dests: &mut HashSet<PathBuf>,
) {
    let libs_root = mc_dir.join("libraries");
    let Some(libs) = ver_json.get("libraries").and_then(|v| v.as_array()) else {
        return;
    };
    for lib in libs {
        if !rules_allow(lib.get("rules"), features) {
            continue;
        }
        // Standard Mojang downloads.artifact
        if let Some(art) = lib.get("downloads").and_then(|d| d.get("artifact")) {
            let rel = art
                .get("path")
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
                .or_else(|| lib.get("name").and_then(|v| v.as_str()).and_then(maven_coord_to_relpath));
            let url = art.get("url").and_then(|v| v.as_str());
            if let (Some(rel_path), Some(u)) = (rel, url) {
                if u.is_empty() {
                    // Local processor-generated or installer-extracted artifact (Forge/NeoForge) — never fetch from Maven
                    continue;
                }
                let dest = libs_root.join(rel_path.replace('/', std::path::MAIN_SEPARATOR_STR));
                if seen_dests.insert(dest.clone()) {
                    let mut urls = vec![u.to_string()];
                    if u.contains("libraries.minecraft.net") {
                        urls.push(u.replace("libraries.minecraft.net", "bmclapi2.bangbang93.com/maven"));
                    }
                    out.push(FetchTask {
                        dest,
                        urls,
                        sha1: art.get("sha1").and_then(|v| v.as_str()).map(|s| s.to_string()),
                        size: art.get("size").and_then(|v| v.as_u64()),
                    });
                }
                continue;
            }
        }
        // Fabric / Quilt Maven-style library: { name: "g:a:v", url: "https://maven.fabricmc.net/" }
        if let Some(name) = lib.get("name").and_then(|v| v.as_str()) {
            if let Some(rel_path) = maven_coord_to_relpath(name) {
                let dest = libs_root.join(rel_path.replace('/', std::path::MAIN_SEPARATOR_STR));
                if seen_dests.insert(dest.clone()) {
                    let base = lib
                        .get("url")
                        .and_then(|v| v.as_str())
                        .unwrap_or("https://libraries.minecraft.net/");
                    let base_trim = base.trim_end_matches('/');
                    let primary = format!("{}/{}", base_trim, rel_path);
                    let mut urls = vec![primary.clone()];
                    if base_trim.contains("maven.fabricmc.net") {
                        urls.push(format!("https://bmclapi2.bangbang93.com/maven/{}", rel_path));
                    } else if base_trim.contains("libraries.minecraft.net") {
                        urls.push(format!("https://bmclapi2.bangbang93.com/maven/{}", rel_path));
                    }
                    urls.push(format!("https://repo1.maven.org/maven2/{}", rel_path));
                    out.push(FetchTask {
                        dest,
                        urls,
                        sha1: lib.get("sha1").and_then(|v| v.as_str()).map(|s| s.to_string()),
                        size: lib.get("size").and_then(|v| v.as_u64()),
                    });
                }
            }
        }
    }
}


fn neoforge_prefix_for_mc(mc_version: &str) -> Option<String> {
    let parts: Vec<&str> = mc_version.trim().split('.').collect();
    if parts.len() < 2 {
        return None;
    }
    let major: u32 = parts[0].parse().ok()?;
    let minor: u32 = parts[1].parse().ok()?;
    let patch: u32 = parts.get(2).and_then(|p| p.parse().ok()).unwrap_or(0);
    if major >= 26 {
        return Some(format!("{}.{}.", major, minor));
    }
    if major == 1 && minor >= 20 {
        return Some(format!("{}.{}.", minor, patch));
    }
    None
}

/// Resolve NeoForge version & Maven artifact name ("forge" on 1.20.1, "neoforge" on 1.20.2+).
fn resolve_neoforge_version(
    agent: &ureq::Agent,
    mc_version: &str,
    pinned: &str,
) -> Result<(String, &'static str), String> {
    let is_1201 = mc_version.trim() == "1.20.1";
    let artifact: &'static str = if is_1201 { "forge" } else { "neoforge" };
    if !pinned.trim().is_empty() {
        let p = pinned.trim();
        if is_1201 && !p.starts_with("1.20.1-") {
            return Ok((format!("1.20.1-{}", p), artifact));
        }
        return Ok((p.to_string(), artifact));
    }
    let (api_url, prefix) = if is_1201 {
        (NEOFORGE_LEGACY_1201_URL, "1.20.1-".to_string())
    } else {
        let p = neoforge_prefix_for_mc(mc_version)
            .ok_or_else(|| format!("Cannot derive NeoForge prefix for Minecraft {}", mc_version))?;
        (NEOFORGE_VERSIONS_URL, p)
    };
    let val = fetch_json_mirrors(agent, &[api_url.to_string()])?;
    let arr = val
        .get("versions")
        .and_then(|v| v.as_array())
        .ok_or_else(|| "Malformed NeoForge versions API response".to_string())?;
    let matching: Vec<&str> = arr
        .iter()
        .filter_map(|v| v.as_str())
        .filter(|s| s.starts_with(&prefix))
        .collect();
    if matching.is_empty() {
        return Err(format!("No NeoForge release found for Minecraft {}", mc_version));
    }
    if let Some(stable) = matching
        .iter()
        .rev()
        .find(|s| !s.contains("beta") && !s.contains("alpha"))
    {
        return Ok(((*stable).to_string(), artifact));
    }
    Ok((matching[matching.len() - 1].to_string(), artifact))
}

fn resolve_forge_version(
    agent: &ureq::Agent,
    mc_version: &str,
    pinned: &str,
) -> Result<String, String> {
    if !pinned.trim().is_empty() {
        let p = pinned.trim();
        if p.starts_with(&format!("{}-", mc_version)) {
            return Ok(p.to_string());
        }
        return Ok(format!("{}-{}", mc_version, p));
    }
    let val = fetch_json_mirrors(
        agent,
        &[
            FORGE_PROMOS_URL.to_string(),
            "https://bmclapi2.bangbang93.com/forge/promotions_slim.json".to_string(),
        ],
    )?;
    let promos = val
        .get("promos")
        .and_then(|v| v.as_object())
        .ok_or_else(|| "Malformed Forge promotions_slim.json".to_string())?;
    let rec_key = format!("{}-recommended", mc_version);
    let lat_key = format!("{}-latest", mc_version);
    let forge_ver = promos
        .get(&rec_key)
        .or_else(|| promos.get(&lat_key))
        .and_then(|v| v.as_str())
        .ok_or_else(|| format!("No Forge build found for Minecraft {}", mc_version))?;
    Ok(format!("{}-{}", mc_version, forge_ver))
}

fn read_jar_main_class(jar_path: &Path) -> Result<String, String> {
    let f = File::open(jar_path)
        .map_err(|e| format!("Failed opening processor JAR {}: {}", jar_path.display(), e))?;
    let mut archive = zip::ZipArchive::new(f)
        .map_err(|e| format!("Invalid JAR {}: {}", jar_path.display(), e))?;
    let mut mf = archive
        .by_name("META-INF/MANIFEST.MF")
        .map_err(|e| format!("Missing META-INF/MANIFEST.MF in {}: {}", jar_path.display(), e))?;
    let mut text = String::new();
    mf.read_to_string(&mut text)
        .map_err(|e| format!("Failed reading MANIFEST.MF: {}", e))?;
    for line in text.lines() {
        let trimmed = line.trim();
        if let Some(rest) = trimmed.strip_prefix("Main-Class:") {
            let mc = rest.trim();
            if !mc.is_empty() {
                return Ok(mc.to_string());
            }
        }
    }
    Err(format!("No Main-Class found in {}", jar_path.display()))
}

fn resolve_processor_token(
    raw: &str,
    data_map: &HashMap<String, String>,
    libs_root: &Path,
) -> String {
    let mut s = raw.to_string();
    // Replace {KEY} variables from install_profile.data
    for (k, v) in data_map {
        let pat = format!("{{{}}}", k);
        if s.contains(&pat) {
            s = s.replace(&pat, v);
        }
    }
    // Resolve bracketed Maven coordinate [group:artifact:version[:classifier][@ext]]
    if s.starts_with('[') && s.ends_with(']') && s.len() > 2 {
        let coord = &s[1..s.len() - 1];
        if let Some(rel) = maven_coord_to_relpath(coord) {
            let p = libs_root.join(rel.replace('/', std::path::MAIN_SEPARATOR_STR));
            return clean_win_path(&p);
        }
    }
    // Strip single-quoted literal values used in install_profile.data
    if s.starts_with('\'') && s.ends_with('\'') && s.len() >= 2 {
        return s[1..s.len() - 1].to_string();
    }
    s
}

fn run_install_profile_processors(
    install_profile: &Value,
    installer_jar: &Path,
    mc_dir: &Path,
    mc_version: &str,
    java_exe: &str,
) -> Result<usize, String> {
    let Some(processors) = install_profile.get("processors").and_then(|v| v.as_array()) else {
        return Ok(0);
    };
    if processors.is_empty() {
        return Ok(0);
    }

    let libs_root = mc_dir.join("libraries");
    let client_jar = mc_dir
        .join("versions")
        .join(mc_version)
        .join(format!("{}.jar", mc_version));
    let work_tmp = mc_dir.join("cache").join("astren_launch").join("proc_data");
    let _ = fs::create_dir_all(&work_tmp);

    // Build data map from built-ins + install_profile.data
    let mut data_map: HashMap<String, String> = HashMap::new();
    data_map.insert("SIDE".into(), "client".into());
    data_map.insert("MINECRAFT_JAR".into(), clean_win_path(&client_jar));
    data_map.insert("MINECRAFT_VERSION".into(), mc_version.to_string());
    data_map.insert("ROOT".into(), clean_win_path(mc_dir));
    data_map.insert("INSTALLER".into(), clean_win_path(installer_jar));
    data_map.insert("LIBRARY_DIR".into(), clean_win_path(&libs_root));

    // Open installer JAR to extract any /data/... entries referenced in install_profile.data
    let jar_file = File::open(installer_jar)
        .map_err(|e| format!("Failed opening installer JAR: {}", e))?;
    let mut archive = zip::ZipArchive::new(jar_file)
        .map_err(|e| format!("Failed reading installer ZIP: {}", e))?;

    // Pass 1: Extract embedded /data/... files & collect raw string entries
    let mut raw_entries: Vec<(String, String)> = Vec::new();
    if let Some(data_obj) = install_profile.get("data").and_then(|v| v.as_object()) {
        for (key, entry) in data_obj {
            if let Some(raw_val) = entry.get("client").and_then(|v| v.as_str()) {
                if raw_val.starts_with('/') {
                    let zip_entry_name = raw_val.trim_start_matches('/');
                    let dest = work_tmp.join(zip_entry_name.replace('/', std::path::MAIN_SEPARATOR_STR));
                    if let Some(parent) = dest.parent() {
                        let _ = fs::create_dir_all(parent);
                    }
                    if let Ok(mut zf) = archive.by_name(zip_entry_name) {
                        if let Ok(mut out) = File::create(&dest) {
                            let _ = io::copy(&mut zf, &mut out);
                        }
                    }
                    data_map.insert(key.clone(), clean_win_path(&dest));
                } else {
                    raw_entries.push((key.clone(), raw_val.to_string()));
                }
            }
        }
    }
    // Pass 2: Multi-pass convergence so {KEY} references across unordered JSON keys always resolve
    for _pass in 0..3 {
        let mut changed = false;
        for (key, raw_val) in &raw_entries {
            let current = data_map.get(key).map(|s| s.as_str()).unwrap_or(raw_val.as_str());
            let resolved = resolve_processor_token(current, &data_map, &libs_root);
            if data_map.get(key).map(|s| s.as_str()) != Some(resolved.as_str()) {
                data_map.insert(key.clone(), resolved);
                changed = true;
            }
        }
        if !changed {
            break;
        }
    }

    let cp_sep = if cfg!(windows) { ";" } else { ":" };
    let mut executed = 0usize;
    let total = processors.len();

    for (idx, proc_item) in processors.iter().enumerate() {
        // Filter by sides (run if sides absent or contains "client")
        if let Some(sides) = proc_item.get("sides").and_then(|v| v.as_array()) {
            let is_client = sides.iter().any(|s| s.as_str() == Some("client"));
            if !is_client {
                continue;
            }
        }

        // Skip processor if all expected outputs already exist and match SHA-1
        if let Some(outputs) = proc_item.get("outputs").and_then(|v| v.as_object()) {
            if !outputs.is_empty() {
                let mut all_valid = true;
                for (out_key, sha_val) in outputs {
                    let out_path_str = resolve_processor_token(out_key, &data_map, &libs_root);
                    let expected_sha = sha_val
                        .as_str()
                        .map(|s| resolve_processor_token(s, &data_map, &libs_root))
                        .unwrap_or_default();
                    if !is_file_valid(Path::new(&out_path_str), Some(&expected_sha), None) {
                        all_valid = false;
                        break;
                    }
                }
                if all_valid {
                    continue;
                }
            }
        }

        let jar_coord = proc_item
            .get("jar")
            .and_then(|v| v.as_str())
            .ok_or_else(|| format!("Processor #{} missing 'jar' coordinate", idx))?;
        let jar_rel = maven_coord_to_relpath(jar_coord)
            .ok_or_else(|| format!("Invalid processor jar coordinate: {}", jar_coord))?;
        let jar_path = libs_root.join(jar_rel.replace('/', std::path::MAIN_SEPARATOR_STR));
        let main_class = read_jar_main_class(&jar_path)?;

        let mut cp_parts: Vec<String> = vec![clean_win_path(&jar_path)];
        if let Some(cp_arr) = proc_item.get("classpath").and_then(|v| v.as_array()) {
            for c in cp_arr {
                if let Some(coord) = c.as_str() {
                    if let Some(rel) = maven_coord_to_relpath(coord) {
                        cp_parts.push(clean_win_path(
                            &libs_root.join(rel.replace('/', std::path::MAIN_SEPARATOR_STR)),
                        ));
                    }
                }
            }
        }
        let cp = cp_parts.join(cp_sep);

        let mut proc_args: Vec<String> = Vec::new();
        if let Some(arg_arr) = proc_item.get("args").and_then(|v| v.as_array()) {
            for a in arg_arr {
                if let Some(raw_a) = a.as_str() {
                    proc_args.push(resolve_processor_token(raw_a, &data_map, &libs_root));
                }
            }
        }

        emit_progress(
            &format!("Running {} processor {}/{}...", mc_version, idx + 1, total),
            idx + 1,
            total,
        );

        let mut proc_cmd = Command::new(java_exe);
        proc_cmd
            .arg("-cp")
            .arg(&cp)
            .arg(&main_class)
            .args(&proc_args);
        #[cfg(target_os = "windows")]
        {
            use std::os::windows::process::CommandExt;
            proc_cmd.creation_flags(0x0800_0000);
        }
        let output = proc_cmd
            .output()
            .map_err(|e| format!("Failed spawning Java processor {}: {}", main_class, e))?;

        if !output.status.success() {
            let stderr_msg = String::from_utf8_lossy(&output.stderr);
            let stdout_msg = String::from_utf8_lossy(&output.stdout);
            return Err(format!(
                "Processor {} exited with status {:?}: {} {}",
                main_class,
                output.status.code(),
                stderr_msg.trim(),
                stdout_msg.trim()
            ));
        }

        // Verify expected outputs after execution
        if let Some(outputs) = proc_item.get("outputs").and_then(|v| v.as_object()) {
            for (out_key, sha_val) in outputs {
                let out_path_str = resolve_processor_token(out_key, &data_map, &libs_root);
                let expected_sha = sha_val
                    .as_str()
                    .map(|s| resolve_processor_token(s, &data_map, &libs_root))
                    .unwrap_or_default();
                if !is_file_valid(Path::new(&out_path_str), Some(&expected_sha), None) {
                    return Err(format!(
                        "Processor {} output verification failed for {}",
                        main_class, out_path_str
                    ));
                }
            }
        }
        executed += 1;
    }

    Ok(executed)
}

fn install_neoforge_or_forge(
    agent: &ureq::Agent,
    mc_dir: &Path,
    mc_version: &str,
    loader: &str,
    base_json: &Value,
    workers: usize,
    java_exe: &str,
    pinned_loader_ver: &str,
) -> Result<(String, usize, usize, usize), String> {
    if java_exe.trim().is_empty() {
        return Err(format!(
            "Installing {} requires a Java runtime path (java_exe) to execute install_profile.json processors.",
            loader
        ));
    }

    emit_progress(&format!("Resolving {} installer metadata...", loader), 5, 100);
    let (installer_urls, installer_filename) = if loader == "neoforge" {
        let (nf_ver, nf_art) = resolve_neoforge_version(agent, mc_version, pinned_loader_ver)?;
        let fname = format!("{}-{}-installer.jar", nf_art, nf_ver);
        let urls = vec![
            format!("{}/net/neoforged/{}/{}/{}", NEOFORGE_MAVEN_BASE, nf_art, nf_ver, fname),
            format!("https://bmclapi2.bangbang93.com/maven/net/neoforged/{}/{}/{}", nf_art, nf_ver, fname),
        ];
        (urls, fname)
    } else {
        let fg_ver = resolve_forge_version(agent, mc_version, pinned_loader_ver)?;
        let fname = format!("forge-{}-installer.jar", fg_ver);
        let urls = vec![
            format!("{}/net/minecraftforge/forge/{}/{}", FORGE_MAVEN_BASE, fg_ver, fname),
            format!("https://bmclapi2.bangbang93.com/maven/net/minecraftforge/forge/{}/{}", fg_ver, fname),
        ];
        (urls, fname)
    };

    let cache_dir = mc_dir.join("cache").join("astren_launch");
    let _ = fs::create_dir_all(&cache_dir);
    let installer_jar = cache_dir.join(&installer_filename);
    let inst_task = FetchTask {
        dest: installer_jar.clone(),
        urls: installer_urls,
        sha1: None,
        size: None,
    };
    emit_progress(&format!("Downloading {} installer...", loader), 10, 100);
    download_one_task(agent, &inst_task)?;

    // Open installer JAR, extract install_profile.json, version.json, and any bundled maven/ files
    let f = File::open(&installer_jar)
        .map_err(|e| format!("Failed opening installer JAR: {}", e))?;
    let mut archive = zip::ZipArchive::new(f)
        .map_err(|e| format!("Invalid installer JAR archive: {}", e))?;

    let mut profile_raw = String::new();
    {
        let mut pf = archive
            .by_name("install_profile.json")
            .map_err(|e| format!("Installer JAR missing install_profile.json: {}", e))?;
        pf.read_to_string(&mut profile_raw)
            .map_err(|e| format!("Failed reading install_profile.json: {}", e))?;
    }
    let install_profile: Value = serde_json::from_str(&profile_raw)
        .map_err(|e| format!("Invalid install_profile.json: {}", e))?;

    let version_json_name = install_profile
        .get("json")
        .and_then(|v| v.as_str())
        .unwrap_or("/version.json")
        .trim_start_matches('/');
    let mut version_raw = String::new();
    {
        let mut vf = archive
            .by_name(version_json_name)
            .map_err(|e| format!("Installer JAR missing {}: {}", version_json_name, e))?;
        vf.read_to_string(&mut version_raw)
            .map_err(|e| format!("Failed reading {}: {}", version_json_name, e))?;
    }
    let loader_json: Value = serde_json::from_str(&version_raw)
        .map_err(|e| format!("Invalid {}: {}", version_json_name, e))?;

    let version_id = loader_json
        .get("id")
        .and_then(|v| v.as_str())
        .ok_or_else(|| "Installer version.json missing 'id'".to_string())?
        .to_string();

    // Extract bundled maven/ artifacts into libraries/ (some Forge/NeoForge installers embed local jars)
    let libs_root = mc_dir.join("libraries");
    let entry_count = archive.len();
    for i in 0..entry_count {
        if let Ok(mut entry) = archive.by_index(i) {
            let name = entry.name().to_string();
            if let Some(rel) = name.strip_prefix("maven/") {
                if !entry.is_dir() && !rel.contains("..") {
                    let dest = libs_root.join(rel.replace('/', std::path::MAIN_SEPARATOR_STR));
                    if let Some(parent) = dest.parent() {
                        let _ = fs::create_dir_all(parent);
                    }
                    if let Ok(mut out) = File::create(&dest) {
                        let _ = io::copy(&mut entry, &mut out);
                    }
                }
            }
        }
    }
    drop(archive);

    // Persist base & loader version JSONs
    let base_dir = mc_dir.join("versions").join(mc_version);
    let loader_dir = mc_dir.join("versions").join(&version_id);
    fs::create_dir_all(&base_dir)
        .and_then(|_| fs::create_dir_all(&loader_dir))
        .map_err(|e| format!("Failed creating version dirs: {}", e))?;
    fs::write(
        base_dir.join(format!("{}.json", mc_version)),
        serde_json::to_string_pretty(base_json).unwrap_or_default(),
    )
    .map_err(|e| format!("Failed writing base JSON: {}", e))?;
    fs::write(
        loader_dir.join(format!("{}.json", version_id)),
        serde_json::to_string_pretty(&loader_json).unwrap_or_default(),
    )
    .map_err(|e| format!("Failed writing loader JSON: {}", e))?;

    // Download base client JAR + all libraries (base + loader + install_profile) in parallel
    let mut tasks: Vec<FetchTask> = Vec::new();
    let mut seen: HashSet<PathBuf> = HashSet::new();
    if let Some(client_dl) = base_json.get("downloads").and_then(|d| d.get("client")) {
        if let Some(u) = client_dl.get("url").and_then(|v| v.as_str()) {
            let dest = base_dir.join(format!("{}.jar", mc_version));
            seen.insert(dest.clone());
            let mut urls = vec![u.to_string()];
            if u.contains("piston-data.mojang.com") {
                urls.push(u.replace("piston-data.mojang.com", "bmclapi2.bangbang93.com"));
            }
            tasks.push(FetchTask {
                dest,
                urls,
                sha1: client_dl.get("sha1").and_then(|v| v.as_str()).map(|s| s.to_string()),
                size: client_dl.get("size").and_then(|v| v.as_u64()),
            });
        }
    }
    let features = HashMap::new();
    collect_library_tasks(&install_profile, mc_dir, &features, &mut tasks, &mut seen);
    collect_library_tasks(&loader_json, mc_dir, &features, &mut tasks, &mut seen);
    collect_library_tasks(base_json, mc_dir, &features, &mut tasks, &mut seen);

    let (lib_dl, lib_skip) = run_parallel_downloads(
        tasks,
        workers,
        &format!("Downloading {} & Minecraft libraries...", loader),
    )?;

    // Run install_profile.json processors natively via Java
    let proc_count = run_install_profile_processors(
        &install_profile,
        &installer_jar,
        mc_dir,
        mc_version,
        java_exe,
    )?;

    // Download asset index + asset objects in parallel
    let (asset_dl, asset_skip) = download_assets_for_base(agent, mc_dir, base_json, workers)?;

    Ok((version_id, lib_dl + asset_dl, lib_skip + asset_skip, proc_count))
}

fn download_assets_for_base(
    agent: &ureq::Agent,
    mc_dir: &Path,
    base_json: &Value,
    workers: usize,
) -> Result<(usize, usize), String> {
    let Some(ai) = base_json.get("assetIndex") else {
        return Ok((0, 0));
    };
    let ai_id = ai.get("id").and_then(|v| v.as_str()).unwrap_or("");
    let ai_url = ai.get("url").and_then(|v| v.as_str()).unwrap_or("");
    if ai_id.is_empty() || ai_url.is_empty() {
        return Ok((0, 0));
    }
    let indexes_dir = mc_dir.join("assets").join("indexes");
    let _ = fs::create_dir_all(&indexes_dir);
    let idx_path = indexes_dir.join(format!("{}.json", ai_id));
    let ai_task = FetchTask {
        dest: idx_path.clone(),
        urls: vec![
            ai_url.to_string(),
            ai_url.replace("piston-meta.mojang.com", "bmclapi2.bangbang93.com"),
        ],
        sha1: ai.get("sha1").and_then(|v| v.as_str()).map(|s| s.to_string()),
        size: ai.get("size").and_then(|v| v.as_u64()),
    };
    download_one_task(agent, &ai_task)
        .map_err(|e| format!("Asset index download failed: {}", e))?;

    let raw_idx = fs::read_to_string(&idx_path)
        .map_err(|e| format!("Failed reading asset index: {}", e))?;
    let idx_json: Value = serde_json::from_str(&raw_idx)
        .map_err(|e| format!("Invalid asset index JSON: {}", e))?;
    let Some(objs) = idx_json.get("objects").and_then(|v| v.as_object()) else {
        return Ok((0, 0));
    };
    let objects_root = mc_dir.join("assets").join("objects");
    let mut asset_tasks: Vec<FetchTask> = Vec::with_capacity(objs.len());
    let mut seen_hashes: HashSet<String> = HashSet::with_capacity(objs.len());
    for (_name, obj) in objs {
        if let Some(hash) = obj.get("hash").and_then(|v| v.as_str()) {
            if hash.len() >= 2 && seen_hashes.insert(hash.to_string()) {
                let prefix = &hash[0..2];
                let dest = objects_root.join(prefix).join(hash);
                let urls: Vec<String> = ASSET_MIRRORS
                    .iter()
                    .map(|m| format!("{}/{}/{}", m, prefix, hash))
                    .collect();
                asset_tasks.push(FetchTask {
                    dest,
                    urls,
                    sha1: Some(hash.to_string()),
                    size: obj.get("size").and_then(|v| v.as_u64()),
                });
            }
        }
    }
    // Also ensure logging.client.file (log4j2.xml) is present and SHA-1 verified
    if let Some(log_file) = base_json
        .get("logging")
        .and_then(|l| l.get("client"))
        .and_then(|c| c.get("file"))
    {
        let lf_id = log_file.get("id").and_then(|v| v.as_str()).unwrap_or("");
        let lf_url = log_file.get("url").and_then(|v| v.as_str()).unwrap_or("");
        if !lf_id.is_empty() && !lf_url.is_empty() {
            let log_dir = mc_dir.join("assets").join("log_configs");
            let _ = fs::create_dir_all(&log_dir);
            let log_dest = log_dir.join(lf_id);
            asset_tasks.push(FetchTask {
                dest: log_dest,
                urls: vec![
                    lf_url.to_string(),
                    lf_url.replace("piston-data.mojang.com", "bmclapi2.bangbang93.com"),
                ],
                sha1: log_file.get("sha1").and_then(|v| v.as_str()).map(|s| s.to_string()),
                size: log_file.get("size").and_then(|v| v.as_u64()),
            });
        }
    }
    run_parallel_downloads(asset_tasks, workers, "Verifying & downloading assets...")
}

/// Command: `astren-launch-info`
pub fn cmd_info(_args: &[String]) {
    println!(
        "{}",
        json!({
            "ok": true,
            "engine": "AstrenLaunch",
            "version": "2.1.0-turbo",
            "min_mc_version": "1.20",
            "vanilla_supported": false,
            "phase": 2,
            "native_loaders": ["fabric", "quilt", "neoforge", "forge"],
            "minecraft_launcher_lib_required": false,
            "turbo_features": [
                "lpt_largest_first_scheduling",
                "adaptive_mirror_circuit_breaker",
                "parallel_sha1_verify",
                "fast_stat_assets",
                "streaming_256kb_buffers",
                "auto_tuned_concurrency"
            ],
            "os": current_os_name(),
            "arch": current_arch_name()
        })
    );
}

/// Command: `astren-launch-plan <mc_version> <loader> [mc_dir]`
pub fn cmd_plan(args: &[String]) {
    let mc_version = args.first().map(|s| s.as_str()).unwrap_or("");
    let loader_raw = args.get(1).map(|s| s.as_str()).unwrap_or("");

    if !is_supported_mc_1_20_plus(mc_version) {
        println!(
            "{}",
            json!({
                "ok": false,
                "error": format!("Minecraft '{}' is unsupported. AstrenLaunch requires Minecraft 1.20+.", mc_version)
            })
        );
        return;
    }
    let loader = match validate_modded_loader(loader_raw) {
        Ok(l) => l,
        Err(e) => {
            println!("{}", json!({"ok": false, "error": e}));
            return;
        }
    };

    let agent = make_http_agent();
    let base_json = match resolve_mojang_version_json(&agent, mc_version) {
        Ok(v) => v,
        Err(e) => {
            println!("{}", json!({"ok": false, "error": e}));
            return;
        }
    };
    let (loader_version_id, loader_json) = match resolve_loader_profile_json(&agent, mc_version, &loader) {
        Ok(v) => v,
        Err(e) => {
            println!("{}", json!({"ok": false, "error": e}));
            return;
        }
    };

    let dummy_dir = args
        .get(2)
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("."));
    let features = HashMap::new();
    let mut tasks = Vec::new();
    let mut seen = HashSet::new();
    collect_library_tasks(&loader_json, &dummy_dir, &features, &mut tasks, &mut seen);
    collect_library_tasks(&base_json, &dummy_dir, &features, &mut tasks, &mut seen);

    let asset_index_id = base_json
        .get("assetIndex")
        .and_then(|a| a.get("id"))
        .and_then(|v| v.as_str())
        .unwrap_or("");
    let asset_total_bytes = base_json
        .get("assetIndex")
        .and_then(|a| a.get("totalSize"))
        .and_then(|v| v.as_u64())
        .unwrap_or(0);

    println!(
        "{}",
        json!({
            "ok": true,
            "engine": "AstrenLaunch",
            "mc_version": mc_version,
            "loader": loader,
            "version_id": loader_version_id,
            "java_major": recommended_java_major(mc_version),
            "library_count": tasks.len(),
            "asset_index": asset_index_id,
            "asset_total_bytes": asset_total_bytes
        })
    );
}

/// In-process AstrenLaunch Turbo v2.1 installer (1.20+ modded-only).
pub fn install_modded_version(
    mc_version: &str,
    loader_raw: &str,
    mc_dir_raw: &str,
    workers_req: usize,
    java_exe: &str,
    pinned_loader_ver: &str,
) -> Value {
    let started = Instant::now();
    let workers: usize = auto_worker_count(workers_req);

    if mc_dir_raw.is_empty() {
        return json!({"ok": false, "error": "Missing minecraft_dir argument"});
    }
    if !is_supported_mc_1_20_plus(mc_version) {
        return json!({
                "ok": false,
                "error": format!("Minecraft '{}' is unsupported. AstrenLaunch requires Minecraft 1.20+.", mc_version)
            });
    }
    let loader = match validate_modded_loader(loader_raw) {
        Ok(l) => l,
        Err(e) => {
            return json!({"ok": false, "error": e});
        }
    };

    let mc_dir = PathBuf::from(mc_dir_raw);
    let agent = make_http_agent();

    emit_progress("Resolving Mojang 1.20+ manifest...", 1, 100);
    let base_json = match resolve_mojang_version_json(&agent, mc_version) {
        Ok(v) => v,
        Err(e) => {
            return json!({"ok": false, "error": e});
        }
    };

    if loader == "neoforge" || loader == "forge" {
        match install_neoforge_or_forge(
            &agent,
            &mc_dir,
            mc_version,
            &loader,
            &base_json,
            workers,
            java_exe,
            pinned_loader_ver,
        ) {
            Ok((version_id, downloaded, skipped, processors_run)) => {
                return json!({
                        "ok": true,
                        "engine": "AstrenLaunch",
                        "phase": 2,
                        "mc_version": mc_version,
                        "loader": loader,
                        "version_id": version_id,
                        "java_major": recommended_java_major(mc_version),
                        "downloaded": downloaded,
                        "skipped": skipped,
                        "processors_run": processors_run,
                        "elapsed_ms": started.elapsed().as_millis() as u64
                    });
            }
            Err(e) => {
                return json!({"ok": false, "error": e});
            }
        }
    }

    emit_progress(&format!("Resolving {} profile...", loader), 5, 100);
    let (loader_version_id, loader_json) = match resolve_loader_profile_json(&agent, mc_version, &loader) {
        Ok(v) => v,
        Err(e) => {
            return json!({"ok": false, "error": e});
        }
    };

    // Persist base + loader version JSONs atomically
    let base_dir = mc_dir.join("versions").join(mc_version);
    let loader_dir = mc_dir.join("versions").join(&loader_version_id);
    if let Err(e) = fs::create_dir_all(&base_dir).and_then(|_| fs::create_dir_all(&loader_dir)) {
        return json!({"ok": false, "error": format!("Failed creating version dirs: {}", e)});
    }
    let base_json_path = base_dir.join(format!("{}.json", mc_version));
    let loader_json_path = loader_dir.join(format!("{}.json", loader_version_id));
    if let Err(e) = fs::write(&base_json_path, serde_json::to_string_pretty(&base_json).unwrap_or_default()) {
        return json!({"ok": false, "error": format!("Failed writing base JSON: {}", e)});
    }
    if let Err(e) = fs::write(&loader_json_path, serde_json::to_string_pretty(&loader_json).unwrap_or_default()) {
        return json!({"ok": false, "error": format!("Failed writing loader JSON: {}", e)});
    }

    // Build unified download queue: Client JAR + Libraries
    let mut tasks: Vec<FetchTask> = Vec::new();
    let mut seen: HashSet<PathBuf> = HashSet::new();

    if let Some(client_dl) = base_json.get("downloads").and_then(|d| d.get("client")) {
        if let Some(u) = client_dl.get("url").and_then(|v| v.as_str()) {
            let dest = base_dir.join(format!("{}.jar", mc_version));
            seen.insert(dest.clone());
            let mut urls = vec![u.to_string()];
            if u.contains("piston-data.mojang.com") {
                urls.push(u.replace("piston-data.mojang.com", "bmclapi2.bangbang93.com"));
            }
            tasks.push(FetchTask {
                dest,
                urls,
                sha1: client_dl.get("sha1").and_then(|v| v.as_str()).map(|s| s.to_string()),
                size: client_dl.get("size").and_then(|v| v.as_u64()),
            });
        }
    }

    let features = HashMap::new();
    collect_library_tasks(&loader_json, &mc_dir, &features, &mut tasks, &mut seen);
    collect_library_tasks(&base_json, &mc_dir, &features, &mut tasks, &mut seen);

    let (lib_dl, lib_skip) = match run_parallel_downloads(tasks, workers, "Downloading libraries & client JAR...") {
        Ok(res) => res,
        Err(e) => {
            return json!({"ok": false, "error": e});
        }
    };

    // Asset Index + Parallel Asset Objects
    let mut asset_dl = 0usize;
    let mut asset_skip = 0usize;
    if let Some(ai) = base_json.get("assetIndex") {
        let ai_id = ai.get("id").and_then(|v| v.as_str()).unwrap_or("");
        let ai_url = ai.get("url").and_then(|v| v.as_str()).unwrap_or("");
        if !ai_id.is_empty() && !ai_url.is_empty() {
            let indexes_dir = mc_dir.join("assets").join("indexes");
            let _ = fs::create_dir_all(&indexes_dir);
            let idx_path = indexes_dir.join(format!("{}.json", ai_id));
            let ai_task = FetchTask {
                dest: idx_path.clone(),
                urls: vec![
                    ai_url.to_string(),
                    ai_url.replace("piston-meta.mojang.com", "bmclapi2.bangbang93.com"),
                ],
                sha1: ai.get("sha1").and_then(|v| v.as_str()).map(|s| s.to_string()),
                size: ai.get("size").and_then(|v| v.as_u64()),
            };
            if let Err(e) = download_one_task(&agent, &ai_task) {
                return json!({"ok": false, "error": format!("Asset index download failed: {}", e)});
            }
            if let Ok(raw_idx) = fs::read_to_string(&idx_path) {
                if let Ok(idx_json) = serde_json::from_str::<Value>(&raw_idx) {
                    if let Some(objs) = idx_json.get("objects").and_then(|v| v.as_object()) {
                        let objects_root = mc_dir.join("assets").join("objects");
                        let mut asset_tasks: Vec<FetchTask> = Vec::with_capacity(objs.len());
                        let mut seen_hashes: HashSet<String> = HashSet::with_capacity(objs.len());
                        for (_name, obj) in objs {
                            if let Some(hash) = obj.get("hash").and_then(|v| v.as_str()) {
                                if hash.len() >= 2 && seen_hashes.insert(hash.to_string()) {
                                    let prefix = &hash[0..2];
                                    let dest = objects_root.join(prefix).join(hash);
                                    let urls: Vec<String> = ASSET_MIRRORS
                                        .iter()
                                        .map(|m| format!("{}/{}/{}", m, prefix, hash))
                                        .collect();
                                    asset_tasks.push(FetchTask {
                                        dest,
                                        urls,
                                        sha1: Some(hash.to_string()),
                                        size: obj.get("size").and_then(|v| v.as_u64()),
                                    });
                                }
                            }
                        }
                        match run_parallel_downloads(asset_tasks, workers, "Verifying & downloading assets...") {
                            Ok((d, s)) => {
                                asset_dl = d;
                                asset_skip = s;
                            }
                            Err(e) => {
                                return json!({"ok": false, "error": e});
                            }
                        }
                    }
                }
            }
        }
    }

    return json!({
            "ok": true,
            "engine": "AstrenLaunch",
            "mc_version": mc_version,
            "loader": loader,
            "version_id": loader_version_id,
            "java_major": recommended_java_major(mc_version),
            "downloaded": lib_dl + asset_dl,
            "skipped": lib_skip + asset_skip,
            "elapsed_ms": started.elapsed().as_millis() as u64
        });
}


/// Command: `astren-launch-install <mc_version> <loader> <mc_dir> [workers] [java_exe] [loader_version]`
pub fn cmd_install(args: &[String]) {
    let mc_version = args.first().map(|s| s.as_str()).unwrap_or("");
    let loader_raw = args.get(1).map(|s| s.as_str()).unwrap_or("");
    let mc_dir_raw = args.get(2).map(|s| s.as_str()).unwrap_or("");
    let workers_req = args.get(3).and_then(|s| s.parse::<usize>().ok()).unwrap_or(0);
    let java_exe = args.get(4).map(|s| s.as_str()).unwrap_or("");
    let pinned_loader_ver = args.get(5).map(|s| s.as_str()).unwrap_or("");
    let result = install_modded_version(mc_version, loader_raw, mc_dir_raw, workers_req, java_exe, pinned_loader_ver);
    println!("{result}");
}
fn load_modded_version_chain(mc_dir: &Path, version_id: &str) -> Result<Vec<Value>, String> {
    let mut chain: Vec<Value> = Vec::new();
    let mut visited: HashSet<String> = HashSet::new();
    let mut cur = version_id.to_string();
    for _ in 0..8 {
        if !visited.insert(cur.clone()) {
            return Err(format!("Cyclic inheritsFrom detected at {}", cur));
        }
        let json_path = mc_dir.join("versions").join(&cur).join(format!("{}.json", cur));
        let raw = fs::read_to_string(&json_path)
            .map_err(|e| format!("Missing version JSON {}: {}", json_path.display(), e))?;
        let val: Value = serde_json::from_str(&raw)
            .map_err(|e| format!("Invalid version JSON {}: {}", json_path.display(), e))?;
        let parent = val
            .get("inheritsFrom")
            .and_then(|v| v.as_str())
            .map(|s| s.to_string());
        chain.push(val);
        match parent {
            Some(p) if !p.is_empty() => cur = p,
            _ => break,
        }
    }
    if chain.len() < 2 {
        return Err(format!(
            "Version '{}' has no mod loader (Vanilla is not supported by AstrenLaunch).",
            version_id
        ));
    }
    // Base MC version is at the end before reversing
    let base_id = chain
        .last()
        .and_then(|v| v.get("id"))
        .and_then(|v| v.as_str())
        .unwrap_or("");
    if !is_supported_mc_1_20_plus(base_id) {
        return Err(format!(
            "Base Minecraft version '{}' is below 1.20 and unsupported by AstrenLaunch.",
            base_id
        ));
    }
    chain.reverse(); // base parent first, child loader last
    Ok(chain)
}

/// Command: `astren-launch-verify <mc_dir> <version_id>`
pub fn cmd_verify(args: &[String]) {
    let mc_dir = PathBuf::from(args.first().map(|s| s.as_str()).unwrap_or(""));
    let version_id = args.get(1).map(|s| s.as_str()).unwrap_or("");
    if version_id.is_empty() || !mc_dir.is_dir() {
        println!("{}", json!({"ok": false, "error": "Missing minecraft_dir or version_id"}));
        return;
    }

    let chain = match load_modded_version_chain(&mc_dir, version_id) {
        Ok(c) => c,
        Err(e) => {
            println!("{}", json!({"ok": false, "error": e}));
            return;
        }
    };

    let features = HashMap::new();
    let mut missing: Vec<String> = Vec::new();
    let mut verified = 0usize;

    // Verify base client JAR
    let base_id = chain[0].get("id").and_then(|v| v.as_str()).unwrap_or("");
    let client_jar = mc_dir.join("versions").join(base_id).join(format!("{}.jar", base_id));
    let client_sha = chain[0]
        .get("downloads")
        .and_then(|d| d.get("client"))
        .and_then(|c| c.get("sha1"))
        .and_then(|v| v.as_str());
    if is_file_valid(&client_jar, client_sha, None) {
        verified += 1;
    } else {
        missing.push(clean_win_path(&client_jar));
    }

    let verify_started = Instant::now();
    // Parallel multi-core SHA-1 verification across all libraries in the modded chain
    let mut tasks = Vec::new();
    let mut seen = HashSet::new();
    for ver in chain.iter().rev() {
        collect_library_tasks(ver, &mc_dir, &features, &mut tasks, &mut seen);
    }
    let num_threads = thread::available_parallelism()
        .map(|n| n.get())
        .unwrap_or(4)
        .clamp(1, 16)
        .min(tasks.len().max(1));
    let queue = Arc::new(Mutex::new(tasks));
    let verified_ctr = Arc::new(AtomicUsize::new(verified));
    let missing_vec: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(missing));

    thread::scope(|scope| {
        for _ in 0..num_threads {
            let q = Arc::clone(&queue);
            let vc = Arc::clone(&verified_ctr);
            let mv = Arc::clone(&missing_vec);
            scope.spawn(move || loop {
                let next = q.lock().ok().and_then(|mut g| g.pop());
                let Some(t) = next else { break };
                if is_file_valid(&t.dest, t.sha1.as_deref(), t.size) {
                    vc.fetch_add(1, Ordering::Relaxed);
                } else if let Ok(mut m) = mv.lock() {
                    m.push(clean_win_path(&t.dest));
                }
            });
        }
    });

    let final_verified = verified_ctr.load(Ordering::Relaxed);
    let final_missing = missing_vec.lock().map(|g| g.clone()).unwrap_or_default();

    println!(
        "{}",
        json!({
            "ok": final_missing.is_empty(),
            "engine": "AstrenLaunch",
            "version_id": version_id,
            "base_mc_version": base_id,
            "verified_files": final_verified,
            "missing_count": final_missing.len(),
            "missing": final_missing,
            "threads": num_threads,
            "elapsed_ms": verify_started.elapsed().as_millis() as u64
        })
    );
}

fn substitute_vars(template: &str, vars: &HashMap<String, String>) -> String {
    let mut out = template.to_string();
    for (k, v) in vars {
        let token = format!("${{{}}}", k);
        if out.contains(&token) {
            out = out.replace(&token, v);
        }
    }
    out
}

fn collect_arg_entries(
    arr: &[Value],
    features: &HashMap<String, bool>,
    vars: &HashMap<String, String>,
    out: &mut Vec<String>,
) {
    for item in arr {
        if let Some(s) = item.as_str() {
            out.push(substitute_vars(s, vars));
        } else if let Some(obj) = item.as_object() {
            if !rules_allow(obj.get("rules"), features) {
                continue;
            }
            match obj.get("value") {
                Some(Value::String(s)) => out.push(substitute_vars(s, vars)),
                Some(Value::Array(vals)) => {
                    for v in vals {
                        if let Some(s) = v.as_str() {
                            out.push(substitute_vars(s, vars));
                        }
                    }
                }
                _ => {}
            }
        }
    }
}

/// In-process AstrenLaunch modern 1.20+ modded-only command builder.
pub fn build_launch_command(req: &Value) -> Value {

    let mc_dir = PathBuf::from(req.get("minecraft_dir").and_then(|v| v.as_str()).unwrap_or(""));
    let version_id = req.get("version_id").and_then(|v| v.as_str()).unwrap_or("");
    let game_dir = PathBuf::from(req.get("game_dir").and_then(|v| v.as_str()).unwrap_or(""));
    let java_exe = req.get("java_exe").and_then(|v| v.as_str()).unwrap_or("");

    if version_id.is_empty() || java_exe.is_empty() || !mc_dir.is_dir() {
        return json!({"ok": false, "error": "Missing minecraft_dir, version_id, or java_exe"});
    }

    let chain = match load_modded_version_chain(&mc_dir, version_id) {
        Ok(c) => c,
        Err(e) => {
            return json!({"ok": false, "error": e});
        }
    };

    let custom_res = req.get("custom_resolution").and_then(|v| v.as_bool()).unwrap_or(false);
    let qp_path = req.get("quick_play_path").and_then(|v| v.as_str()).unwrap_or("");
    let qp_sp = req.get("quick_play_singleplayer").and_then(|v| v.as_str()).unwrap_or("");
    let qp_mp = req.get("quick_play_multiplayer").and_then(|v| v.as_str()).unwrap_or("");
    let qp_realms = req.get("quick_play_realms").and_then(|v| v.as_str()).unwrap_or("");
    let mut features: HashMap<String, bool> = HashMap::new();
    features.insert("has_custom_resolution".to_string(), custom_res);
    features.insert("is_demo_user".to_string(), false);
    features.insert("has_quick_plays_support".to_string(), !qp_path.is_empty());
    features.insert("is_quick_play_singleplayer".to_string(), !qp_sp.is_empty());
    features.insert("is_quick_play_multiplayer".to_string(), !qp_mp.is_empty());
    features.insert("is_quick_play_realms".to_string(), !qp_realms.is_empty());

    let libs_root = mc_dir.join("libraries");
    let mut seen_ga: HashSet<String> = HashSet::new();
    let mut ordered_libs: Vec<PathBuf> = Vec::new();
    let mut missing_libs: Vec<String> = Vec::new();

    for ver in chain.iter().rev() {
        if let Some(libs) = ver.get("libraries").and_then(|v| v.as_array()) {
            for lib in libs {
                if !rules_allow(lib.get("rules"), &features) {
                    continue;
                }
                if let Some(name) = lib.get("name").and_then(|v| v.as_str()) {
                    let segs: Vec<&str> = name.split(':').collect();
                    if segs.len() >= 2 {
                        let ga_key = if segs.len() >= 4 {
                            format!("{}:{}:{}", segs[0], segs[1], segs[3])
                        } else {
                            format!("{}:{}", segs[0], segs[1])
                        };
                        if !seen_ga.insert(ga_key) {
                            continue;
                        }
                    }
                }
                let rel = lib
                    .get("downloads")
                    .and_then(|d| d.get("artifact"))
                    .and_then(|a| a.get("path"))
                    .and_then(|v| v.as_str())
                    .map(|s| s.to_string())
                    .or_else(|| lib.get("name").and_then(|v| v.as_str()).and_then(maven_coord_to_relpath));
                if let Some(r) = rel {
                    let p = libs_root.join(r.replace('/', std::path::MAIN_SEPARATOR_STR));
                    if !p.is_file() {
                        missing_libs.push(clean_win_path(&p));
                    }
                    ordered_libs.push(p);
                }
            }
        }
    }

    let mut main_class = String::new();
    let mut asset_index = String::new();
    let mut version_type = String::from("release");
    let mut jar_name = chain[0]
        .get("id")
        .and_then(|v| v.as_str())
        .unwrap_or(version_id)
        .to_string();

    for ver in &chain {
        if let Some(mc) = ver.get("mainClass").and_then(|v| v.as_str()) {
            if !mc.is_empty() {
                main_class = mc.to_string();
            }
        }
        if let Some(ai) = ver.get("assetIndex").and_then(|a| a.get("id")).and_then(|v| v.as_str()) {
            asset_index = ai.to_string();
        } else if let Some(assets) = ver.get("assets").and_then(|v| v.as_str()) {
            asset_index = assets.to_string();
        }
        if let Some(vt) = ver.get("type").and_then(|v| v.as_str()) {
            version_type = vt.to_string();
        }
        if let Some(j) = ver.get("jar").and_then(|v| v.as_str()) {
            if !j.is_empty() {
                jar_name = j.to_string();
            }
        }
    }

    let mut cp_entries: Vec<String> = Vec::new();
    let mut seen_cp: HashSet<String> = HashSet::new();
    for p in ordered_libs {
        let s = clean_win_path(&p);
        if seen_cp.insert(s.clone()) {
            cp_entries.push(s);
        }
    }
    let client_jar = mc_dir.join("versions").join(&jar_name).join(format!("{}.jar", jar_name));
    if client_jar.is_file() {
        let s = clean_win_path(&client_jar);
        if seen_cp.insert(s.clone()) {
            cp_entries.push(s);
        }
    } else {
        missing_libs.push(clean_win_path(&client_jar));
    }

    let cp_sep = if cfg!(windows) { ";" } else { ":" };
    let classpath = cp_entries.join(cp_sep);
    let natives_dir = mc_dir.join("versions").join(version_id).join("natives");
    let _ = fs::create_dir_all(&natives_dir);

    let mut vars: HashMap<String, String> = HashMap::new();
    vars.insert("auth_player_name".into(), req.get("username").and_then(|v| v.as_str()).unwrap_or("Player").into());
    vars.insert("version_name".into(), version_id.into());
    vars.insert("game_directory".into(), clean_win_path(&game_dir));
    vars.insert("assets_root".into(), clean_win_path(&mc_dir.join("assets")));
    vars.insert("assets_index_name".into(), asset_index);
    vars.insert("auth_uuid".into(), req.get("uuid").and_then(|v| v.as_str()).unwrap_or("00000000000000000000000000000000").into());
    vars.insert("auth_access_token".into(), req.get("token").and_then(|v| v.as_str()).unwrap_or("0").into());
    vars.insert("user_type".into(), req.get("user_type").and_then(|v| v.as_str()).unwrap_or("msa").into());
    vars.insert("version_type".into(), version_type);
    vars.insert("natives_directory".into(), clean_win_path(&natives_dir));
    vars.insert("launcher_name".into(), req.get("launcher_name").and_then(|v| v.as_str()).unwrap_or("vanilla").into());
    vars.insert("launcher_version".into(), req.get("launcher_version").and_then(|v| v.as_str()).unwrap_or("1.0.0").into());
    vars.insert("classpath".into(), classpath);
    vars.insert("classpath_separator".into(), cp_sep.into());
    vars.insert("library_directory".into(), clean_win_path(&libs_root));
    vars.insert("resolution_width".into(), req.get("width").and_then(|v| v.as_str()).unwrap_or("1280").into());
    vars.insert("resolution_height".into(), req.get("height").and_then(|v| v.as_str()).unwrap_or("720").into());
    vars.insert("clientid".into(), req.get("client_id").and_then(|v| v.as_str()).unwrap_or("0").into());
    vars.insert("auth_xuid".into(), req.get("xuid").and_then(|v| v.as_str()).unwrap_or("0").into());
    vars.insert("quickPlayPath".into(), qp_path.into());
    vars.insert("quickPlaySingleplayer".into(), qp_sp.into());
    vars.insert("quickPlayMultiplayer".into(), qp_mp.into());
    vars.insert("quickPlayRealms".into(), qp_realms.into());

    let mut cmd: Vec<String> = vec![java_exe.to_string()];
    if let Some(user_jvm) = req.get("jvm_args").and_then(|v| v.as_array()) {
        for a in user_jvm {
            if let Some(s) = a.as_str() {
                if !s.is_empty() {
                    cmd.push(s.to_string());
                }
            }
        }
    }

    let mut jvm_from_json: Vec<String> = Vec::new();
    let mut game_from_json: Vec<String> = Vec::new();
    for ver in &chain {
        if let Some(args_obj) = ver.get("arguments").and_then(|v| v.as_object()) {
            if let Some(jvm_arr) = args_obj.get("jvm").and_then(|v| v.as_array()) {
                collect_arg_entries(jvm_arr, &features, &vars, &mut jvm_from_json);
            }
            if let Some(game_arr) = args_obj.get("game").and_then(|v| v.as_array()) {
                collect_arg_entries(game_arr, &features, &vars, &mut game_from_json);
            }
        }
    }

    // Inject log4j2 configuration argument if logging.client.file is downloaded
    for ver in &chain {
        if let Some(log_client) = ver.get("logging").and_then(|l| l.get("client")) {
            let arg_tpl = log_client.get("argument").and_then(|v| v.as_str()).unwrap_or("");
            let lf_id = log_client
                .get("file")
                .and_then(|f| f.get("id"))
                .and_then(|v| v.as_str())
                .unwrap_or("");
            if !arg_tpl.is_empty() && !lf_id.is_empty() {
                let lf_path = mc_dir.join("assets").join("log_configs").join(lf_id);
                if lf_path.is_file() {
                    let already_set = cmd.iter().chain(jvm_from_json.iter()).any(|a| a.starts_with("-Dlog4j.configurationFile="));
                    if !already_set {
                        jvm_from_json.push(arg_tpl.replace("${path}", &clean_win_path(&lf_path)));
                    }
                }
            }
        }
    }

    cmd.extend(jvm_from_json);
    if cfg!(target_os = "macos") && !cmd.iter().any(|a| a == "-XstartOnFirstThread") {
        cmd.push("-XstartOnFirstThread".to_string());
    }
    cmd.push(main_class.clone());
    cmd.extend(game_from_json);

    // Windows CreateProcessW 32,767-char guard: auto-emit Java @argfile when cmd exceeds 24,000 chars (or requested)
    let force_argfile = req.get("use_argfile").and_then(|v| v.as_bool()).unwrap_or(false);
    let total_len: usize = cmd.iter().map(|s| s.len() + 3).sum();
    let mut argfile_used = false;
    if force_argfile || (cfg!(windows) && total_len > 24_000) {
        let argfile_path = mc_dir
            .join("versions")
            .join(version_id)
            .join("astren-launch.argfile");
        let mut lines: Vec<String> = Vec::with_capacity(cmd.len());
        for arg in cmd.iter().skip(1) {
            let escaped = arg.replace('\\', "\\\\").replace('"', "\\\"");
            lines.push(format!("\"{}\"", escaped));
        }
        if fs::write(&argfile_path, lines.join("\n")).is_ok() {
            cmd = vec![
                java_exe.to_string(),
                format!("@{}", clean_win_path(&argfile_path)),
            ];
            argfile_used = true;
        }
    }

    return json!({
            "ok": true,
            "engine": "AstrenLaunch",
            "version_id": version_id,
            "main_class": main_class,
            "missing_libs": missing_libs,
            "argfile_used": argfile_used,
            "cmd": cmd
        });
}


/// Command: `astren-launch-cmd <json_or_--stdin>` (1.20+ modded-only modern command builder).
pub fn cmd_build_cmd(args: &[String]) {
    let raw_payload = if args.first().map(|s| s.as_str()) == Some("--stdin") {
        let mut buf = String::new();
        let _ = io::stdin().read_to_string(&mut buf);
        buf
    } else {
        args.first().cloned().unwrap_or_default()
    };

    let req: Value = match serde_json::from_str(&raw_payload) {
        Ok(v) => v,
        Err(e) => {
            println!("{}", json!({"ok": false, "error": format!("Invalid JSON payload: {}", e)}));
            return;
        }
    };
    let result = build_launch_command(&req);
    println!("{result}");
}
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_mc_1_20_plus_gate() {
        assert!(is_supported_mc_1_20_plus("1.20"));
        assert!(is_supported_mc_1_20_plus("1.20.1"));
        assert!(is_supported_mc_1_20_plus("1.21.4"));
        assert!(is_supported_mc_1_20_plus("26.4"));
        assert!(is_supported_mc_1_20_plus("24w14a"));
        assert!(!is_supported_mc_1_20_plus("1.19.4"));
        assert!(!is_supported_mc_1_20_plus("1.12.2"));
        assert!(!is_supported_mc_1_20_plus("1.8.9"));
        assert!(!is_supported_mc_1_20_plus("23w07a"));
    }

    #[test]
    fn test_no_vanilla_policy() {
        assert!(validate_modded_loader("vanilla").is_err());
        assert!(validate_modded_loader("").is_err());
        assert_eq!(validate_modded_loader("Fabric"), Ok("fabric".to_string()));
        assert_eq!(validate_modded_loader("QUILT"), Ok("quilt".to_string()));
        assert_eq!(validate_modded_loader("neoforge"), Ok("neoforge".to_string()));
        assert_eq!(validate_modded_loader("forge"), Ok("forge".to_string()));
    }

    #[test]
    fn test_maven_relpath() {
        assert_eq!(
            maven_coord_to_relpath("net.fabricmc:fabric-loader:0.16.10"),
            Some("net/fabricmc/fabric-loader/0.16.10/fabric-loader-0.16.10.jar".to_string())
        );
    }

    #[test]
    fn test_temp_part_path_no_extension_collision() {
        let p_jar = temp_part_path(Path::new("/mc/versions/1.21.4/1.21.4.jar"));
        let p_json = temp_part_path(Path::new("/mc/versions/1.21.4/1.21.4.json"));
        assert_ne!(p_jar, p_json);
        assert!(p_jar.to_string_lossy().ends_with("1.21.4.jar.astren.part"));
        assert!(p_json.to_string_lossy().ends_with("1.21.4.json.astren.part"));
    }

    #[test]
    fn test_empty_artifact_url_skipped_for_forge_local_libs() {
        let ver = json!({
            "libraries": [
                {
                    "name": "net.minecraftforge:forge:1.21.4-54.0.1:client",
                    "downloads": {
                        "artifact": {
                            "path": "net/minecraftforge/forge/1.21.4-54.0.1/forge-1.21.4-54.0.1-client.jar",
                            "url": ""
                        }
                    }
                },
                {
                    "name": "org.ow2.asm:asm:9.7",
                    "url": "https://maven.fabricmc.net/"
                }
            ]
        });
        let mut tasks = Vec::new();
        let mut seen = HashSet::new();
        collect_library_tasks(&ver, Path::new("/tmp/mc"), &HashMap::new(), &mut tasks, &mut seen);
        assert_eq!(tasks.len(), 1);
        assert!(tasks[0].dest.to_string_lossy().contains("asm-9.7.jar"));
    }

    #[test]
    fn test_mirror_health_circuit_breaker_orders_healthy_first() {
        let h = MirrorHealth::new();
        let bad = "https://slow.example.invalid/a.jar".to_string();
        let good = "https://fast.example.invalid/a.jar".to_string();
        h.record_failure(&bad);
        h.record_failure(&bad);
        h.record_failure(&bad);
        let ordered = h.order_urls(&[bad.clone(), good.clone()]);
        assert_eq!(ordered[0], good);
        assert_eq!(ordered[1], bad);
    }
}
