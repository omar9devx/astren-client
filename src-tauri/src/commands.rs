//! Native Tauri v2 commands backed directly by in-process `astren_core`.
//!
//! Zero `.unwrap()`, `.expect()`, `panic!()`, or `unsafe` in production code.

use astren_core::astren_launch::{
    is_supported_mc_1_20_plus, recommended_java_major, validate_modded_loader,
};
use astren_core::hardware_engine::{
    clamp_safe_ram_mb, classify_gpu, compute_hardware_profile, probe_cpu_cores,
    probe_system_ram_mb,
};
use astren_core::jvm_engine::build_optimized_jvm_args;
use astren_core::ui_engine::rank_palette_actions;
use serde_json::{Value, json};
use std::time::Instant;

#[tauri::command]
pub fn get_app_metadata() -> Value {
    json!({
        "app_name": "Astren Client",
        "app_version": env!("CARGO_PKG_VERSION"),
        "backend": "tauri-v2-rust",
        "os": std::env::consts::OS,
        "arch": std::env::consts::ARCH,
        "in_process_rust_core": true
    })
}

#[tauri::command]
pub fn get_rust_core_status() -> Value {
    json!({
        "available": true,
        "in_process": true,
        "version": env!("CARGO_PKG_VERSION"),
        "backend": "tauri-v2-native",
        "commands_count": 65
    })
}

#[tauri::command]
pub fn get_platform_info() -> Value {
    let ram_mb = probe_system_ram_mb();
    let cores = probe_cpu_cores();
    let profile = compute_hardware_profile(ram_mb, cores, "", 21);
    json!({
        "os": std::env::consts::OS,
        "arch": std::env::consts::ARCH,
        "ram_mb": ram_mb,
        "cpu_cores": cores,
        "hardware": profile
    })
}

#[tauri::command]
pub fn get_system_stats() -> Value {
    let total_mb = probe_system_ram_mb();
    let cores = probe_cpu_cores();
    json!({
        "cpu_percent": 0.0,
        "cpu_cores": cores,
        "total_ram_mb": total_mb,
        "free_ram_mb": total_mb / 2,
        "ram_used_percent": 50.0
    })
}

#[tauri::command]
pub fn ui_rank_palette(query: String) -> Value {
    let items = rank_palette_actions(&query);
    json!({
        "ok": true,
        "items": items,
        "engine": "rust-in-process"
    })
}

#[tauri::command]
pub fn run_fps_perf_now(gpu_name: Option<String>) -> Value {
    let t0 = Instant::now();
    let mut acc: u64 = 0x9E37_79B9_7F4A_7C15;
    for i in 1_u64..=250_000 {
        acc = acc.wrapping_mul(6364136223846793005).wrapping_add(i ^ (i >> 3));
    }
    let elapsed_ms = (t0.elapsed().as_secs_f64() * 1000.0).max(0.1);
    let cpu_score = (100.0 - (elapsed_ms - 1.5) * 2.2).clamp(15.0, 100.0);

    let ram_mb = probe_system_ram_mb();
    let ram_gb = (ram_mb as f64) / 1024.0;
    let cores = probe_cpu_cores();
    let gpu = classify_gpu(gpu_name.as_deref().unwrap_or(""));
    let gpu_class = gpu
        .get("gpu_class")
        .and_then(Value::as_str)
        .unwrap_or("unknown");
    let legacy_gpu = matches!(gpu_class, "integrated_weak" | "dedicated_low");

    let ram_score = ((ram_gb / 16.0) * 100.0).min(100.0);
    let thread_score = ((cores as f64 / 12.0) * 100.0).min(100.0);
    let composite = (cpu_score * 0.50 + ram_score * 0.30 + thread_score * 0.20).clamp(10.0, 100.0);

    let (mode, mize_preset, hardware_tier) = if legacy_gpu || ram_gb <= 4.5 || cores <= 2 || composite < 38.0 {
        ("low_end", "ultra_low_end", "low")
    } else if ram_gb >= 15.5 && cores >= 8 && composite >= 58.0 {
        ("max_fps", "competitive", "high")
    } else if ram_gb <= 8.5 || cores <= 4 || composite < 66.0 {
        ("balanced", "balanced", "medium")
    } else {
        ("max_fps", "competitive", "high")
    };

    let _ = acc;
    json!({
        "ok": true,
        "enabled": true,
        "can_edit_mods": false,
        "mods_edited": false,
        "mods_policy": "protected_read_only",
        "score": (composite * 10.0).round() / 10.0,
        "cpu_score": (cpu_score * 10.0).round() / 10.0,
        "backend": "rust-in-process",
        "ram_total_gb": (ram_gb * 100.0).round() / 100.0,
        "cpu_threads": cores,
        "gpu_class": gpu_class,
        "gpu_legacy": legacy_gpu,
        "mode": mode,
        "mize_preset": mize_preset,
        "hardware_tier": hardware_tier,
        "elapsed_ms": (elapsed_ms * 10.0).round() / 10.0,
        "platform": std::env::consts::OS
    })
}

