"""AstrenLaunch — Native Rust-First Minecraft 1.20+ Modded-Only Launch Engine (Phase 2).

Complete, zero-legacy replacement for `minecraft-launcher-lib`:
- Minecraft 1.20.0+ only (1.20.x, 1.21.x, 26.x+, and 23w12a+ snapshots).
- Modded-only: Vanilla is NEVER supported as a playable or installable loader
  (Fabric, Quilt, NeoForge, Forge only). Base MC client JAR & assets are managed
  strictly as internal `inheritsFrom` runtime dependencies.
- Rust-first (`astren-core` parallel worker pool + native `install_profile.json`
  processors + native launch command builder) with a 100% self-contained Python
  fallback so `minecraft-launcher-lib` is no longer required anywhere.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

from .download_manager import DownloadCancelledError
from .game_installer import resilient_fetch_json
from .rust_bridge import (
    rust_astren_launch_cmd,
    rust_astren_launch_info,
    rust_astren_launch_install,
    rust_astren_launch_plan,
    rust_astren_launch_verify,
    rust_build_launch_cmd,
)

ASTREN_LAUNCH_VERSION = "2.1.0-turbo"
MIN_SUPPORTED_MC_VERSION = "1.20"
SUPPORTED_MODDED_LOADERS: tuple[str, ...] = ("fabric", "quilt", "neoforge", "forge")
NATIVE_MODDED_LOADERS: tuple[str, ...] = ("fabric", "quilt", "neoforge", "forge")

NEOFORGE_VERSIONS_URL = "https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge"
NEOFORGE_LEGACY_1201_VERSIONS_URL = "https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/forge"
NEOFORGE_MAVEN_BASE = "https://maven.neoforged.net/releases"
FORGE_PROMOS_URLS = (
    "https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json",
    "https://bmclapi2.bangbang93.com/forge/promotions_slim.json",
)
FORGE_MAVEN_BASE = "https://maven.minecraftforge.net"


def is_supported_mc_version(mc_version: str) -> bool:
    """Return True only for Minecraft 1.20.0+ (1.20.x, 1.21.x, 26.x+, 23w12a+ snapshots)."""
    v = (mc_version or "").strip()
    if not v:
        return False
    m = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?", v)
    if m:
        major, minor = int(m.group(1)), int(m.group(2))
        return major >= 26 or (major == 1 and minor >= 20)
    m_snap = re.match(r"^(\d{2})w(\d{2})", v)
    if m_snap:
        yr, wk = int(m_snap.group(1)), int(m_snap.group(2))
        return yr > 23 or (yr == 23 and wk >= 12)
    return False


def validate_modded_loader(loader: str | None) -> str:
    """Enforce Astren Client's strict No-Vanilla policy and return normalized loader id."""
    clean = (loader or "").strip().lower()
    if clean in ("", "vanilla"):
        raise ValueError(
            "Astren Client is modded-only and does not support Vanilla. "
            "Choose Fabric, Quilt, NeoForge, or Forge."
        )
    if clean not in SUPPORTED_MODDED_LOADERS:
        raise ValueError(
            f"Unsupported loader '{loader}'. "
            f"AstrenLaunch supports modded loaders only: {', '.join(SUPPORTED_MODDED_LOADERS)}."
        )
    return clean


def validate_install_target(mc_version: str, loader: str | None) -> tuple[str, str]:
    """Validate both MC 1.20+ requirement and modded-only loader policy."""
    v = (mc_version or "").strip()
    if not is_supported_mc_version(v):
        raise ValueError(
            f"AstrenLaunch supports Minecraft {MIN_SUPPORTED_MC_VERSION}+ only (received '{mc_version}')."
        )
    clean_loader = validate_modded_loader(loader)
    return v, clean_loader


def maven_coord_to_relpath(coord: str) -> str | None:
    """Convert `group:artifact:version[:classifier][@ext]` to Maven relative path."""
    parts = coord.split(":")
    if len(parts) < 3:
        return None
    group = parts[0].replace(".", "/")
    artifact = parts[1]
    version_raw = parts[2]
    ext = "jar"
    if "@" in version_raw:
        version, ext = version_raw.split("@", 1)
    else:
        version = version_raw
    classifier = ""
    if len(parts) >= 4 and parts[3]:
        c_raw = parts[3]
        if "@" in c_raw:
            classifier, ext = c_raw.split("@", 1)
        else:
            classifier = c_raw
    fname = f"{artifact}-{version}-{classifier}.{ext}" if classifier else f"{artifact}-{version}.{ext}"
    return f"{group}/{artifact}/{version}/{fname}"


