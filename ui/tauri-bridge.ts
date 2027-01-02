/**
 * Astren Client v1.1 — Strict TypeScript Tauri v2 IPC Bridge.
 *
 * When running inside Tauri v2 (`window.__TAURI__`), installs a drop-in
 * `window.pywebview.api` Proxy backed by `window.__TAURI__.core.invoke(...)`
 * so existing UI modules work seamlessly while migrating incrementally to TypeScript.
 */

export interface TauriCoreApi {
  invoke<T = unknown>(cmd: string, args?: Record<string, unknown>): Promise<T>;
}

export interface TauriGlobal {
  core?: TauriCoreApi;
}

declare global {
  interface Window {
    __TAURI__?: TauriGlobal;
    pywebview?: {
      api: Record<string, (...args: unknown[]) => Promise<unknown>>;
    };
    __ASTREN_RUNTIME__?: "tauri" | "pywebview" | "browser";
  }
}

const SINGLE_OBJECT_WRAPPED_COMMANDS = new Set<string>([
  "update_config",
  "save_shift_gui_config",
  "save_mize_config",
]);

const TAURI_COMMAND_PARAM_MAP: Readonly<Record<string, readonly string[]>> = {
  // Phase 1
  ui_rank_palette: ["query"],
  run_fps_perf_now: ["gpuName"],
  validate_launch_target: ["mcVersion", "loader"],
  preview_jvm_args: ["preset", "javaMajor", "minRamMb", "maxRamMb", "customArgs", "mcVersion"],
  // Phase 2 — Config
  set_config_value: ["keyPath", "value"],
  update_config: ["patch"],
  // Phase 2 — Accounts & Auth
  add_cracked_account: ["username"],
  set_active_account: ["accountId"],
  remove_account: ["accountId"],
  // Phase 2 — Instances
  create_instance: ["name", "mcVersion", "loader"],
  select_instance: ["instanceId"],
  update_instance: ["instanceId", "mcVersion", "loader"],
  copy_instance: ["instanceId"],
  delete_instance: ["instanceId"],
  // Phase 2 — Instance Mods
  toggle_instance_mod: ["filename"],
  set_all_instance_mods_enabled: ["enabled"],
  delete_instance_mod: ["filename"],
  disable_conflicting_mods: ["filenames"],
  // Phase 3 & 4 — AstrenLaunch
  install_version: ["mcVersion", "loader"],
  launch_game: ["mcVersion", "loader", "serverAddress"],
  // Phase 3 — Modrinth & Downloads
  search_modpacks: ["query", "mcVersion", "loader", "offset", "projectType", "sortBy", "limit"],
  get_modpack_versions: ["projectId", "mcVersion", "loader"],
  install_mod_from_url: ["title", "downloadUrl", "filename", "expectedSha1", "expectedSha256"],
  cancel_download: ["taskId"],
  set_parallel_downloads: ["workers"],
  // Phase 3 — Skins
  import_skin_base64: ["name", "b64Data", "model"],
  select_skin: ["skinId"],
  set_skin_model: ["skinId", "model"],
  delete_skin: ["skinId"],
  // Phase 4 — Shift GUI, AstrenMize & Sync
  save_shift_gui_config: ["cfg"],
  save_mize_config: ["cfg"],
  apply_mize_preset: ["presetId"],
  sync_internal_mods: ["mcVersion", "loader"],
};

function buildInvokePayload(command: string, args: unknown[]): Record<string, unknown> {
  if (
    args.length === 1 &&
    typeof args[0] === "object" &&
    args[0] !== null &&
    !Array.isArray(args[0]) &&
    !SINGLE_OBJECT_WRAPPED_COMMANDS.has(command)
  ) {
    return args[0] as Record<string, unknown>;
  }
  const names = TAURI_COMMAND_PARAM_MAP[command];
  const payload: Record<string, unknown> = {};
  if (names) {
    for (let i = 0; i < names.length && i < args.length; i += 1) {
      if (args[i] !== undefined) {
        payload[names[i]] = args[i];
      }
    }
  }
  return payload;
}

export function installTauriBridge(): "tauri" | "pywebview" | "browser" {
  const tauriCore = window.__TAURI__?.core;
  if (!tauriCore || typeof tauriCore.invoke !== "function") {
    const mode = window.pywebview?.api ? "pywebview" : "browser";
    window.__ASTREN_RUNTIME__ = mode;
    return mode;
  }

  const proxyApi = new Proxy<Record<string, (...args: unknown[]) => Promise<unknown>>>(
    {},
    {
      get(_target, prop: string | symbol) {
        if (typeof prop !== "string") {
          return undefined;
        }
        return (...args: unknown[]): Promise<unknown> => {
          const payload = buildInvokePayload(prop, args);
          return tauriCore.invoke(prop, payload);
        };
      },
    }
  );

  window.pywebview = { api: proxyApi };
  window.__ASTREN_RUNTIME__ = "tauri";
  window.dispatchEvent(new Event("pywebviewready"));
  return "tauri";
}

installTauriBridge();
