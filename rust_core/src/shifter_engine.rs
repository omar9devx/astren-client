//! Native AstrenShifter Engine for Astren Client v1.0.
//!
//! Offloads hot AstrenShifter launch tasks to native Rust with panic-free error handling:
//! - `shifter-fingerprint`: SHA-256 fingerprint of all Java sources + resources
//! - `shifter-heal-keybinds`: Heals stale/unbound `key_key.astren_shifter.*` entries in `options.txt`
//! - `shifter-resolve-jar`: Fast JAR version/loader resolver across search dirs
//! - `shifter-find-javac`: Cross-platform JDK `javac` / `javac.exe` locator

use serde_json::json;
use sha2::{Digest, Sha256};
use std::fs;
use std::path::{Path, PathBuf};

fn collect_files_recursive(dir: &Path, ext: Option<&str>, out: &mut Vec<PathBuf>) {
    let Ok(entries) = fs::read_dir(dir) else { return };
    for entry in entries.flatten() {
        let p = entry.path();
        if p.is_dir() {
            collect_files_recursive(&p, ext, out);
        } else if p.is_file() {
            match ext {
                Some(e) => {
                    if p.extension().and_then(|s| s.to_str()) == Some(e) {
                        out.push(p);
                    }
                }
                None => out.push(p),
            }
        }
    }
}

pub fn cmd_shifter_fingerprint(args: &[String]) {
    // Args: <version> <resources_dir> <source_dir_1> [source_dir_2 ...]
    if args.len() < 3 {
        println!("{}", json!({"ok": false, "error": "Usage: shifter-fingerprint <ver> <res_dir> <src_dirs...>"}));
        return;
    }
    let version = &args[0];
    let res_dir = Path::new(&args[1]);
    let mut sources: Vec<PathBuf> = Vec::new();
    for sdir in &args[2..] {
        let p = Path::new(sdir);
        if p.is_dir() {
            collect_files_recursive(p, Some("java"), &mut sources);
        }
    }
    sources.retain(|p| {
        let name = p.file_name().and_then(|s| s.to_str()).unwrap_or("");
        name != "NeoForgeEntrypoint.java" && name != "ForgeEntrypoint.java"
    });
    sources.sort();

    let mut hasher = Sha256::new();
    hasher.update(version.as_bytes());
    for sf in &sources {
        if let Some(name) = sf.file_name().and_then(|s| s.to_str()) {
            hasher.update(name.as_bytes());
        }
        if let Ok(bytes) = fs::read(sf) {
            hasher.update(&bytes);
        }
    }

    if res_dir.is_dir() {
        let mut rfiles: Vec<PathBuf> = Vec::new();
        collect_files_recursive(res_dir, None, &mut rfiles);
        rfiles.sort();
        for rf in &rfiles {
            if let Ok(rel) = rf.strip_prefix(res_dir) {
                let rel_str = rel.to_string_lossy().replace('\\', "/");
                hasher.update(rel_str.as_bytes());
            }
            if let Ok(bytes) = fs::read(rf) {
                hasher.update(&bytes);
            }
        }
    }

    let digest = hasher.finalize();
    let hex: String = digest.iter().take(8).map(|b| format!("{:02x}", b)).collect();
    println!("{}", json!({"ok": true, "fingerprint": hex, "sources": sources.len()}));
}

pub fn cmd_shifter_heal_keybinds(args: &[String]) {
    // Args: <game_dir> <mc_version>
    if args.len() < 2 {
        println!("{}", json!({"ok": false, "changed": false}));
        return;
    }
    let opts_path = Path::new(&args[0]).join("options.txt");
    let mc_ver = &args[1];
    let Ok(content) = fs::read_to_string(&opts_path) else {
        println!("{}", json!({"ok": true, "changed": false}));
        return;
    };

    let mut parts = mc_ver.split('.');
    let maj: u32 = parts.next().and_then(|s| s.parse().ok()).unwrap_or(0);
    let min: u32 = parts.next().and_then(|s| s.parse().ok()).unwrap_or(0);
    let is_sdl3 = (maj > 26) || (maj == 26 && min >= 3);

    let stale_tokens: &[&str] = if is_sdl3 {
        &["key.keyboard.unknown", "scancode.344", "scancode.342", ".344", ".342"]
    } else {
        &["key.keyboard.unknown"]
    };

    let mut kept: Vec<&str> = Vec::new();
    let mut changed = false;
    for line in content.lines() {
        if line.starts_with("key_key.astren_shifter.")
            && stale_tokens.iter().any(|tok| line.contains(tok))
        {
            changed = true;
            continue;
        }
        kept.push(line);
    }

    if changed {
        let mut out = kept.join("\n");
        out.push('\n');
        let _ = fs::write(&opts_path, out);
    }
    println!("{}", json!({"ok": true, "changed": changed}));
}

