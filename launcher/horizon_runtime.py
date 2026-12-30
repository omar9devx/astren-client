"""Experimental Horizon (Minecraft Java 26.4.1 rewritten in Rust) runtime adapter.

Provides:
- Official Horizon binary discovery & on-demand GitHub Releases download (zero bundling, LGPL-3.0 safe)
- Hardware-aware OS/wgpu/Rayon/options.txt performance tuning (no .hmod required)
- Secure session-file handoff (--session-file, mode 0600, zero tokens in argv)
- Official Horizon Mods Registry client (https://horizon-rust.github.io/horizon-mods/index.json)
  with SHA-256 verification and Zip-Slip safe installation.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import secrets
import shutil
import stat
import subprocess
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable

from launcher.platform_utils import is_linux, is_macos, is_windows
from launcher.rust_bridge import (
    rust_horizon_detect,
    rust_horizon_perf_env,
    rust_horizon_tune_options,
)
from launcher.validators import resolve_within_dir, validate_https_url, validate_safe_filename

HORIZON_LOADER_ID = "horizon"
HORIZON_TARGET_MC_VERSION = "26.4.1"
HORIZON_RELEASES_API = "https://api.github.com/repos/horizon-rust/horizon/releases/latest"
HORIZON_MODS_INDEX_URL = "https://horizon-rust.github.io/horizon-mods/index.json"
HORIZON_MODS_SITE_URL = "https://playhorizon.dev/mods"
HORIZON_USER_AGENT = "AstrenClient/1.0.0 (+https://github.com/omar9devx/astren-client)"

HORIZON_ALLOWED_HOSTS = frozenset({
    "horizon-rust.github.io",
    "github.com",
    "api.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "raw.githubusercontent.com",
    "dl.playhorizon.dev",
    "playhorizon.dev",
})

_MODS_INDEX_CACHE: dict[str, Any] = {"ts": 0.0, "items": []}
_MODS_CACHE_TTL_SEC = 300.0


def _http_get_json(url: str, timeout: int = 12) -> Any:
    validate_https_url(url, allowed_hosts=HORIZON_ALLOWED_HOSTS)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": HORIZON_USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _binary_names() -> tuple[str, str]:
    if is_windows():
        return ("horizon-client.exe", "horizon-prepare.exe")
    return ("horizon-client", "horizon-prepare")


def _clean_windows_path(raw: str) -> str:
    r"""Strip Windows \\?\ verbatim prefix (e.g. from Rust fs::canonicalize) so CreateProcessW & winreg work cleanly."""
    s = str(raw or "").strip()
    if s.startswith("\\\\?\\UNC\\"):
        return "\\\\" + s[8:]
    if s.startswith("\\\\?\\"):
        return s[4:]
    return s


def detect_horizon_install(runtimes_dir: Path | None = None) -> dict[str, Any]:
    """Detect an existing Horizon installation in AstrenClient runtimes, official install dirs, or PATH."""
    rust_res = rust_horizon_detect(runtimes_dir)
    if isinstance(rust_res, dict) and rust_res.get("installed"):
        bp = _clean_windows_path(str(rust_res.get("binary_path") or ""))
        pp = _clean_windows_path(str(rust_res.get("prepare_path") or ""))
        if bp and Path(bp).is_file():
            return {
                "installed": True,
                "binary_path": bp,
                "prepare_path": pp if (pp and Path(pp).is_file()) else "",
                "version": str(rust_res.get("version") or ""),
            }
    client_name, prepare_name = _binary_names()
    candidates: list[Path] = []

    if runtimes_dir is not None:
        hdir = Path(runtimes_dir) / "horizon"
        candidates.extend([
            hdir / "current" / client_name,
            hdir / client_name,
        ])
        if hdir.is_dir():
            for child in sorted(hdir.iterdir(), reverse=True):
                if child.is_dir():
                    candidates.append(child / client_name)
                    try:
                        for nested in sorted(child.rglob(client_name), reverse=True):
                            candidates.append(nested)
                    except OSError:
                        pass

    home = Path.home()
    if is_windows():
        local_app = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        candidates.extend([
            local_app / "Horizon" / "releases" / "current" / client_name,
            local_app / "Horizon" / client_name,
        ])
    else:
        candidates.extend([
            home / ".local" / "share" / "horizon" / "releases" / "current" / client_name,
            home / ".local" / "bin" / client_name,
        ])

    which_path = shutil.which(client_name)
    if which_path:
        candidates.append(Path(which_path))

    for cand in candidates:
        try:
            if cand.is_file():
                prep = cand.parent / prepare_name
                if not prep.is_file():
                    w_prep = shutil.which(prepare_name)
                    prep = Path(w_prep) if w_prep else Path("")
                return {
                    "installed": True,
                    "binary_path": str(cand.resolve()),
                    "prepare_path": str(prep.resolve()) if prep and prep.is_file() else "",
                    "version": cand.parent.name,
                }
        except OSError:
            continue

    return {
        "installed": False,
        "binary_path": "",
        "prepare_path": "",
        "version": "",
    }


def _select_platform_asset(assets: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Pick the official Horizon release archive matching the current OS and CPU architecture."""
    machine = platform.machine().lower()
    is_arm = any(tok in machine for tok in ("arm64", "aarch64"))
    arch_tokens = ("aarch64", "arm64") if is_arm else ("x86_64", "x64", "amd64")

    if is_windows():
        os_tokens = ("windows", "win")
        exts = (".zip",)
    elif is_macos():
        os_tokens = ("macos", "darwin", "apple")
        exts = (".tar.gz", ".tgz", ".zip")
    else:
        os_tokens = ("linux",)
        exts = (".tar.gz", ".tgz", ".zip")

    scored: list[tuple[int, dict[str, Any]]] = []
    for asset in assets:
        name = str(asset.get("name") or "").lower()
        url = str(asset.get("browser_download_url") or "")
        if not name or not url:
            continue
        if any(skip in name for skip in (".sha256", ".minisig", ".sig", "launcher", "server", "plain")):
            continue
        if not any(name.endswith(ext) for ext in exts):
            continue
        if not any(tok in name for tok in os_tokens):
            continue
        score = 10
        if any(tok in name for tok in arch_tokens):
            score += 20
        if "horizon" in name:
            score += 5
        scored.append((score, asset))

    if not scored:
        return None
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return scored[0][1]