def _current_os_name() -> str:
    if os.name == "nt":
        return "windows"
    if sys.platform == "darwin":
        return "osx"
    return "linux"


def _current_arch_name() -> str:
    m = (platform.machine() or "").lower()
    if m in ("arm64", "aarch64"):
        return "arm64"
    if m in ("x86", "i386", "i686"):
        return "x86"
    return "x64"


def _rules_allow(rules: Any, features: dict[str, bool]) -> bool:
    if not isinstance(rules, list) or not rules:
        return True
    allowed = False
    cur_os = _current_os_name()
    cur_arch = _current_arch_name()
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        matched = True
        os_obj = rule.get("os")
        if isinstance(os_obj, dict):
            if os_obj.get("name") and os_obj.get("name") != cur_os:
                matched = False
            arch = os_obj.get("arch")
            if matched and arch:
                if arch == "x86" and cur_arch != "x86":
                    matched = False
                elif arch in ("x86_64", "x64", "amd64") and cur_arch != "x64":
                    matched = False
                elif arch in ("arm64", "aarch64") and cur_arch != "arm64":
                    matched = False
        feats = rule.get("features")
        if matched and isinstance(feats, dict):
            for k, expected in feats.items():
                if bool(features.get(k, False)) != bool(expected):
                    matched = False
                    break
        if matched:
            allowed = (rule.get("action") or "allow") == "allow"
    return allowed


