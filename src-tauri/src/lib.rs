//! Astren Client v1.1 — Tauri v2 application entrypoint.

pub mod auth_store;
pub mod commands;
pub mod config_store;
pub mod downloads_manager;
pub mod instances_store;
pub mod launch_manager;
pub mod mods_store;
pub mod shifter_mize_sync;
pub mod skins_store;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let config_state = config_store::ConfigState::load_default();
    let launch_state = launch_manager::LaunchState::new();
    let download_state = downloads_manager::DownloadState::new();

    let result = tauri::Builder::default()
        .manage(config_state)
        .manage(launch_state)
        .manage(download_state)
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_shell::init())
        .invoke_handler(tauri::generate_handler![
            // Phase 1 — Core diagnostics, hardware, JVM & launch guard
            commands::get_app_metadata,
            commands::get_rust_core_status,
            commands::get_platform_info,
            commands::get_system_stats,
            commands::ui_rank_palette,
            commands::run_fps_perf_now,
            commands::validate_launch_target,
            commands::preview_jvm_args,
            // Phase 2 — Persistent Config
            config_store::get_config,
            config_store::set_config_value,
            config_store::update_config,
            config_store::get_bootstrap_state,
            // Phase 2 — Accounts & Auth
            auth_store::list_accounts,
            auth_store::add_cracked_account,
            auth_store::set_active_account,
            auth_store::remove_account,
            // Phase 2 — Instances (MC 1.20+ Modded-Only)
            instances_store::list_instances,
            instances_store::create_instance,
            instances_store::select_instance,
            instances_store::update_instance,
            instances_store::copy_instance,
            instances_store::delete_instance,
            // Phase 2 — Instance Mods & Conflict Detector
            mods_store::list_instance_mods,
            mods_store::toggle_instance_mod,
            mods_store::set_all_instance_mods_enabled,
            mods_store::delete_instance_mod,
            mods_store::check_mod_conflicts,
            mods_store::disable_conflicting_mods,
            // Phase 3 & 4 — AstrenLaunch Installer, Launch Lifecycle & Java Discovery
            launch_manager::get_java_catalog,
            launch_manager::get_console_logs,
            launch_manager::get_game_status,
            launch_manager::install_version,
            launch_manager::launch_game,
            launch_manager::kill_game,
            // Phase 3 — Modrinth Search & Verified Download Manager
            downloads_manager::search_modpacks,
            downloads_manager::get_modpack_versions,
            downloads_manager::install_mod_from_url,
            downloads_manager::get_downloads_state,
            downloads_manager::cancel_download,
            downloads_manager::cancel_all_downloads,
            downloads_manager::clear_finished_downloads,
            downloads_manager::set_parallel_downloads,
            // Phase 3 — Local / Offline Skins
            skins_store::get_skins_state,
            skins_store::import_skin_base64,
            skins_store::select_skin,
            skins_store::set_skin_model,
            skins_store::delete_skin,
            // Phase 4 — Shift GUI, AstrenMize & Auto Fabric API Sync
            shifter_mize_sync::get_shift_gui_config,
            shifter_mize_sync::save_shift_gui_config,
            shifter_mize_sync::reset_shift_gui_layout,
            shifter_mize_sync::get_mize_config,
            shifter_mize_sync::save_mize_config,
            shifter_mize_sync::apply_mize_preset,
            shifter_mize_sync::sync_internal_mods,
        ])
        .run(tauri::generate_context!());

    if let Err(err) = result {
        eprintln!("[Astren Client v1.1] Fatal Tauri runtime error: {err}");
        std::process::exit(1);
    }
}
