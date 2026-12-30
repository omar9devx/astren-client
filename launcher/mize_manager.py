"""AstrenMize v1.0 Manager — Dedicated In-Game Optimization Engine & Ember Slate UI Overhaul.

Clean separation of responsibilities:
- AstrenShifter: Right-Shift GUI & Draggable HUD modules only.
- AstrenMize: All in-game FPS/Render/Memory optimizations + Custom Asymmetric Ember Slate Title Screen
  with clickable funny yellow bouncing Minecraft-style splash texts, Window Title Branding,
  Pause Quick Bar, Free Local Wardrobe/Capes, Quick Reconnect, and 1-click free e4mc World Hosting
  (100% zero-server, zero-paywall).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable

MIZE_VERSION = "1.0.0"
MIZE_JAR_PREFIX = "astren-mize-"

SUPPORTED_LOADERS = {"fabric", "quilt", "forge", "neoforge"}

MIZE_THEMES = (
    {"id": "ember_night", "label": "Ember Night", "accent": "#F97316"},
    {"id": "arctic_frost", "label": "Arctic Frost", "accent": "#38BDF8"},
    {"id": "carbon_stealth", "label": "Carbon Stealth", "accent": "#10B981"},
    {"id": "vanilla_clean", "label": "Vanilla Clean", "accent": "#F97316"},
)

MIZE_CAPES = (
    {"id": "ember_core", "label": "Ember Core", "accent": "#F97316"},
    {"id": "carbon_gold", "label": "Carbon Gold", "accent": "#F59E0B"},
    {"id": "arctic_frost", "label": "Arctic Frost", "accent": "#38BDF8"},
    {"id": "crimson_forge", "label": "Crimson Forge", "accent": "#EF4444"},
    {"id": "emerald_pulse", "label": "Emerald Pulse", "accent": "#10B981"},
    {"id": "none", "label": "No Cape", "accent": "#64748B"},
)

MIZE_PRESETS: dict[str, dict[str, Any]] = {
    "competitive": {
        "label": "Competitive Max FPS",
        "optimizations": {
            "unfocused_fps_limiter": {"enabled": True, "value": 15},
            "menu_fps_cap": {"enabled": True, "value": 60},
            "smart_frame_pacer": {"enabled": True, "value": 0},
            "fast_math_lut": {"enabled": True, "value": 0},
            "entity_cull_distance": {"enabled": True, "value": 48},
            "particle_throttle": {"enabled": True, "value": 250},
            "block_entity_culling": {"enabled": True, "value": 36},
            "leaf_shadow_trim": {"enabled": True, "value": 0},
            "weather_particles_opt": {"enabled": True, "value": 40},
            "auto_memory_guard": {"enabled": True, "value": 78},
            "fast_world_load": {"enabled": True, "value": 0},
            "texture_mip_budget": {"enabled": True, "value": 0},
            "chunk_builder_boost": {"enabled": True, "value": 0},
            "hurt_cam_smooth": {"enabled": True, "value": 20},
            "entity_shadow_cull": {"enabled": True, "value": 16},
            "dynamic_chunk_budget": {"enabled": True, "value": 5},
            "sky_cloud_fast_pass": {"enabled": True, "value": 0},
            "item_entity_merge_render": {"enabled": True, "value": 32},
            "gc_allocation_guard": {"enabled": True, "value": 0},
            "custom_title_screen": {"enabled": True, "value": 0},
            "custom_window_title": {"enabled": True, "value": 0},
            "pause_quick_bar": {"enabled": True, "value": 0},
        },
    },
    "balanced": {
        "label": "Balanced Ember",
        "optimizations": {
            "unfocused_fps_limiter": {"enabled": True, "value": 15},
            "menu_fps_cap": {"enabled": True, "value": 60},
            "smart_frame_pacer": {"enabled": True, "value": 0},
            "fast_math_lut": {"enabled": True, "value": 0},
            "entity_cull_distance": {"enabled": True, "value": 64},
            "particle_throttle": {"enabled": True, "value": 400},
            "block_entity_culling": {"enabled": True, "value": 48},
            "leaf_shadow_trim": {"enabled": True, "value": 0},
            "weather_particles_opt": {"enabled": True, "value": 60},
            "auto_memory_guard": {"enabled": True, "value": 82},
            "fast_world_load": {"enabled": True, "value": 0},
            "texture_mip_budget": {"enabled": True, "value": 0},
            "chunk_builder_boost": {"enabled": True, "value": 0},
            "hurt_cam_smooth": {"enabled": True, "value": 35},
            "entity_shadow_cull": {"enabled": True, "value": 24},
            "dynamic_chunk_budget": {"enabled": True, "value": 6},
            "sky_cloud_fast_pass": {"enabled": True, "value": 0},
            "item_entity_merge_render": {"enabled": True, "value": 40},
            "gc_allocation_guard": {"enabled": True, "value": 0},
            "custom_title_screen": {"enabled": True, "value": 0},
            "custom_window_title": {"enabled": True, "value": 0},
            "pause_quick_bar": {"enabled": True, "value": 0},
        },
    },
    "ultra_low_end": {
        "label": "Ultra Low-End",
        "optimizations": {
            "unfocused_fps_limiter": {"enabled": True, "value": 10},
            "menu_fps_cap": {"enabled": True, "value": 30},
            "smart_frame_pacer": {"enabled": True, "value": 0},
            "fast_math_lut": {"enabled": True, "value": 0},
            "entity_cull_distance": {"enabled": True, "value": 32},
            "particle_throttle": {"enabled": True, "value": 120},
            "block_entity_culling": {"enabled": True, "value": 24},
            "leaf_shadow_trim": {"enabled": True, "value": 0},
            "weather_particles_opt": {"enabled": True, "value": 20},
            "auto_memory_guard": {"enabled": True, "value": 70},
            "fast_world_load": {"enabled": True, "value": 0},
            "texture_mip_budget": {"enabled": True, "value": 0},
            "chunk_builder_boost": {"enabled": True, "value": 0},
            "hurt_cam_smooth": {"enabled": True, "value": 20},
            "entity_shadow_cull": {"enabled": True, "value": 8},
            "dynamic_chunk_budget": {"enabled": True, "value": 3},
            "sky_cloud_fast_pass": {"enabled": True, "value": 0},
            "item_entity_merge_render": {"enabled": True, "value": 20},
            "gc_allocation_guard": {"enabled": True, "value": 0},
            "custom_title_screen": {"enabled": True, "value": 0},
            "custom_window_title": {"enabled": True, "value": 0},
            "pause_quick_bar": {"enabled": True, "value": 0},
        },
    },
    "visual_quality": {
        "label": "Visual Quality",
        "optimizations": {
            "unfocused_fps_limiter": {"enabled": True, "value": 30},
            "menu_fps_cap": {"enabled": True, "value": 120},
            "smart_frame_pacer": {"enabled": True, "value": 0},
            "fast_math_lut": {"enabled": True, "value": 0},
            "entity_cull_distance": {"enabled": False, "value": 112},
            "particle_throttle": {"enabled": False, "value": 1500},
            "block_entity_culling": {"enabled": False, "value": 80},
            "leaf_shadow_trim": {"enabled": False, "value": 0},
            "weather_particles_opt": {"enabled": False, "value": 100},
            "auto_memory_guard": {"enabled": True, "value": 88},
            "fast_world_load": {"enabled": True, "value": 0},
            "texture_mip_budget": {"enabled": False, "value": 0},
            "chunk_builder_boost": {"enabled": True, "value": 0},
            "hurt_cam_smooth": {"enabled": False, "value": 100},
            "entity_shadow_cull": {"enabled": False, "value": 64},
            "dynamic_chunk_budget": {"enabled": True, "value": 12},
            "sky_cloud_fast_pass": {"enabled": False, "value": 0},
            "item_entity_merge_render": {"enabled": False, "value": 128},
            "gc_allocation_guard": {"enabled": True, "value": 0},
            "custom_title_screen": {"enabled": True, "value": 0},
            "custom_window_title": {"enabled": True, "value": 0},
            "pause_quick_bar": {"enabled": True, "value": 0},
        },
    },
}


def default_mize_config() -> dict[str, Any]:
    return {
        "schema": 1,
        "enabled": True,
        "activePreset": "balanced",
        "backdropTheme": "ember_night",
        "capePreset": "ember_core",
        "customCapeFile": "",
        "lastServerName": "",
        "lastServerIp": "",
        "hostWorldE4mcPreferred": True,
        "menuMusicMuted": False,
        "optimizations": {
            k: dict(v) for k, v in MIZE_PRESETS["balanced"]["optimizations"].items()
        },
    }


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _mize_config_path(game_dir: Path) -> Path:
    return Path(game_dir) / "config" / "astren_mize.json"


_MIZE_CFG_CACHE: dict[str, tuple[int, dict[str, Any]]] = {}


def load_mize_config(game_dir: Path | str) -> dict[str, Any]:
    cfg_path = _mize_config_path(Path(game_dir))
    if cfg_path.is_file():
        try:
            mtime = cfg_path.stat().st_mtime_ns
            cached = _MIZE_CFG_CACHE.get(str(cfg_path))
            if cached and cached[0] == mtime:
                return copy.deepcopy(cached[1])
        except OSError:
            pass
    base = default_mize_config()
    cfg_path = _mize_config_path(Path(game_dir))
    if not cfg_path.is_file():
        return base
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return base
    except Exception:
        return base

    for key in (
        "enabled",
        "activePreset",
        "backdropTheme",
        "capePreset",
        "customCapeFile",
        "lastServerName",
        "lastServerIp",
        "hostWorldE4mcPreferred",
        "menuMusicMuted",
    ):
        if key in raw:
            base[key] = raw[key]

    opts = raw.get("optimizations")
    if isinstance(opts, dict):
        for k, v in opts.items():
            if k in base["optimizations"] and isinstance(v, dict):
                if "enabled" in v:
                    base["optimizations"][k]["enabled"] = bool(v["enabled"])
                if "value" in v and isinstance(v["value"], (int, float)):
                    base["optimizations"][k]["value"] = int(v["value"])
    try:
        _MIZE_CFG_CACHE[str(cfg_path)] = (cfg_path.stat().st_mtime_ns, copy.deepcopy(base))
    except OSError:
        pass
    return base


def save_mize_config(game_dir: Path | str, cfg: dict[str, Any]) -> dict[str, Any]:
    merged = default_mize_config()
    merged.update({k: v for k, v in cfg.items() if k != "optimizations"})
    if isinstance(cfg.get("optimizations"), dict):
        for k, v in cfg["optimizations"].items():
            if k in merged["optimizations"] and isinstance(v, dict):
                merged["optimizations"][k] = {
                    "enabled": bool(v.get("enabled", merged["optimizations"][k]["enabled"])),
                    "value": int(v.get("value", merged["optimizations"][k]["value"])),
                }
    cfg_path = _mize_config_path(Path(game_dir))
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        _MIZE_CFG_CACHE[str(cfg_path)] = (cfg_path.stat().st_mtime_ns, copy.deepcopy(merged))
    except OSError:
        pass
    return merged


def apply_mize_preset(game_dir: Path | str, preset_id: str) -> dict[str, Any]:
    pid = preset_id if preset_id in MIZE_PRESETS else "balanced"
    cfg = load_mize_config(game_dir)
    cfg["activePreset"] = pid
    preset_opts = MIZE_PRESETS[pid]["optimizations"]
    for k, v in preset_opts.items():
        if k in cfg["optimizations"]:
            cfg["optimizations"][k] = dict(v)
    return save_mize_config(game_dir, cfg)


def _source_fingerprint(sources: list[Path], res_dir: Path) -> str:
    h = hashlib.sha256()
    h.update(f"{MIZE_VERSION}:rev2".encode("utf-8"))
    for p in sorted(sources):
        h.update(p.name.encode("utf-8"))
        try:
            h.update(p.read_bytes())
        except OSError:
            pass
    if res_dir.is_dir():
        for r in sorted(res_dir.rglob("*")):
            if r.is_file():
                h.update(r.relative_to(res_dir).as_posix().encode("utf-8"))
                try:
                    h.update(r.read_bytes())
                except OSError:
                    pass
    return h.hexdigest()


def _select_mize_adapter_dir(bundle_root: Path, mc_version: str) -> Path:
    from launcher.shifter_manager import parse_mc_version_tuple

    vt = parse_mc_version_tuple(mc_version)
    is_nextgen = vt is not None and vt[0] >= 26
    return bundle_root / (
        "astren-mize/src/main/java" if is_nextgen else "astren-mize/versions/1.20-1.21/src/main/java"
    )


def auto_build_mize_jar(
    mc_version: str,
    loader: str,
    game_dir: Path | str,
    *,
    minecraft_dir: Path | str | None = None,
    java_path: str | Path | None = None,
    cache_dir: Path | None = None,
    log_cb: Callable[[str, str], None] | None = None,
) -> Path | None:
    """
    Automatically compile & cache AstrenMize JAR on-demand from bundled sources
    (~1.2s first launch, <1ms cached thereafter). Zero external downloads, zero terminal commands.
    Strips mixin entries from fabric.mod.json for local zero-refmap builds so FabricEntrypoint
    swaps TitleScreen -> AstrenTitleScreen reliably via ClientTickEvents.
    """
    from launcher.shifter_manager import (
        _app_bundle_root,
        _find_javac_for_build,
        parse_mc_version_tuple,
    )

    ldr = str(loader or "").strip().lower()
    if ldr not in {"fabric", "quilt"} or not minecraft_dir:
        return None
    mc_root = Path(minecraft_dir)
    vjar = mc_root / "versions" / mc_version / f"{mc_version}.jar"
    if not vjar.is_file():
        return None

    bundle_root = _app_bundle_root()
    core_dir = bundle_root / "astren-mize/core/src/main/java"
    res_dir = bundle_root / "astren-mize/src/main/resources"
    adapter_dir = _select_mize_adapter_dir(bundle_root, mc_version)
    if not core_dir.is_dir() or not adapter_dir.is_dir() or not res_dir.is_dir():
        return None

    sources = [p for p in core_dir.rglob("*.java")]
    sources.extend(
        p for p in adapter_dir.rglob("*.java")
        if p.name not in {"NeoForgeEntrypoint.java", "ForgeEntrypoint.java"}
        and "mixin" not in p.parts
    )
    if not sources:
        return None

    target_cache = Path(cache_dir) if cache_dir else (mc_root.parent / "mize_cache")
    target_cache.mkdir(parents=True, exist_ok=True)
    out_jar = target_cache / f"{MIZE_JAR_PREFIX}{MIZE_VERSION}+{mc_version}-fabric.jar"
    sig_file = target_cache / f"{out_jar.name}.sha256"
    fingerprint = _source_fingerprint(sources, res_dir)

    if out_jar.is_file() and sig_file.is_file():
        try:
            if sig_file.read_text(encoding="utf-8").strip() == fingerprint:
                return out_jar
        except OSError:
            pass

    javac = _find_javac_for_build(java_path=java_path, minecraft_dir=mc_root)
    if not javac:
        if callable(log_cb):
            log_cb("AstrenMize auto-build skipped: JDK javac not found in runtime.", "warn")
        return None

    vt = parse_mc_version_tuple(mc_version)
    mods_dir = Path(game_dir) / "mods"
    fapi_jars = sorted(mods_dir.glob("fabric-api*.jar")) if mods_dir.is_dir() else []
    if not fapi_jars:
        inst_root = mc_root.parent / "instances"
        if inst_root.is_dir():
            all_sibling = sorted(inst_root.glob("*/mods/fabric-api*.jar"))
            minor_tag = f"{vt[0]}.{vt[1]}" if vt is not None else ""
            exact = [j for j in all_sibling if mc_version in j.name]
            minor = [j for j in all_sibling if minor_tag and minor_tag in j.name]
            fapi_jars = exact or minor or all_sibling
    if not fapi_jars:
        if callable(log_cb):
            log_cb("AstrenMize auto-build waiting for Fabric API in instance mods/.", "warn")
        return None

    if callable(log_cb):
        log_cb(f"Building AstrenMize v{MIZE_VERSION} for MC {mc_version} (first-time local cache)...", "info")

    try:
        with tempfile.TemporaryDirectory(prefix="astren_mize_build_") as tmp:
            tmp_p = Path(tmp)
            cp_dir = tmp_p / "cp"
            cls_dir = tmp_p / "classes"
            cp_dir.mkdir()
            cls_dir.mkdir()

            jars = [str(vjar)]
            libs_dir = mc_root / "libraries"
            if libs_dir.is_dir():
                jars.extend(str(p) for p in libs_dir.rglob("*.jar"))

            fapi = fapi_jars[0]
            jars.append(str(fapi))
            with zipfile.ZipFile(fapi) as zf:
                for name in zf.namelist():
                    if name.startswith("META-INF/jars/") and name.endswith(".jar"):
                        target = cp_dir / Path(name).name
                        target.write_bytes(zf.read(name))
                        jars.append(str(target))

            cp_str = os.pathsep.join(jars)
            if os.name == "nt" or len(cp_str) > 8192:
                def _q(val: str) -> str:
                    return '"' + val.replace("\\", "/").replace('"', '\\"') + '"'

                argfile = tmp_p / "javac_args.txt"
                arg_lines = [
                    "-encoding", "UTF-8",
                    "-cp", _q(cp_str),
                    "-d", _q(str(cls_dir)),
                    *(_q(str(s)) for s in sources),
                ]
                argfile.write_text("\n".join(arg_lines) + "\n", encoding="utf-8")
                cmd = [javac, f"@{argfile}"]
            else:
                cmd = [
                    javac,
                    "-encoding", "UTF-8",
                    "-cp", cp_str,
                    "-d", str(cls_dir),
                    *(str(s) for s in sources),
                ]

            creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=60, creationflags=creationflags)
            if res.returncode != 0:
                if callable(log_cb):
                    err_line = [ln for ln in (res.stderr or res.stdout or "").strip().splitlines() if ln.strip()][:12]
                    log_cb(f"AstrenMize auto-build failed for MC {mc_version}: {' | '.join(err_line)}", "warn")
                return None

            fd, tmp_name = tempfile.mkstemp(prefix=f".{out_jar.name}.", suffix=".tmp", dir=target_cache)
            os.close(fd)
            tmp_jar = Path(tmp_name)
            try:
                with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                    for cls in cls_dir.rglob("*.class"):
                        zout.write(cls, cls.relative_to(cls_dir).as_posix())
                    for rfile in res_dir.rglob("*"):
                        if not rfile.is_file():
                            continue
                        rel = rfile.relative_to(res_dir).as_posix()
                        if rel == "astren_mize.mixins.json":
                            continue
                        if rel == "fabric.mod.json":
                            raw_mod = json.loads(rfile.read_text(encoding="utf-8").replace("${version}", MIZE_VERSION))
                            raw_mod.pop("mixins", None)
                            zout.writestr(rel, json.dumps(raw_mod, indent=2) + "\n")
                        elif rel in ("META-INF/mods.toml", "META-INF/neoforge.mods.toml"):
                            zout.writestr(rel, rfile.read_text(encoding="utf-8").replace("${version}", MIZE_VERSION))
                        else:
                            zout.write(rfile, rel)
                os.replace(tmp_jar, out_jar)
            finally:
                try:
                    tmp_jar.unlink(missing_ok=True)
                except OSError:
                    pass
            sig_file.write_text(fingerprint, encoding="utf-8")
            if callable(log_cb):
                log_cb(f"AstrenMize built & cached cleanly: {out_jar.name}", "info")
            return out_jar
    except Exception as exc:
        if callable(log_cb):
            log_cb(f"AstrenMize auto-build error: {exc}", "warn")
        return None


def resolve_mize_jar(mc_version: str, loader: str, cache_dir: Path | None = None) -> Path | None:
    """Locate a pre-built or locally cached AstrenMize JAR for the requested Minecraft version and loader."""
    loader_norm = (loader or "").strip().lower()
    if loader_norm == "quilt":
        loader_norm = "fabric"
    if loader_norm not in SUPPORTED_LOADERS:
        return None

    roots = [
        _repo_root() / "astren-mize" / "dist",
        _repo_root() / "astren-mize" / "build" / "libs",
        _repo_root() / "dist" / "mize",
    ]
    if cache_dir:
        roots.insert(0, Path(cache_dir))

    exact_pats = (
        f"astren-mize-{MIZE_VERSION}+{mc_version}-{loader_norm}",
        f"astren-mize-{mc_version}-{loader_norm}",
    )
    for r in roots:
        if not r.is_dir():
            continue
        for jar in sorted(r.glob("*.jar"), reverse=True):
            name = jar.name.lower()
            if any(p in name for p in exact_pats) and "sources" not in name:
                return jar
        for jar in sorted(r.glob("astren-mize*.jar"), reverse=True):
            name = jar.name.lower()
            if loader_norm in name and mc_version in name and "sources" not in name:
                return jar
    return None


def get_mize_status(game_dir: Path | str) -> dict[str, Any]:
    cfg = load_mize_config(game_dir)
    opts = cfg["optimizations"]
    enabled_count = sum(1 for v in opts.values() if v.get("enabled"))
    return {
        "ok": True,
        "version": MIZE_VERSION,
        "enabled": bool(cfg.get("enabled", True)),
        "activePreset": cfg.get("activePreset", "balanced"),
        "backdropTheme": cfg.get("backdropTheme", "ember_night"),
        "capePreset": cfg.get("capePreset", "ember_core"),
        "hostWorldE4mcPreferred": bool(cfg.get("hostWorldE4mcPreferred", True)),
        "customTitleScreen": bool(opts.get("custom_title_screen", {}).get("enabled", True)),
        "customWindowTitle": bool(opts.get("custom_window_title", {}).get("enabled", True)),
        "pauseQuickBar": bool(opts.get("pause_quick_bar", {}).get("enabled", True)),
        "enabledOptimizations": enabled_count,
        "totalOptimizations": len(opts),
        "lastServerIp": cfg.get("lastServerIp", ""),
        "lastServerName": cfg.get("lastServerName", ""),
        "themes": list(MIZE_THEMES),
        "capes": list(MIZE_CAPES),
        "presets": [{"id": k, "label": v["label"]} for k, v in MIZE_PRESETS.items()],
        "zeroServer": True,
        "zeroPaywall": True,
    }


def sync_mize_for_launch(
    game_dir: Path | str,
    mc_version: str,
    loader: str,
    *,
    enabled_override: bool | None = None,
    minecraft_dir: Path | str | None = None,
    java_path: str | Path | None = None,
    cache_dir: Path | None = None,
    log_cb: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    """Sync AstrenMize config and mod JAR (with on-demand local auto-build) into <game_dir>/mods/ before launching."""
    gdir = Path(game_dir)
    loader_norm = (loader or "").strip().lower()
    cfg = load_mize_config(gdir)
    enabled = cfg.get("enabled", True) if enabled_override is None else bool(enabled_override)

    mods_dir = gdir / "mods"
    if not enabled:
        removed = 0
        if mods_dir.is_dir():
            for old in mods_dir.glob("astren-mize*.jar"):
                try:
                    old.unlink()
                    removed += 1
                except OSError:
                    pass
        try:
            from launcher.ember_ui_pack import sync_ember_ui_pack
            sync_ember_ui_pack(gdir, enabled=False, log_cb=log_cb)
        except Exception:
            pass
        return {
            "active": False,
            "enabled": False,
            "supported": loader_norm in SUPPORTED_LOADERS,
            "removed": removed,
            "message": "AstrenMize disabled by user.",
        }

    # Always write fresh config so in-game AstrenMize matches Launcher UI choices
    save_mize_config(gdir, cfg)

    # Sync AstrenEmberUI resource pack so ALL vanilla menus (Singleplayer, Multiplayer,
    # Options, Resource Packs, Language, Pause, sliders, tabs, checkboxes, scrollbars)
    # render in the active Ember Slate theme.
    try:
        from launcher.ember_ui_pack import sync_ember_ui_pack
        theme_id = str(cfg.get("backdropTheme") or "ember_night")
        custom_ui_on = bool(cfg.get("optimizations", {}).get("custom_title_screen", {}).get("enabled", True))
        sync_ember_ui_pack(gdir, enabled=custom_ui_on, theme_id=theme_id, log_cb=log_cb)
    except Exception as exc:
        if log_cb:
            log_cb(f"AstrenEmberUI pack sync skipped: {exc}", "warn")

    if loader_norm not in SUPPORTED_LOADERS:
        return {
            "active": False,
            "enabled": True,
            "supported": False,
            "message": f"AstrenMize requires Fabric/Forge/NeoForge (loader={loader_norm or 'vanilla'}). Config saved.",
        }

    # Always check source SHA-256 fingerprint via auto_build_mize_jar FIRST so updated
    # Java sources automatically rebuild and replace any stale cached JAR.
    jar = None
    if loader_norm in {"fabric", "quilt"} and minecraft_dir:
        jar = auto_build_mize_jar(
            mc_version,
            loader_norm,
            gdir,
            minecraft_dir=minecraft_dir,
            java_path=java_path,
            cache_dir=cache_dir,
            log_cb=log_cb,
        )
    if not (jar and jar.is_file()):
        jar = resolve_mize_jar(mc_version, loader_norm, cache_dir=cache_dir)

    if jar and jar.is_file():
        mods_dir.mkdir(parents=True, exist_ok=True)
        for old in mods_dir.glob("astren-mize*.jar"):
            if old.name != jar.name:
                try:
                    old.unlink()
                except OSError:
                    pass
        target = mods_dir / jar.name
        need_copy = not target.is_file()
        if not need_copy:
            try:
                js, ts = jar.stat(), target.stat()
                if js.st_size != ts.st_size or js.st_mtime_ns != ts.st_mtime_ns:
                    need_copy = hashlib.sha256(target.read_bytes()).digest() != hashlib.sha256(jar.read_bytes()).digest()
            except OSError:
                need_copy = True
        if need_copy:
            shutil.copy2(jar, target)
        msg = f"AstrenMize v{MIZE_VERSION} synced ({jar.name}, preset={cfg['activePreset']}, theme={cfg['backdropTheme']})."
        if log_cb:
            log_cb(msg, "info")
        return {
            "active": True,
            "enabled": True,
            "supported": True,
            "jar": str(target),
            "preset": cfg["activePreset"],
            "theme": cfg["backdropTheme"],
            "cape": cfg["capePreset"],
            "message": msg,
        }

    return {
        "active": False,
        "enabled": True,
        "supported": True,
        "configSynced": True,
        "preset": cfg["activePreset"],
        "theme": cfg["backdropTheme"],
        "cape": cfg["capePreset"],
        "message": f"AstrenMize config synced (auto-build requires Fabric API + JDK javac for {mc_version}-{loader_norm}).",
    }