def fetch_latest_horizon_release() -> dict[str, Any]:
    """Fetch latest official Horizon release metadata from GitHub Releases."""
    data = _http_get_json(HORIZON_RELEASES_API, timeout=15)
    assets = data.get("assets") if isinstance(data, dict) else []
    asset = _select_platform_asset(assets if isinstance(assets, list) else [])
    return {
        "tag": str(data.get("tag_name") or ""),
        "name": str(data.get("name") or ""),
        "html_url": str(data.get("html_url") or "https://github.com/horizon-rust/horizon/releases"),
        "asset_name": str(asset.get("name") or "") if asset else "",
        "download_url": str(asset.get("browser_download_url") or "") if asset else "",
        "size": int(asset.get("size") or 0) if asset else 0,
    }


def _safe_extract_archive(archive_path: Path, dest_dir: Path) -> None:
    """Safely extract .zip or .tar.gz while blocking Zip-Slip path traversal."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    lname = archive_path.name.lower()
    if lname.endswith(".zip"):
        with zipfile.ZipFile(archive_path, "r") as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                target = resolve_within_dir(dest_dir, member.filename)
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
    elif lname.endswith((".tar.gz", ".tgz")):
        with tarfile.open(archive_path, "r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                target = resolve_within_dir(dest_dir, member.name)
                target.parent.mkdir(parents=True, exist_ok=True)
                f = tf.extractfile(member)
                if f is not None:
                    with f, open(target, "wb") as dst:
                        shutil.copyfileobj(f, dst)
    else:
        raise ValueError(f"Unsupported Horizon archive format: {archive_path.name}")


def _parse_horizon_semver(tag: str) -> tuple[int, ...]:
    """Parse tags like 'v0.2.97' or '0.2.100' into comparable integer tuples."""
    cleaned = str(tag or "").strip().lstrip("vV")
    nums: list[int] = []
    for part in cleaned.split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        if not digits:
            break
        nums.append(int(digits))
    return tuple(nums)


def _read_installed_horizon_tag(found: dict[str, Any]) -> str:
    """Resolve the release tag of a detected Horizon install."""
    ver = str(found.get("version") or "").strip()
    bp = str(found.get("binary_path") or "").strip()
    if bp:
        try:
            parent = Path(bp).parent
            for cand in (parent, parent.parent):
                marker = cand / ".astren-horizon-version"
                if marker.is_file():
                    mval = marker.read_text(encoding="utf-8", errors="ignore").strip()
                    if mval:
                        return mval
        except OSError:
            pass
    if ver and _parse_horizon_semver(ver):
        return ver
    if bp:
        for part in reversed(Path(bp).parts):
            if part.startswith(("v", "V")) and _parse_horizon_semver(part):
                return part
    return ver


def ensure_horizon_installed(
    runtimes_dir: Path,
    progress_cb: Callable[[str], None] | None = None,
    auto_update: bool = True,
) -> dict[str, Any]:
    """Ensure the latest official Horizon release is installed locally (auto-updates when online)."""
    found = detect_horizon_install(runtimes_dir)
    if found["installed"] and not auto_update:
        return found

    if progress_cb:
        progress_cb("Checking latest Horizon (Rust) release from GitHub...")
    try:
        rel = fetch_latest_horizon_release()
    except Exception:
        # Offline / rate-limited fallback: keep using the installed binary if available
        if found["installed"]:
            return found
        raise

    latest_tag = re_safe_tag(rel.get("tag") or "latest")
    if found["installed"]:
        installed_tag = _read_installed_horizon_tag(found)
        if installed_tag:
            cur_v = _parse_horizon_semver(installed_tag)
            lat_v = _parse_horizon_semver(latest_tag)
            if installed_tag == latest_tag or (cur_v and lat_v and cur_v >= lat_v):
                return found
        if progress_cb:
            progress_cb(f"Updating Horizon {installed_tag or 'old'} -> {latest_tag}...")

    dl_url = rel.get("download_url") or ""
    if not dl_url:
        if found["installed"]:
            return found
        raise RuntimeError(
            "No official Horizon release archive matched this OS/architecture. "
            "Install Horizon from https://playhorizon.dev and AstrenClient will auto-detect it."
        )

    validate_https_url(dl_url, allowed_hosts=HORIZON_ALLOWED_HOSTS)
    tag = re_safe_tag(rel.get("tag") or "latest")
    target_root = Path(runtimes_dir) / "horizon" / tag
    archive_name = validate_safe_filename(rel.get("asset_name") or f"horizon-{tag}.zip")
    tmp_archive = Path(runtimes_dir) / "horizon" / f".dl-{archive_name}"
    tmp_archive.parent.mkdir(parents=True, exist_ok=True)

    if progress_cb:
        progress_cb(f"Downloading Horizon {tag}...")
    req = urllib.request.Request(dl_url, headers={"User-Agent": HORIZON_USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp_archive, "wb") as out:
        shutil.copyfileobj(resp, out)

    if progress_cb:
        progress_cb(f"Extracting Horizon {tag}...")
    _safe_extract_archive(tmp_archive, target_root)
    try:
        tmp_archive.unlink()
    except OSError:
        pass

    client_name, prepare_name = _binary_names()
    client_bin = next(target_root.rglob(client_name), None)
    if client_bin is None:
        raise RuntimeError(f"Extracted Horizon archive did not contain {client_name}.")
    prep_bin = next(target_root.rglob(prepare_name), None)
    if not is_windows():
        for b in (client_bin, prep_bin):
            if b and b.is_file():
                os.chmod(b, os.stat(b).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    try:
        (target_root / ".astren-horizon-version").write_text(tag, encoding="utf-8")
        (client_bin.parent / ".astren-horizon-version").write_text(tag, encoding="utf-8")
    except OSError:
        pass
    # Always return the freshly downloaded latest release binary (avoid lexicographical v0.2.97 > v0.2.100 sorting)
    return {
        "installed": True,
        "binary_path": _clean_windows_path(str(client_bin.resolve())),
        "prepare_path": _clean_windows_path(str(prep_bin.resolve())) if (prep_bin and prep_bin.is_file()) else "",
        "version": tag,
    }


def re_safe_tag(tag: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in (".", "-", "_") else "_" for ch in str(tag or "").strip())
    return cleaned or "latest"


def build_horizon_performance_env(
    config: Any,
    *,
    cpu_cores: int | None = None,
    target_os: str | None = None,
) -> tuple[dict[str, str], list[str]]:
    """Build hardware-tuned environment variables for Horizon's Rust + wgpu engine."""
    cores = max(1, int(cpu_cores if cpu_cores is not None else (os.cpu_count() or 4)))
    os_kind = target_os or ("windows" if is_windows() else ("macos" if is_macos() else "linux"))
    disable_vsync_cfg = bool(config.get("optimization.disable_vsync", True)) if config is not None else True
    discrete_gpu_cfg = bool(config.get("optimization.linux_discrete_gpu", True)) if config is not None else True
    rust_env = rust_horizon_perf_env(os_kind, cores, disable_vsync=disable_vsync_cfg, discrete_gpu=discrete_gpu_cfg)
    if isinstance(rust_env, dict) and isinstance(rust_env.get("env"), dict):
        return {str(k): str(v) for k, v in rust_env["env"].items()}, [str(b) for b in (rust_env.get("boosts") or [])]
    rayon_threads = max(2, cores - 1) if cores >= 4 else cores

    env: dict[str, str] = {
        "WGPU_POWER_PREF": "high",
        "RAYON_NUM_THREADS": str(rayon_threads),
        "RUST_LOG": "warn",
    }
    boosts = [f"wgpu:high-perf", f"rayon:{rayon_threads}t"]

    disable_vsync = bool(config.get("optimization.disable_vsync", True)) if config is not None else True
    discrete_gpu = bool(config.get("optimization.linux_discrete_gpu", True)) if config is not None else True

    if os_kind == "linux":
        env["MESA_GLSL_CACHE_DISABLE"] = "0"
        env["MESA_SHADER_CACHE_MAX_SIZE"] = "2G"
        env["RADV_PERFTEST"] = "gpl"
        env["__GL_MaxFramesAllowed"] = "1"
        if discrete_gpu:
            env["DRI_PRIME"] = "1"
            env["__NV_PRIME_RENDER_OFFLOAD"] = "1"
            env["__GLX_VENDOR_LIBRARY_NAME"] = "nvidia"
            env["__VK_LAYER_NV_optimus"] = "NVIDIA_only"
            boosts.append("discrete-gpu")
        if disable_vsync:
            env["vblank_mode"] = "0"
            env["__GL_SYNC_TO_VBLANK"] = "0"
            boosts.append("no-vsync")
    elif os_kind == "windows":
        env["WGPU_BACKEND"] = "vulkan,dx12"
        env["DXGI_PRESENT_ALLOW_TEARING"] = "1"
        env["__GL_MaxFramesAllowed"] = "1"
        boosts.append("vulkan/dx12")
    elif os_kind == "macos":
        env["WGPU_BACKEND"] = "metal"
        env["MTL_HUD_ENABLED"] = "0"
        boosts.append("metal")

    return env, boosts


