"""FPS-PERF v1.2 — Fast, GPU-Aware Automatic Startup Performance Engine for AstrenClient.

Runs a fast (<100ms) hardware & GPU probe automatically every time AstrenClient starts:
- Benchmarks CPU single/multi-core speed (via native Rust core when available, else warmed-up Python)
- Probes total/available RAM natively on Windows (GlobalMemoryStatusEx), macOS (sysctl), and Linux (/proc/meminfo)
- Detects GPU capability (including legacy Kepler/Maxwell/Quadro K-M/integrated GPUs)
- Automatically selects the optimal performance mode (low_end / balanced / max_fps),
  syncs AstrenMize preset, and applies non-destructive GPU-adaptive options.txt clamps.

SAFETY INVARIANT:
- By default (`fps_perf.can_edit_mods = False`), FPS-PERF ONLY switches modes/presets/options.
  It NEVER installs, removes, or disables any files inside the instance's `mods/` folder.
- Mods are only modified if the user explicitly enables "FPS-PERF can edit mods" in Settings.
"""
from __future__ import annotations

import ctypes
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


def _cpu_micro_bench() -> tuple[float, str]:
    """Run a fast (~15-35ms) calibrated compute benchmark. Returns (score_0_100, backend)."""
    try:
        from launcher.rust_bridge import rust_bench_cpu_quick
        res = rust_bench_cpu_quick(iterations=250_000)
        if isinstance(res, dict) and res.get("ok") and res.get("elapsed_ms", 0) > 0:
            ms = float(res["elapsed_ms"])
            # Faster elapsed time -> higher score (typical native range 1ms..40ms)
            score = max(10.0, min(100.0, 100.0 - (ms - 2.0) * 2.2))
            return round(score, 1), "rust"
    except Exception:
        pass

    # Brief warm-up pass to avoid cold startup CPU frequency-scaling jitter
    warm = 0
    for i in range(1, 4_000):
        warm = (warm + i) ^ (i >> 1)

    t0 = time.perf_counter()
    # Phase 1: fast ALU hash mix
    acc = warm & 0xFF
    for i in range(1, 64_000):
        acc = (acc + (i * 2654435761 & 0xFFFF)) ^ (i >> 2)
    # Phase 2: L1/L2 cache-stride throughput probe (models chunk/entity cache locality)
    buf = bytearray(32768)
    mv = memoryview(buf)
    for j in range(0, 32768, 64):
        mv[j] = (acc + j) & 0xFF
    acc ^= sum(buf[::64])
    elapsed_ms = max(0.4, (time.perf_counter() - t0) * 1000.0)
    score = max(10.0, min(100.0, 108.0 - elapsed_ms * 3.6))
    _ = acc
    return round(score, 1), "python"


def _probe_memory_gb() -> tuple[float, float]:
    """Return (total_gb, available_gb) with native Windows/macOS/Linux fallbacks."""
    try:
        import psutil  # type: ignore[import-not-found]
        vm = psutil.virtual_memory()
        return round(vm.total / (1024 ** 3), 2), round(vm.available / (1024 ** 3), 2)
    except Exception:
        pass

    # Native Windows fallback via GlobalMemoryStatusEx (zero dependencies, <0.2ms)
    if sys.platform == "win32":
        try:
            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
                tot = stat.ullTotalPhys / (1024 ** 3)
                avail = stat.ullAvailPhys / (1024 ** 3)
                if tot > 0:
                    return round(tot, 2), round(avail, 2)
        except Exception:
            pass

    # Native macOS fallback via sysctl hw.memsize
    if sys.platform == "darwin":
        try:
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True, timeout=1.5).strip()
            tot_bytes = int(out)
            tot = tot_bytes / (1024 ** 3)
            if tot > 0:
                return round(tot, 2), round(tot * 0.55, 2)
        except Exception:
            pass

    # Native Linux fallback via /proc/meminfo
    try:
        if Path("/proc/meminfo").is_file():
            info: dict[str, int] = {}
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                parts = line.split(":")
                if len(parts) == 2:
                    num = parts[1].strip().split()[0]
                    if num.isdigit():
                        info[parts[0].strip()] = int(num)
            tot = info.get("MemTotal", 8 * 1024 * 1024) / (1024 * 1024)
            avail = info.get("MemAvailable", tot * 0.5 * 1024 * 1024) / (1024 * 1024)
            return round(tot, 2), round(avail, 2)
    except Exception:
        pass
    return 8.0, 4.0


