//! Astren Core — Native Rust library & CLI engine for Astren Client v1.1 (Tauri v2).
//!
//! Exposes all 12 native subsystems in-process so `src-tauri` calls them directly
//! without subprocess overhead while keeping the standalone `astren-core` binary intact.

pub mod api_client;
pub mod astren_launch;
pub mod diagnostics_engine;
pub mod hardware_engine;
pub mod horizon_engine;
pub mod jvm_engine;
pub mod launch_engine;
pub mod mc_resolver;
pub mod mod_configs;
pub mod mod_conflict_engine;
pub mod shifter_engine;
pub mod ui_engine;