def tune_horizon_options_txt(
    game_dir: Path,
    *,
    total_ram_mb: int | None = None,
    cpu_cores: int | None = None,
    disable_vsync: bool = True,
) -> dict[str, str]:
    """Tune Horizon's vanilla-compatible options.txt for optimal FPS without overwriting user keybinds."""
    ram = int(total_ram_mb or 8192)
    cores = int(cpu_cores or (os.cpu_count() or 4))
    rust_tuned = rust_horizon_tune_options(game_dir, total_ram_mb=ram, cpu_cores=cores, disable_vsync=disable_vsync)
    if isinstance(rust_tuned, dict) and rust_tuned.get("ok") and isinstance(rust_tuned.get("applied"), dict):
        return {str(k): str(v) for k, v in rust_tuned["applied"].items()}

    if ram <= 4096 or cores <= 2:
        rd, sim_d, particles, shadows, clouds = "8", "6", "2", "false", "false"
    elif ram <= 8192 or cores <= 4:
        rd, sim_d, particles, shadows, clouds = "12", "8", "1", "false", "fast"
    elif ram <= 16384:
        rd, sim_d, particles, shadows, clouds = "16", "10", "1", "true", "fast"
    else:
        rd, sim_d, particles, shadows, clouds = "24", "12", "0", "true", "fancy"

    desired = {
        "renderDistance": rd,
        "simulationDistance": sim_d,
        "enableVsync": "false" if disable_vsync else "true",
        "maxFps": "260",
        "particles": particles,
        "entityShadows": shadows,
        "renderClouds": clouds,
        "mipmapLevels": "4",
        "bobView": "false",
    }

    opts_path = Path(game_dir) / "options.txt"
    opts_path.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, str] = {}
    order: list[str] = []
    if opts_path.is_file():
        for raw in opts_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if ":" in raw:
                k, v = raw.split(":", 1)
                k = k.strip()
                if k not in existing:
                    order.append(k)
                existing[k] = v.strip()

    applied: dict[str, str] = {}
    for k, v in desired.items():
        if k not in existing or k in ("enableVsync", "maxFps"):
            existing[k] = v
            if k not in order:
                order.append(k)
            applied[k] = v

    opts_path.write_text("\n".join(f"{k}:{existing[k]}" for k in order) + "\n", encoding="utf-8")
    return applied



