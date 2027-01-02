//! Astren Client v1.1 — Tauri v2 application entrypoint.

pub mod commands;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let result = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_shell::init())
        .invoke_handler(tauri::generate_handler![
            commands::get_app_metadata,
            commands::get_rust_core_status,
            commands::get_platform_info,
            commands::get_system_stats,
            commands::ui_rank_palette,
            commands::run_fps_perf_now,
            commands::validate_launch_target,
            commands::preview_jvm_args,
        ])
        .run(tauri::generate_context!());

    if let Err(err) = result {
        eprintln!("[Astren Client v1.1] Fatal Tauri runtime error: {err}");
        std::process::exit(1);
    }
}
