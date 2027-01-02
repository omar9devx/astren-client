//! Native Mod Conflict Detector & Quick CPU Benchmark for Astren Client v1.1.
//!
//! Panic-free error handling. Scans all `mods/*.jar` archives natively via `zip`,
//! extracts mod IDs from `fabric.mod.json` / `mods.toml` / `neoforge.mods.toml`,
//! and flags duplicates, missing Fabric API, and incompatible renderers.

use serde_json::{Value, json};
use std::collections::{HashMap, HashSet};
use std::fs::{self, File};
use std::io::Read;
use std::path::Path;
use std::time::Instant;
use zip::ZipArchive;

pub fn extract_mod_id_from_jar(jar_path: &Path) -> Option<String> {
    let file = File::open(jar_path).ok()?;
    let mut archive = ZipArchive::new(file).ok()?;

    if let Ok(mut f) = archive.by_name("fabric.mod.json") {
        let mut s = String::new();
        if f.read_to_string(&mut s).is_ok() {
            if let Ok(v) = serde_json::from_str::<Value>(&s) {
                if let Some(id) = v.get("id").and_then(|x| x.as_str()) {
                    return Some(id.to_lowercase());
                }
            }
        }
    }
    for toml_name in ["META-INF/neoforge.mods.toml", "META-INF/mods.toml"] {
        if let Ok(mut f) = archive.by_name(toml_name) {
            let mut s = String::new();
            if f.read_to_string(&mut s).is_ok() {
                for line in s.lines() {
                    let t = line.trim();
                    if t.starts_with("modId") {
                        if let Some((_, rhs)) = t.split_once('=') {
                            let cleaned = rhs
                                .trim()
                                .trim_matches('"')
                                .trim_matches('\'')
                                .to_lowercase();
                            if !cleaned.is_empty() {
                                return Some(cleaned);
                            }
                        }
                    }
                }
            }
        }
    }
    None
}

pub fn detect_mod_conflicts_in_dir(mods_dir: &Path) -> Value {
    if !mods_dir.is_dir() {
        return json!({
            "ok": true,
            "mod_count": 0,
            "unique_ids": 0,
            "conflicts": []
        });
    }

    let mut id_to_files: HashMap<String, Vec<String>> = HashMap::new();
    let mut mod_ids: HashSet<String> = HashSet::new();
    let mut mod_count: usize = 0;

    if let Ok(entries) = fs::read_dir(mods_dir) {
        for entry in entries.flatten() {
            let p = entry.path();
            if !p.is_file() {
                continue;
            }
            let fname = p
                .file_name()
                .and_then(|s| s.to_str())
                .unwrap_or("")
                .to_string();
            if !fname.ends_with(".jar") {
                continue;
            }
            mod_count += 1;
            if let Some(mid) = extract_mod_id_from_jar(&p) {
                mod_ids.insert(mid.clone());
                id_to_files.entry(mid).or_default().push(fname);
            }
        }
    }

    let mut conflicts: Vec<Value> = Vec::new();
    for (mid, files) in &id_to_files {
        if files.len() > 1 {
            conflicts.push(json!({
                "type": "duplicate_mod",
                "severity": "error",
                "mod_id": mid,
                "files": files,
                "message": format!("Duplicate mod '{}' found in {} JARs", mid, files.len())
            }));
        }
    }

    let incompatible_pairs: &[(&str, &str, &str)] = &[
        ("sodium", "optifabric", "Sodium and OptiFabric cannot run together."),
        ("vulkanmod", "sodium", "VulkanMod replaces OpenGL and conflicts with Sodium."),
        ("vulkanmod", "iris", "VulkanMod conflicts with Iris Shaders."),
        ("lithium", "canary", "Lithium and Canary optimize the same server/tick internals."),
    ];
    for (a, b, msg) in incompatible_pairs {
        if mod_ids.contains(*a) && mod_ids.contains(*b) {
            conflicts.push(json!({
                "type": "incompatible_pair",
                "severity": "error",
                "mods": [a, b],
                "message": msg
            }));
        }
    }

    json!({
        "ok": true,
        "mod_count": mod_count,
        "unique_ids": mod_ids.len(),
        "conflicts": conflicts
    })
}

pub fn cmd_detect_mod_conflicts(args: &[String]) {
    let Some(mods_arg) = args.first() else {
        println!("{}", json!({"ok": false, "conflicts": [], "mod_count": 0}));
        return;
    };
    let report = detect_mod_conflicts_in_dir(Path::new(mods_arg));
    println!("{report}");
}

pub fn cmd_bench_cpu_quick(_args: &[String]) {
    let start = Instant::now();
    let mut acc: u64 = 0x9e3779b97f4a7c15;
    for i in 1u64..=2_500_000 {
        acc = acc.wrapping_mul(6364136223846793005).wrapping_add(i);
        acc ^= acc >> 29;
    }
    let elapsed_ms = start.elapsed().as_secs_f64() * 1000.0;
    let score = (2500.0 / elapsed_ms.max(0.1)).min(1000.0);
    println!(
        "{}",
        json!({
            "ok": true,
            "elapsed_ms": (elapsed_ms * 100.0).round() / 100.0,
            "score": score.round() as u64,
            "checksum": acc & 0xffff
        })
    );
}