def cleanup_stale_horizon_sessions(game_dir: Path, max_age_sec: float = 120.0) -> int:
    """Delete leftover Horizon session-*.json files older than max_age_sec."""
    sessions_dir = Path(game_dir) / "sessions"
    if not sessions_dir.is_dir():
        return 0
    now = time.time()
    removed = 0
    for sf in sessions_dir.glob("session-*.json"):
        try:
            if (now - sf.stat().st_mtime) >= max_age_sec:
                sf.unlink()
                removed += 1
        except OSError:
            continue
    return removed


def _is_valid_prepared_horizon_dir(path: Path) -> bool:
    """Return True when a directory contains prepared Horizon resources."""
    if not path.is_dir():
        return False
    if (path / "horizon-resources.json").is_file():
        return True
    if any(path.glob(".astren-prepared-*")):
        return True
    # Also accept official Horizon prepared output layout
    if (path / "assets" / "minecraft").is_dir() and (path / "data" / "minecraft").is_dir():
        return True
    return False


def find_prepared_horizon_resources(
    binary_path: str | Path = "",
    prepared_dir: str | Path | None = None,
) -> Path | None:
    """Locate an existing prepared Horizon resources directory across Astren and official paths."""
    candidates: list[Path] = []
    if prepared_dir:
        p = Path(prepared_dir)
        candidates.append(p)
        if p.parent.is_dir():
            candidates.extend(sorted(p.parent.glob("*"), reverse=True))

    clean_bin = _clean_windows_path(str(binary_path or ""))
    if clean_bin:
        bp = Path(clean_bin)
        for root in (bp.parent, bp.parent.parent):
            local_hc = root / ".local" / "horizon-client"
            if local_hc.is_dir():
                candidates.extend(sorted(local_hc.glob("*"), reverse=True))

    home = Path.home()
    if is_windows():
        local_app = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        for base in (local_app / "Horizon", local_app / "horizon-launcher"):
            if (base / ".local" / "horizon-client").is_dir():
                candidates.extend(sorted((base / ".local" / "horizon-client").glob("*"), reverse=True))
            if (base / "prepared").is_dir():
                candidates.append(base / "prepared")
            if (base / "prepared-resources").is_dir():
                candidates.extend(sorted((base / "prepared-resources").glob("*"), reverse=True))
    else:
        for base in (home / ".local" / "share" / "horizon", home / ".local" / "share" / "horizon-launcher"):
            if (base / ".local" / "horizon-client").is_dir():
                candidates.extend(sorted((base / ".local" / "horizon-client").glob("*"), reverse=True))
            if (base / "prepared").is_dir():
                candidates.append(base / "prepared")

    seen: set[str] = set()
    for cand in candidates:
        key = str(cand)
        if key in seen:
            continue
        seen.add(key)
        try:
            if _is_valid_prepared_horizon_dir(cand):
                return cand
        except OSError:
            continue
    return None


