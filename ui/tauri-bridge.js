/**
 * Astren Client v1.1 — Compiled Tauri v2 IPC Bridge (generated from ui/tauri-bridge.ts).
 * Zero-op when running under legacy pywebview; activates native Tauri invoke() inside Tauri v2.
 */
(function () {
  "use strict";
  const TAURI_COMMAND_PARAM_MAP = {
    ui_rank_palette: ["query"],
    run_fps_perf_now: ["gpuName"],
    validate_launch_target: ["mcVersion", "loader"],
    preview_jvm_args: ["preset", "javaMajor", "minRamMb", "maxRamMb", "customArgs", "mcVersion"],
  };

  function buildInvokePayload(command, args) {
    if (args.length === 1 && typeof args[0] === "object" && args[0] !== null && !Array.isArray(args[0])) {
      return args[0];
    }
    const names = TAURI_COMMAND_PARAM_MAP[command];
    const payload = {};
    if (names) {
      for (let i = 0; i < names.length && i < args.length; i += 1) {
        if (args[i] !== undefined) {
          payload[names[i]] = args[i];
        }
      }
    }
    return payload;
  }

  const tauriCore = window.__TAURI__ && window.__TAURI__.core;
  if (!tauriCore || typeof tauriCore.invoke !== "function") {
    window.__ASTREN_RUNTIME__ = window.pywebview && window.pywebview.api ? "pywebview" : "browser";
    return;
  }

  const proxyApi = new Proxy(
    {},
    {
      get(_target, prop) {
        if (typeof prop !== "string") return undefined;
        return function (...args) {
          return tauriCore.invoke(prop, buildInvokePayload(prop, args));
        };
      },
    }
  );

  window.pywebview = { api: proxyApi };
  window.__ASTREN_RUNTIME__ = "tauri";
  window.dispatchEvent(new Event("pywebviewready"));
})();