pub fn cmd_shifter_resolve_jar(args: &[String]) {
    // Args: <mc_version> <loader> <dir1> [dir2 ...]
    if args.len() < 3 {
        println!("{}", json!({"ok": false, "jar": null}));
        return;
    }
    let mc_ver = args[0].to_lowercase();
    let loader = args[1].to_lowercase();
    let mut best: Option<String> = None;

    for d in &args[2..] {
        let dir = Path::new(d);
        let Ok(entries) = fs::read_dir(dir) else { continue };
        let mut jars: Vec<PathBuf> = entries
            .flatten()
            .map(|e| e.path())
            .filter(|p| {
                p.is_file()
                    && p.file_name()
                        .and_then(|n| n.to_str())
                        .map(|n| n.starts_with("astren-shifter-") && n.ends_with(".jar"))
                        .unwrap_or(false)
            })
            .collect();
        jars.sort();
        for jar in jars {
            let name = jar.file_name().and_then(|n| n.to_str()).unwrap_or("").to_lowercase();
            if name.contains(&mc_ver) && name.contains(&loader) {
                best = Some(jar.to_string_lossy().to_string());
                break;
            }
        }
        if best.is_some() {
            break;
        }
    }
    println!("{}", json!({"ok": best.is_some(), "jar": best}));
}

pub fn cmd_shifter_find_javac(args: &[String]) {
    // Args: [java_path] [minecraft_dir]
    let javac_name = if cfg!(windows) { "javac.exe" } else { "javac" };
    if let Some(jp) = args.first().filter(|s| !s.is_empty()) {
        if let Some(parent) = Path::new(jp).parent() {
            let sib = parent.join(javac_name);
            if sib.is_file() {
                println!("{}", json!({"ok": true, "javac": sib.to_string_lossy()}));
                return;
            }
        }
    }

    let mut roots: Vec<PathBuf> = Vec::new();
    if let Some(mc) = args.get(1).filter(|s| !s.is_empty()) {
        let mc_p = PathBuf::from(mc);
        roots.push(mc_p.join("runtime"));
        if let Some(parent) = mc_p.parent() {
            roots.push(parent.join("java"));
        }
    }
    if cfg!(windows) {
        for env_k in ["JAVA_HOME", "JDK_HOME"] {
            if let Ok(v) = std::env::var(env_k) {
                roots.push(PathBuf::from(v));
            }
        }
        for env_k in ["ProgramFiles", "ProgramFiles(x86)"] {
            if let Ok(v) = std::env::var(env_k) {
                let pf = PathBuf::from(v);
                for vendor in ["Eclipse Adoptium", "Java", "Microsoft", "Zulu", "Amazon Corretto", "BellSoft", "Semeru", "OpenJDK"] {
                    roots.push(pf.join(vendor));
                }
            }
        }
    } else if cfg!(target_os = "macos") {
        roots.push(PathBuf::from("/Library/Java/JavaVirtualMachines"));
    } else {
        roots.push(PathBuf::from("/usr/lib/jvm"));
        roots.push(PathBuf::from("/usr/lib64/jvm"));
    }

    fn find_javac_in(dir: &Path, target: &str, depth: u8) -> Option<PathBuf> {
        if depth > 5 {
            return None;
        }
        let direct = dir.join("bin").join(target);
        if direct.is_file() {
            return Some(direct);
        }
        let Ok(entries) = fs::read_dir(dir) else { return None };
        let mut subdirs: Vec<PathBuf> = entries.flatten().map(|e| e.path()).filter(|p| p.is_dir()).collect();
        subdirs.sort();
        subdirs.reverse();
        for sd in subdirs {
            if let Some(found) = find_javac_in(&sd, target, depth + 1) {
                return Some(found);
            }
        }
        None
    }

    for r in roots {
        if r.is_dir() {
            if let Some(found) = find_javac_in(&r, javac_name, 0) {
                println!("{}", json!({"ok": true, "javac": found.to_string_lossy()}));
                return;
            }
        }
    }
    println!("{}", json!({"ok": false, "javac": null}));
}