def _probe_horizon_prepare_out_flag(prepare_exe: str) -> str:
    """Detect whether horizon-prepare expects '--output' (newer) or '--out' (older)."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if is_windows() else 0
    try:
        r = subprocess.run(
            [prepare_exe, "--help"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=creationflags,
        )
        txt = (r.stdout or "") + "\n" + (r.stderr or "")
        if "--output" in txt:
            return "--output"
        if "--out" in txt:
            return "--out"
    except Exception:
        pass
    return ""


def _find_horizon_source_mc_version(minecraft_dir: Path) -> str | None:
    """Find a local Minecraft version JSON compatible with Horizon (26.3 for v0.2.97, 26.4.1+ for newer)."""
    preferred = ("26.3", HORIZON_TARGET_MC_VERSION, "26.4", "26.2", "26.1")
    versions_dir = Path(minecraft_dir) / "versions"
    if not versions_dir.is_dir():
        return None
    for ver in preferred:
        if (versions_dir / ver / f"{ver}.json").is_file():
            return ver
    return None


def ensure_horizon_resources_prepared(
    prepare_path: str | Path,
    minecraft_dir: Path,
    prepared_dir: Path,
    timeout: int = 180,
    binary_path: str | Path = "",
) -> Path | None:
    """Locate or generate prepared Horizon resources (horizon-resources.json) from local MC 26.3/26.4.1 files."""
    existing = find_prepared_horizon_resources(binary_path=binary_path, prepared_dir=prepared_dir)
    if existing is not None:
        return existing

    clean_prep = _clean_windows_path(str(prepare_path or ""))
    prep = Path(clean_prep) if clean_prep else Path("")
    if not clean_prep or not prep.is_file() or not Path(minecraft_dir).is_dir():
        return None

    source_mc = _find_horizon_source_mc_version(Path(minecraft_dir))
    if not source_mc:
        return None

    Path(prepared_dir).mkdir(parents=True, exist_ok=True)
    out_flag = _probe_horizon_prepare_out_flag(clean_prep)
    cmd = [clean_prep, "--prepare", "--minecraft-dir", str(minecraft_dir)]
    if out_flag:
        cmd.extend([out_flag, str(prepared_dir)])
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if is_windows() else 0
    proc = subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=creationflags,
    )
    if proc.returncode == 0:
        found = find_prepared_horizon_resources(binary_path=binary_path or prep, prepared_dir=prepared_dir)
        if found is not None:
            try:
                (found / f".astren-prepared-{source_mc}").write_text(str(int(time.time())), encoding="utf-8")
            except OSError:
                pass
            return found
    return None

def write_horizon_session_file(game_dir: Path, account: dict[str, Any]) -> Path:
    """Write a short-lived 0600 session JSON file for Horizon's --session-file handoff."""
    sessions_dir = Path(game_dir) / "sessions"
    sessions_dir.mkdir(parents=True, exist_ok=True)
    token_id = secrets.token_hex(12)
    session_path = sessions_dir / f"session-{token_id}.json"
    payload = {
        "name": str(account.get("username") or "Player"),
        "uuid": str(account.get("uuid") or ""),
        "access_token": str(account.get("access_token") or ""),
        "user_type": "msa",
        "xuid": str(account.get("xuid") or ""),
    }
    session_path.write_text(json.dumps(payload), encoding="utf-8")
    if not is_windows():
        os.chmod(session_path, 0o600)
    return session_path