def _file_sha1(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_file_valid(path: Path, expected_sha1: str = "") -> bool:
    if not path.is_file() or path.stat().st_size == 0:
        return False
    if expected_sha1 and len(expected_sha1) == 40:
        try:
            return _file_sha1(path).lower() == expected_sha1.lower()
        except OSError:
            return False
    return True


def _neoforge_prefix_for_mc(mc_version: str) -> str | None:
    m = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?", (mc_version or "").strip())
    if not m:
        return None
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    if major >= 26:
        return f"{major}.{minor}."
    if major == 1 and minor >= 20:
        return f"{minor}.{patch}."
    return None


def _resolve_neoforge_version_py(mc_version: str, pinned: str = "") -> str:
    if pinned and pinned.strip():
        p = pinned.strip()
        if mc_version.strip() == "1.20.1" and not p.startswith("1.20.1-"):
            return f"1.20.1-{p}"
        return p
    if mc_version.strip() == "1.20.1":
        data = resilient_fetch_json(NEOFORGE_LEGACY_1201_VERSIONS_URL, timeout=15)
        versions = data.get("versions") if isinstance(data, dict) else None
        if not isinstance(versions, list):
            raise RuntimeError("Malformed NeoForge 1.20.1 versions API response.")
        matches = [str(v) for v in versions if isinstance(v, str) and v.startswith("1.20.1-")]
        if not matches:
            raise ValueError("No NeoForge 1.20.1 build found.")
        return matches[-1]
    prefix = _neoforge_prefix_for_mc(mc_version)
    if not prefix:
        raise ValueError(f"Cannot derive NeoForge version prefix for Minecraft {mc_version}.")
    data = resilient_fetch_json(NEOFORGE_VERSIONS_URL, timeout=15)
    versions = data.get("versions") if isinstance(data, dict) else None
    if not isinstance(versions, list):
        raise RuntimeError("Malformed NeoForge versions API response.")
    matches = [str(v) for v in versions if isinstance(v, str) and v.startswith(prefix)]
    if not matches:
        raise ValueError(f"No NeoForge build found for Minecraft {mc_version}.")
    stable = [v for v in matches if "beta" not in v and "alpha" not in v]
    return stable[-1] if stable else matches[-1]


def _resolve_forge_version_py(mc_version: str, pinned: str = "") -> str:
    if pinned and pinned.strip():
        p = pinned.strip()
        return p if p.startswith(f"{mc_version}-") else f"{mc_version}-{p}"
    data = None
    last_err: Exception | None = None
    for url in FORGE_PROMOS_URLS:
        try:
            data = resilient_fetch_json(url, timeout=15)
            if isinstance(data, dict) and isinstance(data.get("promos"), dict):
                break
        except Exception as exc:
            last_err = exc
    if not isinstance(data, dict) or not isinstance(data.get("promos"), dict):
        raise RuntimeError(f"Failed fetching Forge promotions: {last_err}")
    promos = data["promos"]
    fv = promos.get(f"{mc_version}-recommended") or promos.get(f"{mc_version}-latest")
    if not fv:
        raise ValueError(f"No Forge build found for Minecraft {mc_version}.")
    return f"{mc_version}-{fv}"


def _read_jar_main_class(jar_path: Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        raw = zf.read("META-INF/MANIFEST.MF").decode("utf-8", errors="replace")
    for line in raw.splitlines():
        if line.strip().startswith("Main-Class:"):
            mc = line.split(":", 1)[1].strip()
            if mc:
                return mc
    raise RuntimeError(f"No Main-Class entry found in {jar_path.name}")


def _resolve_processor_token(raw: str, data_map: dict[str, str], libs_root: Path) -> str:
    s = raw
    for k, v in data_map.items():
        pat = f"{{{k}}}"
        if pat in s:
            s = s.replace(pat, v)
    if s.startswith("[") and s.endswith("]") and len(s) > 2:
        rel = maven_coord_to_relpath(s[1:-1])
        if rel:
            return str(libs_root / Path(rel))
    if s.startswith("'") and s.endswith("'") and len(s) >= 2:
        return s[1:-1]
    return s


def build_launch_command_python(
    minecraft_dir: Path | str,
    version_id: str,
    options: dict[str, Any],
) -> list[str]:
    """Pure-Python 1.20+ modded-only Minecraft launch command builder (zero mll)."""
    mc_dir = Path(minecraft_dir)
    chain: list[dict[str, Any]] = []
    visited: set[str] = set()
    cur = version_id
    for _ in range(8):
        if cur in visited:
            raise RuntimeError(f"Cyclic inheritsFrom detected at {cur}")
        visited.add(cur)
        jpath = mc_dir / "versions" / cur / f"{cur}.json"
        if not jpath.is_file():
            raise FileNotFoundError(f"Missing version JSON: {jpath}")
        data = json.loads(jpath.read_text(encoding="utf-8"))
        chain.append(data)
        parent = str(data.get("inheritsFrom") or "").strip()
        if parent:
            cur = parent
        else:
            break

    if len(chain) < 2:
        raise ValueError(
            f"Version '{version_id}' has no mod loader (Vanilla is not supported by AstrenLaunch)."
        )
    base_id = str(chain[-1].get("id") or "")
    if not is_supported_mc_version(base_id):
        raise ValueError(f"Base Minecraft version '{base_id}' is below 1.20 and unsupported.")

    chain.reverse()  # parent base first, child loader last

    qp_path = str(options.get("quickPlayPath") or "")
    qp_sp = str(options.get("quickPlaySingleplayer") or "")
    qp_mp = str(options.get("quickPlayMultiplayer") or "")
    qp_realms = str(options.get("quickPlayRealms") or "")
    features = {
        "has_custom_resolution": bool(options.get("customResolution")),
        "is_demo_user": False,
        "has_quick_plays_support": bool(qp_path),
        "is_quick_play_singleplayer": bool(qp_sp),
        "is_quick_play_multiplayer": bool(qp_mp),
        "is_quick_play_realms": bool(qp_realms),
    }
    libs_root = mc_dir / "libraries"
    seen_ga: set[str] = set()
    cp_entries: list[str] = []
    seen_cp: set[str] = set()

    for ver in reversed(chain):
        for lib in ver.get("libraries") or []:
            if not isinstance(lib, dict) or not _rules_allow(lib.get("rules"), features):
                continue
            name = str(lib.get("name") or "")
            if name:
                segs = name.split(":")
                if len(segs) >= 2:
                    ga = f"{segs[0]}:{segs[1]}:{segs[3]}" if len(segs) >= 4 else f"{segs[0]}:{segs[1]}"
                    if ga in seen_ga:
                        continue
                    seen_ga.add(ga)
            rel = (
                ((lib.get("downloads") or {}).get("artifact") or {}).get("path")
                or (maven_coord_to_relpath(name) if name else None)
            )
            if rel:
                p = str(libs_root / Path(rel))
                if p not in seen_cp:
                    seen_cp.add(p)
                    cp_entries.append(p)

    main_class = ""
    asset_index = ""
    version_type = "release"
    jar_name = str(chain[0].get("id") or version_id)
    for ver in chain:
        if ver.get("mainClass"):
            main_class = str(ver["mainClass"])
        ai = (ver.get("assetIndex") or {}).get("id") or ver.get("assets")
        if ai:
            asset_index = str(ai)
        if ver.get("type"):
            version_type = str(ver["type"])
        if ver.get("jar"):
            jar_name = str(ver["jar"])

    client_jar = mc_dir / "versions" / jar_name / f"{jar_name}.jar"
    if str(client_jar) not in seen_cp:
        cp_entries.append(str(client_jar))

    cp_sep = ";" if os.name == "nt" else ":"
    natives_dir = mc_dir / "versions" / version_id / "natives"
    natives_dir.mkdir(parents=True, exist_ok=True)

    variables = {
        "auth_player_name": str(options.get("username") or "Player"),
        "version_name": str(version_id),
        "game_directory": str(options.get("gameDirectory") or mc_dir),
        "assets_root": str(mc_dir / "assets"),
        "assets_index_name": asset_index,
        "auth_uuid": str(options.get("uuid") or "00000000000000000000000000000000"),
        "auth_access_token": str(options.get("token") or "0"),
        "user_type": str(options.get("userType") or "msa"),
        "version_type": version_type,
        "natives_directory": str(natives_dir),
        "launcher_name": str(options.get("launcherName") or "vanilla"),
        "launcher_version": str(options.get("launcherVersion") or "1.0.0"),
        "classpath": cp_sep.join(cp_entries),
        "classpath_separator": cp_sep,
        "library_directory": str(libs_root),
        "resolution_width": str(options.get("resolutionWidth") or "1280"),
        "resolution_height": str(options.get("resolutionHeight") or "720"),
        "clientid": str(options.get("clientId") or ""),
        "auth_xuid": str(options.get("xuid") or ""),
        "quickPlayPath": qp_path,
        "quickPlaySingleplayer": qp_sp,
        "quickPlayMultiplayer": qp_mp,
        "quickPlayRealms": qp_realms,
    }

    def _sub(text: str) -> str:
        out = text
        for k, v in variables.items():
            tok = f"${{{k}}}"
            if tok in out:
                out = out.replace(tok, v)
        return out

    def _collect(arr: Any, dest: list[str]) -> None:
        if not isinstance(arr, list):
            return
        for item in arr:
            if isinstance(item, str):
                dest.append(_sub(item))
            elif isinstance(item, dict) and _rules_allow(item.get("rules"), features):
                val = item.get("value")
                if isinstance(val, str):
                    dest.append(_sub(val))
                elif isinstance(val, list):
                    for s in val:
                        if isinstance(s, str):
                            dest.append(_sub(s))

    java_exe = str(options.get("executablePath") or "java")
    cmd: list[str] = [java_exe]
    for a in options.get("jvmArguments") or []:
        if isinstance(a, str) and a:
            cmd.append(a)

    jvm_args_json: list[str] = []
    game_args_json: list[str] = []
    for ver in chain:
        args_obj = ver.get("arguments")
        if isinstance(args_obj, dict):
            _collect(args_obj.get("jvm"), jvm_args_json)
            _collect(args_obj.get("game"), game_args_json)

    # Inject logging.client (log4j2.xml) JVM arg if configured & present on disk
    log_cfg_arg = ""
    for ver in chain:
        l_client = (ver.get("logging") or {}).get("client")
        if isinstance(l_client, dict):
            arg_tmpl = str(l_client.get("argument") or "")
            fid = str((l_client.get("file") or {}).get("id") or "")
            if arg_tmpl and fid:
                lpath = mc_dir / "assets" / "log_configs" / fid
                if lpath.is_file():
                    log_cfg_arg = arg_tmpl.replace("${path}", str(lpath))
    if log_cfg_arg and not any(a.startswith("-Dlog4j.configurationFile=") for a in cmd):
        cmd.append(log_cfg_arg)

    cmd.extend(jvm_args_json)
    if sys.platform == "darwin" and "-XstartOnFirstThread" not in cmd:
        cmd.append("-XstartOnFirstThread")
    cmd.append(main_class)
    cmd.extend(game_args_json)

    # Windows CreateProcessW 32,767-char guard: auto-emit Java @argfile
    total_len = sum(len(s) + 3 for s in cmd)
    if bool(options.get("useArgfile")) or (os.name == "nt" and total_len > 24000):
        argfile_path = mc_dir / "versions" / version_id / "astren-launch.argfile"
        argfile_path.parent.mkdir(parents=True, exist_ok=True)
        escaped_lines = [
            '"' + a.replace("\\", "\\\\").replace('"', '\\"') + '"'
            for a in cmd[1:]
        ]
        argfile_path.write_text("\n".join(escaped_lines), encoding="utf-8")
        return [java_exe, f"@{argfile_path}"]
    return cmd



_VERIFY_CACHE: dict[tuple[str, str], tuple[tuple[int, int], float, dict[str, Any]]] = {}
_VERIFY_CACHE_TTL_SEC = 300.0


def _auto_concurrency(requested: int = 0) -> int:
    if requested and requested > 0:
        return max(2, min(32, int(requested)))
    return max(8, min(24, (os.cpu_count() or 4) * 2))


def _version_json_fingerprint(mc_dir: Path, version_id: str) -> tuple[int, int] | None:
    jp = mc_dir / "versions" / version_id / f"{version_id}.json"
    try:
        st = jp.stat()
        return (int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return None


class AstrenLaunch:
    """Unified Phase 2 facade for AstrenLaunch (Rust-first with 100% pure-Python fallback, zero mll)."""

    def __init__(
        self,
        minecraft_dir: Path | str,
        log_fn: Callable[[str, str], None] | None = None,
        progress_fn: Callable[[str, int, int], None] | None = None,
    ) -> None:
        self.minecraft_dir = Path(minecraft_dir)
        self._log_fn = log_fn
        self._progress_fn = progress_fn

    def _log(self, msg: str, level: str = "info") -> None:
        if self._log_fn is not None:
            try:
                self._log_fn(msg, level)
            except Exception:
                pass

    def _progress(self, stage: str, current: int, total: int) -> None:
        if self._progress_fn is not None:
            try:
                self._progress_fn(stage, int(current), int(total))
            except Exception:
                pass

    def get_engine_info(self) -> dict[str, Any]:
        """Return AstrenLaunch capabilities (preferring live Rust astren-core report)."""
        native = rust_astren_launch_info()
        if isinstance(native, dict) and native.get("ok"):
            return {
                **native,
                "backend": "rust_native",
                "vanilla_supported": False,
                "minecraft_launcher_lib_required": False,
            }
        return {
            "ok": True,
            "engine": "AstrenLaunch",
            "version": ASTREN_LAUNCH_VERSION,
            "phase": 2,
            "backend": "python_turbo_fallback",
            "min_mc_version": MIN_SUPPORTED_MC_VERSION,
            "vanilla_supported": False,
            "minecraft_launcher_lib_required": False,
            "supported_loaders": list(SUPPORTED_MODDED_LOADERS),
            "native_loaders": list(NATIVE_MODDED_LOADERS),
        }

    def plan(
        self,
        mc_version: str,
        loader: str = "fabric",
        loader_version: str = "",
    ) -> dict[str, Any]:
        """Compute an installation plan via Rust astren-core."""
        v, ldr = validate_install_target(mc_version, loader)
        res = rust_astren_launch_plan(self.minecraft_dir, v, ldr, loader_version=loader_version)
        if isinstance(res, dict) and res.get("ok"):
            return res
        err = (res or {}).get("error") if isinstance(res, dict) else "astren-core binary unavailable"
        return {"ok": False, "mc_version": v, "loader": ldr, "error": err}

    def install_modded(
        self,
        mc_version: str,
        loader: str = "fabric",
        loader_version: str = "",
        concurrency: int = 0,
        task_id: str = "",
        java_exe: str = "",
        fallback_installer: Any | None = None,
        cancel_event: Any | None = None,
    ) -> str:
        """Install any modded MC 1.20+ profile (Fabric/Quilt/NeoForge/Forge) — Rust-first, zero mll."""
        v, ldr = validate_install_target(mc_version, loader)
        if ldr in ("neoforge", "forge") and not java_exe:
            raise ValueError(f"Installing {ldr.title()} requires a Java runtime path (java_exe).")

        self._log(f"[AstrenLaunch] Installing Minecraft {v} ({ldr.title()})...")

        def _on_progress(stage: str, cur: int, tot: int) -> None:
            self._progress(stage, cur, tot)

        rust_res = rust_astren_launch_install(
            mc_dir=self.minecraft_dir,
            mc_version=v,
            loader=ldr,
            loader_version=loader_version,
            concurrency=concurrency,
            java_exe=java_exe,
            progress_cb=_on_progress,
            cancel_event=cancel_event,
        )
        if isinstance(rust_res, dict) and rust_res.get("cancelled"):
            raise DownloadCancelledError("AstrenLaunch install cancelled by user.")
        if isinstance(rust_res, dict) and rust_res.get("ok") and rust_res.get("version_id"):
            vid = str(rust_res["version_id"])
            downloaded = int(rust_res.get("downloaded", 0))
            skipped = int(rust_res.get("skipped", 0))
            elapsed_ms = int(rust_res.get("elapsed_ms", 0))
            procs = int(rust_res.get("processors_run", 0))
            extra = f", {procs} processors" if procs else ""
            self._log(
                f"[AstrenLaunch/Rust] {vid} ready ({downloaded} downloaded, {skipped} cached{extra}, {elapsed_ms}ms)."
            )
            return vid

        if isinstance(rust_res, dict) and rust_res.get("error"):
            self._log(
                f"[AstrenLaunch] Native Rust install returned error ({rust_res['error']}); using Python fallback.",
                "warn",
            )

        if fallback_installer is None:
            raise RuntimeError(
                f"AstrenLaunch native binary unavailable and no fallback installer provided for {v} ({ldr})."
            )

        if ldr == "fabric":
            return str(fallback_installer.install_fabric(v, task_id=task_id, loader_version=loader_version or None))
        if ldr == "quilt":
            return str(fallback_installer.install_quilt(v, task_id=task_id, loader_version=loader_version or None))
        return self._install_neoforge_or_forge_python(
            mc_version=v,
            loader=ldr,
            loader_version=loader_version,
            java_exe=java_exe,
            task_id=task_id,
            fallback_installer=fallback_installer,
        )

    def _install_neoforge_or_forge_python(
        self,
        mc_version: str,
        loader: str,
        loader_version: str,
        java_exe: str,
        task_id: str,
        fallback_installer: Any,
    ) -> str:
        """Pure-Python NeoForge/Forge installer + install_profile.json processor runner (zero mll)."""
        # 1. Ensure base MC 1.20+ runtime (internal inheritsFrom dependency)
        fallback_installer.install_vanilla(mc_version, task_id=task_id)

        # 2. Resolve & download installer JAR
        if loader == "neoforge":
            nf_ver = _resolve_neoforge_version_py(mc_version, loader_version)
            if mc_version.strip() == "1.20.1":
                fname = f"forge-{nf_ver}-installer.jar"
                urls = [
                    f"{NEOFORGE_MAVEN_BASE}/net/neoforged/forge/{nf_ver}/{fname}",
                    f"https://bmclapi2.bangbang93.com/maven/net/neoforged/forge/{nf_ver}/{fname}",
                ]
            else:
                fname = f"neoforge-{nf_ver}-installer.jar"
                urls = [
                    f"{NEOFORGE_MAVEN_BASE}/net/neoforged/neoforge/{nf_ver}/{fname}",
                    f"https://bmclapi2.bangbang93.com/maven/net/neoforged/neoforge/{nf_ver}/{fname}",
                ]
        else:
            fg_ver = _resolve_forge_version_py(mc_version, loader_version)
            fname = f"forge-{fg_ver}-installer.jar"
            urls = [
                f"{FORGE_MAVEN_BASE}/net/minecraftforge/forge/{fg_ver}/{fname}",
                f"https://bmclapi2.bangbang93.com/maven/net/minecraftforge/forge/{fg_ver}/{fname}",
            ]

        cache_dir = self.minecraft_dir / "cache" / "astren_launch"
        cache_dir.mkdir(parents=True, exist_ok=True)
        installer_jar = cache_dir / fname

        self._progress(f"Downloading {loader.title()} installer...", 35, 100)
        dl_res = fallback_installer.downloads.download_batch_parallel(
            task_id,
            [{"url": urls[0], "urls": urls, "dest": str(installer_jar)}],
            workers=1,
            stage_prefix=f"Downloading {loader.title()} installer",
        )
        if int(dl_res.get("failed") or 0) > 0 or not installer_jar.is_file():
            raise RuntimeError(f"Failed downloading {loader.title()} installer JAR ({fname}).")

        # 3. Extract install_profile.json, version.json, and bundled maven/ artifacts
        libs_root = self.minecraft_dir / "libraries"
        with zipfile.ZipFile(installer_jar, "r") as zf:
            install_profile = json.loads(zf.read("install_profile.json").decode("utf-8"))
            vjson_name = str(install_profile.get("json") or "/version.json").lstrip("/")
            version_json = json.loads(zf.read(vjson_name).decode("utf-8"))
            for info in zf.infolist():
                if info.is_dir():
                    continue
                if info.filename.startswith("maven/") and ".." not in info.filename:
                    rel = info.filename[len("maven/"):]
                    dest = libs_root / Path(rel)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(zf.read(info.filename))

        version_id = str(version_json.get("id") or "")
        if not version_id:
            raise RuntimeError(f"{loader.title()} installer version.json missing 'id'.")

        v_dir = self.minecraft_dir / "versions" / version_id
        v_dir.mkdir(parents=True, exist_ok=True)
        (v_dir / f"{version_id}.json").write_text(json.dumps(version_json, indent=2), encoding="utf-8")

        # 4. Download install_profile.json + version.json libraries in parallel
        lib_items: list[dict[str, Any]] = []
        seen_dests: set[str] = set()
        for src_obj in (install_profile, version_json):
            for lib in src_obj.get("libraries") or []:
                if not isinstance(lib, dict) or not _rules_allow(lib.get("rules"), {}):
                    continue
                art = (lib.get("downloads") or {}).get("artifact")
                # Forge/NeoForge mark locally bundled or processor-generated jars with artifact.url == ""
                if isinstance(art, dict) and "url" in art and str(art.get("url") or "") == "":
                    continue
                art = art if isinstance(art, dict) else {}
                rel = art.get("path") or (maven_coord_to_relpath(str(lib.get("name") or "")) or "")
                url = str(art.get("url") or "")
                if not rel:
                    continue
                dest = libs_root / Path(rel)
                if str(dest) in seen_dests:
                    continue
                if _is_file_valid(dest, str(art.get("sha1") or "")):
                    seen_dests.add(str(dest))
                    continue
                if not url:
                    base = str(lib.get("url") or "https://libraries.minecraft.net/").rstrip("/")
                    url = f"{base}/{rel}"
                seen_dests.add(str(dest))
                lib_items.append({
                    "url": url,
                    "dest": str(dest),
                    "sha1": str(art.get("sha1") or ""),
                    "size": int(art.get("size") or 0),
                })

        if lib_items:
            # LPT (Longest-Processing-Time-First): schedule largest JARs first to eliminate tail latency
            lib_items.sort(key=lambda item: int(item.get("size") or 0), reverse=True)
            self._progress(f"Downloading {loader.title()} libraries...", 55, 100)
            res = fallback_installer.downloads.download_batch_parallel(
                task_id,
                lib_items,
                workers=_auto_concurrency(),
                stage_prefix=f"Downloading {loader.title()} libraries",
            )
            if int(res.get("failed") or 0) > 0:
                raise RuntimeError(f"Failed downloading {res['failed']} {loader.title()} libraries.")

        # 5. Execute install_profile.json client processors via Java
        self._run_processors_python(install_profile, installer_jar, mc_version, java_exe)
        return version_id

    def _run_processors_python(
        self,
        install_profile: dict[str, Any],
        installer_jar: Path,
        mc_version: str,
        java_exe: str,
    ) -> int:
        processors = install_profile.get("processors") or []
        if not processors:
            return 0
        libs_root = self.minecraft_dir / "libraries"
        client_jar = self.minecraft_dir / "versions" / mc_version / f"{mc_version}.jar"
        work_tmp = self.minecraft_dir / "cache" / "astren_launch" / "proc_data"
        work_tmp.mkdir(parents=True, exist_ok=True)

        data_map: dict[str, str] = {
            "SIDE": "client",
            "MINECRAFT_JAR": str(client_jar),
            "MINECRAFT_VERSION": mc_version,
            "ROOT": str(self.minecraft_dir),
            "INSTALLER": str(installer_jar),
            "LIBRARY_DIR": str(libs_root),
        }

        raw_non_zip_data: list[tuple[str, str]] = []
        with zipfile.ZipFile(installer_jar, "r") as zf:
            for key, entry in (install_profile.get("data") or {}).items():
                if not isinstance(entry, dict):
                    continue
                raw_val = str(entry.get("client") or "")
                if not raw_val:
                    continue
                if raw_val.startswith("/"):
                    zname = raw_val.lstrip("/")
                    dest = work_tmp / Path(zname)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(zf.read(zname))
                    data_map[key] = str(dest)
                else:
                    raw_non_zip_data.append((key, raw_val))
                    data_map[key] = _resolve_processor_token(raw_val, data_map, libs_root)
        # Multi-pass resolution for inter-dependent {KEY} references regardless of dict order
        for _ in range(3):
            changed = False
            for key, _raw in raw_non_zip_data:
                cur = data_map.get(key, "")
                if "{" in cur and "}" in cur:
                    nxt = _resolve_processor_token(cur, data_map, libs_root)
                    if nxt != cur:
                        data_map[key] = nxt
                        changed = True
            if not changed:
                break

        cp_sep = ";" if os.name == "nt" else ":"
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        executed = 0
        total = len(processors)

        for idx, proc in enumerate(processors):
            sides = proc.get("sides")
            if isinstance(sides, list) and "client" not in sides:
                continue
            outputs = proc.get("outputs") or {}
            if outputs and all(
                _is_file_valid(
                    Path(_resolve_processor_token(k, data_map, libs_root)),
                    _resolve_processor_token(str(v), data_map, libs_root),
                )
                for k, v in outputs.items()
            ):
                continue

            jar_rel = maven_coord_to_relpath(str(proc.get("jar") or ""))
            if not jar_rel:
                raise RuntimeError(f"Processor #{idx} has invalid jar coordinate.")
            jar_path = libs_root / Path(jar_rel)
            main_class = _read_jar_main_class(jar_path)

            cp_parts = [str(jar_path)]
            for coord in proc.get("classpath") or []:
                rel = maven_coord_to_relpath(str(coord))
                if rel:
                    cp_parts.append(str(libs_root / Path(rel)))

            proc_args = [_resolve_processor_token(str(a), data_map, libs_root) for a in proc.get("args") or []]
            self._progress(f"Running processor {idx + 1}/{total}...", 70 + int((idx + 1) * 25 / max(1, total)), 100)
            res = subprocess.run(
                [java_exe, "-cp", cp_sep.join(cp_parts), main_class, *proc_args],
                capture_output=True,
                text=True,
                creationflags=creationflags,
                timeout=300,
            )
            if res.returncode != 0:
                raise RuntimeError(
                    f"Processor {main_class} failed (exit {res.returncode}): {(res.stderr or res.stdout).strip()}"
                )
            for k, v in outputs.items():
                out_p = Path(_resolve_processor_token(k, data_map, libs_root))
                exp_sha = _resolve_processor_token(str(v), data_map, libs_root)
                if not _is_file_valid(out_p, exp_sha):
                    raise RuntimeError(f"Processor {main_class} output check failed for {out_p}")
            executed += 1

        return executed

    def verify_installation(self, version_id: str, force: bool = False) -> dict[str, Any] | None:
        """Run multi-core parallel SHA-1 verification via Rust with O(1) mtime/size fingerprint caching."""
        cache_key = (str(self.minecraft_dir.resolve()), str(version_id))
        fp = _version_json_fingerprint(self.minecraft_dir, version_id)
        now = time.monotonic()
        if not force and fp is not None:
            cached = _VERIFY_CACHE.get(cache_key)
            if cached is not None and cached[0] == fp and (now - cached[1]) < _VERIFY_CACHE_TTL_SEC:
                return {**cached[2], "cached": True}
        res = rust_astren_launch_verify(self.minecraft_dir, version_id)
        if isinstance(res, dict) and res.get("ok") and fp is not None:
            _VERIFY_CACHE[cache_key] = (fp, now, dict(res))
        return res

    def build_launch_command(
        self,
        payload: dict[str, Any],
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Build the Java launch argv via AstrenLaunch Rust engine, with pure-Python fallback (zero mll)."""
        res = rust_astren_launch_cmd(payload)
        if isinstance(res, dict) and res.get("ok") and res.get("cmd") and not res.get("missing_libs"):
            return res
        legacy = rust_build_launch_cmd(payload)
        if isinstance(legacy, dict) and legacy.get("ok") and legacy.get("cmd") and not legacy.get("missing_libs"):
            return legacy
        if options is not None:
            cmd = build_launch_command_python(
                self.minecraft_dir,
                str(payload.get("version_id") or ""),
                options,
            )
            return {"ok": True, "engine": "AstrenLaunch-Python", "cmd": cmd, "missing_libs": []}
        return None