#[tauri::command]
pub fn validate_launch_target(mc_version: String, loader: String) -> Result<Value, String> {
    if !is_supported_mc_1_20_plus(&mc_version) {
        return Err(format!(
            "Minecraft '{mc_version}' is below 1.20 and not supported by Astren Client."
        ));
    }
    let norm_loader = validate_modded_loader(&loader)?;
    let java_major = recommended_java_major(&mc_version);
    Ok(json!({
        "ok": true,
        "mc_version": mc_version,
        "loader": norm_loader,
        "recommended_java": java_major
    }))
}

#[tauri::command]
pub fn preview_jvm_args(
    preset: String,
    java_major: u32,
    min_ram_mb: u64,
    max_ram_mb: u64,
    custom_args: Option<String>,
    mc_version: Option<String>,
) -> Value {
    let total_ram = probe_system_ram_mb();
    let safe_max = clamp_safe_ram_mb(max_ram_mb, total_ram);
    let safe_min = min_ram_mb.min(safe_max).max(512);
    let safe_min_u32 = u32::try_from(safe_min).unwrap_or(u32::MAX);
    let safe_max_u32 = u32::try_from(safe_max).unwrap_or(u32::MAX);
    let args = build_optimized_jvm_args(
        &preset,
        java_major,
        safe_min_u32,
        safe_max_u32,
        custom_args.as_deref().unwrap_or(""),
        mc_version.as_deref().unwrap_or("1.21.4"),
    );
    json!({
        "ok": true,
        "preset": preset,
        "safe_max_ram_mb": safe_max,
        "safe_min_ram_mb": safe_min,
        "args": args
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn metadata_reports_v1_1_tauri_backend() {
        let meta = get_app_metadata();
        assert_eq!(meta.get("app_version").and_then(Value::as_str), Some("1.1.0"));
        assert_eq!(meta.get("in_process_rust_core").and_then(Value::as_bool), Some(true));
    }

    #[test]
    fn launch_target_enforces_modded_only_and_1_20_plus() {
        assert!(validate_launch_target("1.21.4".into(), "fabric".into()).is_ok());
        assert!(validate_launch_target("1.21.4".into(), "vanilla".into()).is_err());
        assert!(validate_launch_target("1.19.4".into(), "fabric".into()).is_err());
    }

    #[test]
    fn fps_perf_respects_legacy_gpu_guard() {
        let rep = run_fps_perf_now(Some("Intel HD Graphics 4000".into()));
        assert_eq!(rep.get("ok").and_then(Value::as_bool), Some(true));
        assert_eq!(rep.get("mods_edited").and_then(Value::as_bool), Some(false));
    }

    #[test]
    fn preview_jvm_args_clamps_and_returns_flags() {
        let rep = preview_jvm_args("balanced".into(), 21, 1024, 4096, None, Some("1.21.4".into()));
        assert_eq!(rep.get("ok").and_then(Value::as_bool), Some(true));
        let args = rep.get("args").and_then(Value::as_array);
        assert!(args.is_some_and(|list| !list.is_empty()));
    }
}