def _probe_horizon_cli_options(binary_path: str) -> set[str] | None:
    """Detect CLI flags supported by the installed Horizon binary via --launch-api or --help.

    Returns None when the binary cannot be probed (e.g., synthetic path in tests).
    """
    bp = Path(binary_path)
    if not bp.is_file():
        return None
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if is_windows() else 0
    # 1. Newer Horizon builds implement --launch-api returning JSON with accepted options
    try:
        r = subprocess.run(
            [str(bp), "--launch-api"],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=creationflags,
        )
        if r.returncode == 0 and r.stdout.strip():
            data = json.loads(r.stdout.strip())
            if isinstance(data, dict):
                opts_raw = data.get("options") or data.get("flags") or []
                found: set[str] = set()
                if isinstance(opts_raw, list):
                    for item in opts_raw:
                        if isinstance(item, str) and item.startswith("-"):
                            found.add(item.split("=", 1)[0].split()[0])
                        elif isinstance(item, dict) and isinstance(item.get("name"), str):
                            found.add(item["name"].split("=", 1)[0].split()[0])
                elif isinstance(opts_raw, dict):
                    for k in opts_raw.keys():
                        if isinstance(k, str) and k.startswith("-"):
                            found.add(k)
                if found:
                    return found
    except Exception:
        pass
    # 2. Fallback: scan --help output (handles Horizon v0.2.x without --launch-api)
    try:
        r = subprocess.run(
            [str(bp), "--help"],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=creationflags,
        )
        text = (r.stdout or "") + "\n" + (r.stderr or "")
        found = set(re.findall(r"--[a-z][a-z0-9-]*", text))
        if found:
            return found
    except Exception:
        pass
    return set()