def _classify_mode(
    composite_score: float,
    total_ram_gb: float,
    cpu_threads: int,
    *,
    legacy_gpu: bool = False,
) -> tuple[str, str, str]:
    """Map hardware + GPU score to (fps_perf_mode, mize_preset, hardware_tier)."""
    if legacy_gpu:
        return "low_end", "ultra_low_end", "low"
    if total_ram_gb <= 4.5 or cpu_threads <= 2 or composite_score < 38.0:
        return "low_end", "ultra_low_end", "low"
    if total_ram_gb >= 15.5 and cpu_threads >= 8 and composite_score >= 58.0:
        return "max_fps", "competitive", "high"
    if total_ram_gb <= 8.5 or cpu_threads <= 4 or composite_score < 66.0:
        return "balanced", "balanced", "medium"
    return "max_fps", "competitive", "high"


def run_fps_perf_startup_scan(
    config: Any,
    game_dir: Path | str | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Run the fast automatic FPS-PERF startup benchmark and apply mode-only tuning.

    Never modifies game mods unless `fps_perf.can_edit_mods` is explicitly True in config.
    """
    enabled = bool(config.get("fps_perf.enabled", True))
    can_edit_mods = bool(config.get("fps_perf.can_edit_mods", False))

    if not enabled and not force:
        return {
            "ok": True,
            "skipped": True,
            "enabled": False,
            "can_edit_mods": can_edit_mods,
            "mods_edited": False,
            "message": "FPS-PERF disabled in Settings.",
        }

    t_start = time.perf_counter()
    cpu_score, bench_backend = _cpu_micro_bench()
    total_gb, avail_gb = _probe_memory_gb()
    threads = max(1, os.cpu_count() or 4)

    gpu_info: dict[str, Any] = {}
    legacy_gpu = False
    try:
        from launcher.hardware_tuner import detect_gpu_info
        from launcher.fps_optimizer import is_legacy_or_weak_gpu
        gpu_info = detect_gpu_info()
        legacy_gpu = is_legacy_or_weak_gpu(gpu_info)
    except Exception:
        pass

    ram_score = min(100.0, (total_gb / 16.0) * 100.0)
    thread_score = min(100.0, (threads / 12.0) * 100.0)
    composite = round(cpu_score * 0.50 + ram_score * 0.30 + thread_score * 0.20, 1)

    mode, mize_preset, hw_tier = _classify_mode(
        composite, total_gb, threads, legacy_gpu=legacy_gpu
    )
    duration_ms = round((time.perf_counter() - t_start) * 1000.0, 1)

    # Mode-only tuning: update AstrenMize preset & GPU-adaptive options safely (ZERO mod file changes!)
    if game_dir:
        try:
            from launcher.mize_manager import apply_mize_preset
            apply_mize_preset(game_dir, mize_preset)
        except Exception:
            pass
        try:
            from launcher.fps_optimizer import apply_gpu_adaptive_fps_options
            apply_gpu_adaptive_fps_options(Path(game_dir), gpu_info, fps_perf_mode=mode)
        except Exception:
            pass

    report = {
        "ok": True,
        "enabled": enabled,
        "can_edit_mods": can_edit_mods,
        "mods_edited": False,
        "mods_policy": "allowed" if can_edit_mods else "protected_read_only",
        "score": composite,
        "cpu_score": cpu_score,
        "backend": bench_backend,
        "ram_total_gb": total_gb,
        "ram_avail_gb": avail_gb,
        "cpu_threads": threads,
        "gpu_name": str(gpu_info.get("name") or "Unknown GPU"),
        "gpu_class": str(gpu_info.get("gpu_class") or "unknown"),
        "gpu_legacy": legacy_gpu,
        "mode": mode,
        "mize_preset": mize_preset,
        "hardware_tier": hw_tier,
        "elapsed_ms": duration_ms,
        "platform": platform.system(),
        "timestamp": int(time.time()),
    }

    try:
        config.set("fps_perf.last_report", report)
        config.set("optimization.hardware_tier", hw_tier)
    except Exception:
        pass

    return report