def build_horizon_launch_plan(
    *,
    binary_path: str,
    game_dir: Path,
    account: dict[str, Any],
    config: Any,
    prepared_resources_dir: Path | None = None,
    server_address: str = "",
    supported_options: set[str] | None = None,
) -> dict[str, Any]:
    """Assemble the full launch command, secure session handoff, and performance env for Horizon."""
    clean_bin = _clean_windows_path(str(binary_path or ""))
    if not clean_bin:
        raise FileNotFoundError(
            "Horizon binary path is empty. Re-install Horizon runtime or install it from https://playhorizon.dev."
        )
    gdir = Path(game_dir)
    gdir.mkdir(parents=True, exist_ok=True)
    cleanup_stale_horizon_sessions(gdir)

    # Probe accepted CLI flags so older builds (e.g. Horizon v0.2.97) never fail with "unknown option --game-dir".
    # engine.py already sets cwd=str(plan["game_dir"]), which is the game directory when --game-dir is absent.
    opts = supported_options if supported_options is not None else _probe_horizon_cli_options(clean_bin)

    cmd = [clean_bin]
    if opts is not None and "--game-dir" in opts:
        cmd.extend(["--game-dir", str(gdir)])
    if opts is not None and "--home" in opts:
        cmd.extend(["--home", str(gdir)])
    if prepared_resources_dir and Path(prepared_resources_dir).is_dir():
        if opts is None or "--resources" in opts:
            cmd.extend(["--resources", str(prepared_resources_dir)])

    acc_type = str(account.get("type") or "cracked").lower()
    username = str(account.get("username") or "Player")
    session_file = ""
    if acc_type == "microsoft" and account.get("access_token"):
        sf = write_horizon_session_file(gdir, account)
        session_file = str(sf)
        if opts is None or "--session-file" in opts:
            cmd.extend(["--session-file", session_file])
    else:
        if opts is None or "--name" in opts:
            cmd.extend(["--name", username])

    env_overrides, boosts = build_horizon_performance_env(config)
    env_overrides["HORIZON_HOME"] = str(gdir)
    tuned_opts = tune_horizon_options_txt(
        gdir,
        disable_vsync=bool(config.get("optimization.disable_vsync", True)) if config is not None else True,
    )

    return {
        "cmd": cmd,
        "game_dir": str(gdir),
        "launch_version": f"horizon-{HORIZON_TARGET_MC_VERSION}",
        "mc_version": HORIZON_TARGET_MC_VERSION,
        "loader": HORIZON_LOADER_ID,
        "username": username,
        "server": server_address,
        "session_file": session_file,
        "env_overrides": env_overrides,
        "boosts": boosts,
        "tuned_options": tuned_opts,
        "ram_mb": 0,
        "java_path": "",
        "is_horizon": True,
    }


def _normalize_horizon_mod_entry(entry: dict[str, Any], fallback_id: str = "") -> dict[str, Any]:
    """Normalize a raw horizon-mods index entry into AstrenClient's ModHub card schema."""
    pid = str(entry.get("id") or entry.get("slug") or fallback_id or "").strip()
    title = str(entry.get("name") or entry.get("title") or pid).strip()
    desc = str(entry.get("summary") or entry.get("description") or "").strip()
    kind = str(entry.get("kind") or entry.get("type") or "mod").lower()
    if kind in ("resource_pack", "resource-pack"):
        kind = "resourcepack"
    elif kind in ("shader_pack", "shader-pack", "hshader"):
        kind = "shader"
    elif kind in ("modpack", "hpack"):
        kind = "modpack"
    else:
        kind = "mod"

    versions = entry.get("versions") if isinstance(entry.get("versions"), list) else []
    latest = versions[0] if versions and isinstance(versions[0], dict) else {}
    dl_url = str(
        latest.get("url")
        or latest.get("download_url")
        or entry.get("download_url")
        or entry.get("url")
        or ""
    ).strip()
    filename = str(
        latest.get("filename")
        or latest.get("file")
        or entry.get("filename")
        or (dl_url.rsplit("/", 1)[-1] if dl_url else f"{pid}.hmod")
    ).strip()
    sha256 = str(latest.get("sha256") or entry.get("sha256") or "").strip()
    ver_num = str(latest.get("version") or entry.get("version") or "latest").strip()

    author = entry.get("author") or entry.get("authors") or "Horizon Community"
    if isinstance(author, list):
        author = ", ".join(str(a) for a in author[:3]) or "Horizon Community"

    tags = entry.get("tags") or entry.get("categories") or []
    if not isinstance(tags, list):
        tags = []

    return {
        "source": "horizon",
        "project_id": pid,
        "slug": pid,
        "title": title,
        "description": desc,
        "author": str(author),
        "icon_url": str(entry.get("icon_url") or entry.get("icon") or ""),
        "downloads": int(entry.get("downloads") or 0),
        "project_type": kind,
        "categories": [str(t) for t in tags[:6]],
        "loaders": ["horizon"],
        "versions": [HORIZON_TARGET_MC_VERSION],
        "latest_version": ver_num,
        "download_url": dl_url,
        "filename": filename,
        "sha256": sha256,
        "official": bool(entry.get("official", False)),
        "page_url": f"{HORIZON_MODS_SITE_URL}/{pid}" if pid else HORIZON_MODS_SITE_URL,
    }


def _parse_horizon_mods_index(raw: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict):
                norm = _normalize_horizon_mod_entry(entry)
                if norm["project_id"]:
                    items.append(norm)
    elif isinstance(raw, dict):
        container = raw.get("projects") or raw.get("mods") or raw.get("items") or raw.get("packages")
        if isinstance(container, list):
            for entry in container:
                if isinstance(entry, dict):
                    norm = _normalize_horizon_mod_entry(entry)
                    if norm["project_id"]:
                        items.append(norm)
        elif isinstance(container, dict):
            for k, entry in container.items():
                if isinstance(entry, dict):
                    norm = _normalize_horizon_mod_entry(entry, fallback_id=str(k))
                    if norm["project_id"]:
                        items.append(norm)
    return items


def search_horizon_mods(
    *,
    query: str = "",
    project_type: str = "all",
    category: str = "all",
    sort_by: str = "downloads",
    offset: int = 0,
    limit: int = 20,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Search the official reviewed Horizon mods registry (horizon-rust.github.io/horizon-mods/index.json)."""
    now = time.monotonic()
    error_msg = ""
    if force_refresh or not _MODS_INDEX_CACHE["items"] or (now - float(_MODS_INDEX_CACHE["ts"])) > _MODS_CACHE_TTL_SEC:
        try:
            raw = _http_get_json(HORIZON_MODS_INDEX_URL, timeout=12)
            _MODS_INDEX_CACHE["items"] = _parse_horizon_mods_index(raw)
            _MODS_INDEX_CACHE["ts"] = now
        except Exception as exc:
            error_msg = f"Could not reach official Horizon Mods Registry ({exc})."

    items = list(_MODS_INDEX_CACHE["items"])
    q = (query or "").strip().lower()
    if q:
        items = [
            it for it in items
            if q in it["title"].lower()
            or q in it["description"].lower()
            or q in it["project_id"].lower()
            or q in it["author"].lower()
            or any(q in c.lower() for c in it["categories"])
        ]

    pt = (project_type or "all").strip().lower()
    if pt not in ("", "all"):
        items = [it for it in items if it["project_type"] == pt]

    cat = (category or "all").strip().lower()
    if cat not in ("", "all"):
        items = [it for it in items if any(cat in c.lower() for c in it["categories"])]

    if sort_by == "name":
        items.sort(key=lambda it: it["title"].lower())
    else:
        items.sort(key=lambda it: (1 if it["official"] else 0, it["downloads"], it["title"].lower()), reverse=True)

    total = len(items)
    safe_offset = max(0, int(offset))
    safe_limit = max(1, min(100, int(limit)))
    page = items[safe_offset:safe_offset + safe_limit]

    return {
        "source": "horizon",
        "horizon_registry": True,
        "registry_url": HORIZON_MODS_SITE_URL,
        "items": page,
        "total": total,
        "requires_key": False,
        "error": error_msg,
    }


def install_horizon_mod(
    *,
    game_dir: Path,
    project_id: str,
    title: str,
    download_url: str,
    filename: str,
    expected_sha256: str = "",
    project_type: str = "mod",
) -> dict[str, Any]:
    """Download, SHA-256 verify, and install a Horizon mod/pack into the profile's directory."""
    validate_https_url(download_url, allowed_hosts=HORIZON_ALLOWED_HOSTS)
    safe_name = validate_safe_filename(filename or f"{project_id}.hmod")

    subdir_map = {
        "resourcepack": "resourcepacks",
        "shader": "shaderpacks",
        "modpack": "mods",
        "mod": "mods",
    }
    sub = subdir_map.get((project_type or "mod").lower(), "mods")
    target_dir = Path(game_dir) / sub
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = resolve_within_dir(target_dir, safe_name)

    req = urllib.request.Request(download_url, headers={"User-Agent": HORIZON_USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()

    actual_sha = hashlib.sha256(data).hexdigest().lower()
    if expected_sha256:
        exp = expected_sha256.strip().lower()
        if actual_sha != exp:
            raise ValueError(
                f"SHA-256 mismatch for Horizon package {safe_name}: expected {exp[:12]}..., got {actual_sha[:12]}..."
            )

    tmp = target_path.with_suffix(target_path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, target_path)

    return {
        "ok": True,
        "source": "horizon",
        "project_id": project_id,
        "title": title or project_id,
        "filename": safe_name,
        "path": str(target_path),
        "sha256": actual_sha,
        "size": len(data),
        "kind": project_type or "mod",
    }
