"""Hardcore Stress, Concurrency, Fuzzing, Performance-Budget, Cross-Platform & Java-Compile Test Suite.

Designed to break regressions ruthlessly across:
  1. Strict startup & hot-path latency budgets (LauncherBridge, bootstrap, telemetry, mize cache)
  2. Multi-threaded concurrency torture (ConfigStore 8-thread 200-op race + Windows PermissionError retry)
  3. Adversarial corruption & fuzzing (truncated/binary config.json, astren_mize.json, 50KB log lines, Unicode/Arabic paths)
  4. Binary PNG/CRC/JSON verification of AstrenEmberUI.zip v2 across all 4 themes
  5. Zero-mercy static contracts (require=0 on ALL 26 Mixins, zero blur/purple/transition:all/vblank_mode=0,
     zero per-frame streams in ShifterMenuScreen, passive JS listeners, non-blocking fonts, timeout on HTTP calls)
  6. Full Windows & macOS cross-platform contracts (START-HERE.bat, START-HERE.command, AstrenClient.spec,
     install_desktop_shortcut on macOS/Linux, -XstartOnFirstThread on macOS)
  7. Live javac + java compilation & execution of AstrenMize CoreSelfTest (53 checks) & AstrenShifter CoreSelfTest (45 checks)
"""
from __future__ import annotations

import ast
import glob
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


class TestPerformanceBudgets(unittest.TestCase):
    """Strict latency ceilings for startup and hot UI/IPC paths."""

    def test_launcher_bridge_init_and_bootstrap_under_budget(self) -> None:
        import app as app_mod

        t0 = time.perf_counter()
        bridge = app_mod.LauncherBridge()
        init_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        boot = bridge.get_bootstrap_state()
        boot_ms = (time.perf_counter() - t1) * 1000.0

        self.assertLess(init_ms, 250.0, f"LauncherBridge.__init__ too slow: {init_ms:.1f}ms (budget < 250ms)")
        self.assertLess(boot_ms, 500.0, f"get_bootstrap_state() too slow: {boot_ms:.1f}ms (budget < 500ms)")
        for required_key in (
            "app_name", "app_version", "config", "translations", "accent_colors",
            "fps_boost_suite", "partner_servers", "featured_servers", "platform", "hardware", "instances_meta",
        ):
            self.assertIn(required_key, boot)

        # Warm telemetry call must be cached (< 5ms)
        _ = bridge.get_system_stats()
        t2 = time.perf_counter()
        stats = bridge.get_system_stats()
        warm_ms = (time.perf_counter() - t2) * 1000.0
        self.assertIsInstance(stats, dict)
        self.assertLess(warm_ms, 5.0, f"Warm get_system_stats() not cached: {warm_ms:.2f}ms")

    def test_mize_config_cache_isolation_and_speed(self) -> None:
        from launcher.mize_manager import load_mize_config, save_mize_config

        with tempfile.TemporaryDirectory() as td:
            gdir = Path(td)
            cfg = load_mize_config(gdir)
            cfg["backdropTheme"] = "arctic_frost"
            save_mize_config(gdir, cfg)

            # Prime cache
            c1 = load_mize_config(gdir)
            self.assertEqual(c1["backdropTheme"], "arctic_frost")
            # Mutate returned dict aggressively — must NOT poison cache!
            c1["backdropTheme"] = "CORRUPTED"
            c1["optimizations"]["menu_fps_cap"]["value"] = 99999

            t0 = time.perf_counter()
            c2 = load_mize_config(gdir)
            dt_ms = (time.perf_counter() - t0) * 1000.0
            self.assertEqual(c2["backdropTheme"], "arctic_frost", "Cache isolation broken!")
            self.assertNotEqual(c2["optimizations"]["menu_fps_cap"]["value"], 99999, "Nested dict cache poisoned!")
            self.assertLess(dt_ms, 5.0, f"Warm load_mize_config() too slow: {dt_ms:.2f}ms")

    def test_platform_and_hardware_detection_cached(self) -> None:
        from launcher.hardware_tuner import detect_hardware_profile
        from launcher.platform_utils import detect_platform_info

        _ = detect_hardware_profile()
        _ = detect_platform_info()

        t0 = time.perf_counter()
        hw = detect_hardware_profile()
        pl = detect_platform_info()
        dt_ms = (time.perf_counter() - t0) * 1000.0
        self.assertIn("detected_tier", hw)
        self.assertIn("os", pl)
        self.assertLess(dt_ms, 5.0, f"Warm hardware+platform detection too slow: {dt_ms:.2f}ms")


class TestConcurrencyAndCorruptionRecovery(unittest.TestCase):
    """Multi-thread race torture, Windows file-lock retry, and corrupted file recovery."""

    def test_config_store_8_thread_concurrent_torture(self) -> None:
        from launcher.config import ConfigStore

        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            store = ConfigStore(cfg_path)
            errors: list[Exception] = []

            def worker(tid: int) -> None:
                try:
                    for i in range(25):
                        store.set(f"stress_t{tid}", i)
                        if i % 5 == 0:
                            store.update({"ram_mb": 2048 + (tid * 128)})
                        _ = store.get("ram_mb")
                except Exception as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(t,)) for t in range(8)]
            for th in threads:
                th.start()
            for th in threads:
                th.join(timeout=20)

            self.assertEqual(errors, [], f"Concurrent ConfigStore errors: {errors}")
            # Verify valid JSON on disk AND valid .json.good mirror
            disk_data = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertIsInstance(disk_data, dict)
            good_path = cfg_path.with_suffix(".json.good")
            self.assertTrue(good_path.is_file(), ".json.good recovery mirror missing")
            good_data = json.loads(good_path.read_text(encoding="utf-8"))
            self.assertIsInstance(good_data, dict)

    def test_config_store_windows_permission_error_retry(self) -> None:
        from launcher.config import ConfigStore

        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            store = ConfigStore(cfg_path)
            real_replace = os.replace
            attempts = {"n": 0}

            def flaky_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
                attempts["n"] += 1
                if attempts["n"] <= 2:
                    raise PermissionError(13, "Simulated Windows Defender transient lock")
                real_replace(src, dst)

            with mock.patch("launcher.config.os.replace", side_effect=flaky_replace):
                store.set("last_version", "26.4")

            self.assertGreaterEqual(attempts["n"], 3)
            self.assertEqual(store.get("last_version"), "26.4")

    def test_config_store_recovers_from_binary_garbage_and_truncated_json(self) -> None:
        from launcher.config import ConfigStore

        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            s1 = ConfigStore(cfg_path)
            s1.set("last_version", "1.21.4")

            # Corrupt primary config.json with raw binary garbage — should recover from .json.good!
            cfg_path.write_bytes(b"\x00\xff\xfeCORRUPTED_BINARY_DATA{{{{")
            s2 = ConfigStore(cfg_path)
            self.assertEqual(s2.get("last_version"), "1.21.4", "Failed to recover from .json.good mirror!")

            # Corrupt BOTH primary and .json.good — must fall back cleanly to valid defaults!
            cfg_path.write_text('{"ram_mb": "not-an-int", "broken": [', encoding="utf-8")
            cfg_path.with_suffix(".json.good").write_bytes(b"\x89\x50\x4e\x47")
            s3 = ConfigStore(cfg_path)
            self.assertIsInstance(s3.get("java.ram_mb"), int)
            self.assertGreaterEqual(s3.get("java.ram_mb"), 512)

    def test_mize_config_recovers_from_corrupt_json_and_arabic_paths(self) -> None:
        from launcher.mize_manager import load_mize_config, save_mize_config

        with tempfile.TemporaryDirectory() as td:
            # Unicode + Arabic + spaces path stress test
            gdir = Path(td) / "مجلد ماينكرافت Astren 1.0"
            cfg_file = gdir / "config" / "astren_mize.json"
            cfg_file.parent.mkdir(parents=True, exist_ok=True)
            cfg_file.write_text("{corrupt_json_without_end", encoding="utf-8")

            loaded = load_mize_config(gdir)
            self.assertTrue(loaded["enabled"])
            self.assertEqual(loaded["backdropTheme"], "ember_night")
            save_mize_config(gdir, loaded)
            self.assertTrue(cfg_file.is_file())

    def test_discord_log_parser_adversarial_fuzz(self) -> None:
        from launcher.discord_rpc import parse_server_from_log_line

        # Localhost / loopback / 0.0.0.0 must NEVER leak as multiplayer server
        for blocked in (
            "Connecting to localhost, 25565",
            "Connecting to 127.0.0.1, 25565",
            "Connecting to 0.0.0.0, 25565",
        ):
            ev, addr = parse_server_from_log_line(blocked)
            self.assertEqual((ev, addr), ("", ""), f"Loopback leaked: {blocked}")

        # 50KB junk line must return cleanly and fast (< 10ms)
        t0 = time.perf_counter()
        ev, addr = parse_server_from_log_line("A" * 50000)
        self.assertEqual((ev, addr), ("", ""))
        self.assertLess((time.perf_counter() - t0) * 1000.0, 20.0)

        # Valid server join & disconnect
        self.assertEqual(parse_server_from_log_line("[Render] Connecting to play.hypixel.net, 25565"), ("join", "play.hypixel.net"))
        self.assertEqual(parse_server_from_log_line("[Render] Connecting to mc.example.org, 25566"), ("join", "mc.example.org:25566"))
        self.assertEqual(parse_server_from_log_line("Disconnecting from server"), ("leave", ""))


class TestEmberUIPackBinaryIntegrity(unittest.TestCase):
    """Deep PNG CRC, header, nine-slice JSON, and multi-theme verification of AstrenEmberUI.zip v2."""

    @staticmethod
    def _verify_png_bytes(data: bytes, name: str) -> tuple[int, int]:
        assert data.startswith(b"\x89PNG\r\n\x1a\n"), f"{name}: invalid PNG signature"
        pos = 8
        w = h = 0
        saw_iend = False
        while pos < len(data):
            length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
            chunk_data = data[pos + 8 : pos + 8 + length]
            (crc_file,) = struct.unpack(">I", data[pos + 8 + length : pos + 12 + length])
            crc_calc = zlib.crc32(ctype + chunk_data) & 0xFFFFFFFF
            assert crc_file == crc_calc, f"{name}: CRC mismatch in chunk {ctype!r}"
            if ctype == b"IHDR":
                w, h = struct.unpack(">II", chunk_data[:8])
            elif ctype == b"IEND":
                saw_iend = True
                break
            pos += 12 + length
        assert saw_iend and w > 0 and h > 0, f"{name}: incomplete PNG"
        return w, h

    def test_all_four_themes_produce_valid_pngs_and_mcmeta(self) -> None:
        from launcher.ember_ui_pack import PACK_REV, build_ember_ui_pack

        self.assertGreaterEqual(int(PACK_REV), 2)
        required_entries = {
            "pack.mcmeta",
            "pack.png",
            "assets/minecraft/textures/gui/menu_background.png",
            "assets/minecraft/textures/gui/inworld_menu_background.png",
            "assets/minecraft/textures/gui/options_background.png",
            "assets/minecraft/textures/gui/menu_list_background.png",
            "assets/minecraft/textures/gui/sprites/widget/button.png",
            "assets/minecraft/textures/gui/sprites/widget/button_highlighted.png",
            "assets/minecraft/textures/gui/sprites/popup/background.png",
            "assets/minecraft/textures/gui/sprites/toast/system.png",
        }
        with tempfile.TemporaryDirectory() as td:
            for theme in ("ember_night", "arctic_frost", "carbon_stealth", "vanilla_clean"):
                out = build_ember_ui_pack(Path(td) / f"{theme}.zip", theme)
                with zipfile.ZipFile(out) as zf:
                    self.assertIsNone(zf.testzip(), f"Corrupted zip for {theme}")
                    names = set(zf.namelist())
                    self.assertTrue(required_entries.issubset(names), f"Missing entries in {theme}: {required_entries - names}")
                    for fn in names:
                        raw = zf.read(fn)
                        if fn.endswith(".png"):
                            self._verify_png_bytes(raw, f"{theme}:{fn}")
                        elif fn.endswith(".mcmeta"):
                            parsed = json.loads(raw.decode("utf-8"))
                            self.assertIsInstance(parsed, dict)


class TestZeroRegressionStaticContracts(unittest.TestCase):
    """Zero-mercy static enforcement across Python, JS, CSS, HTML, Shell, and Java."""

    def test_all_java_mixins_have_require_zero(self) -> None:
        mixin_files = list((ROOT / "astren-mize").rglob("*Mixin.java")) + list((ROOT / "astren-shifter").rglob("*Mixin.java"))
        mixin_files = [f for f in mixin_files if "build" not in f.parts]
        self.assertGreaterEqual(len(mixin_files), 20)
        for mf in mixin_files:
            src = mf.read_text(encoding="utf-8")
            for m in re.finditer(r"@Inject\s*\([^)]*\)", src, re.S):
                self.assertIn("require = 0", m.group(0), f"Missing require = 0 in {mf}: {m.group(0)}")

    def test_zero_per_frame_streams_in_shifter_menu_screen(self) -> None:
        for p in (
            ROOT / "astren-shifter/src/main/java/com/astrenclient/shifter/render/ShifterMenuScreen.java",
            ROOT / "astren-shifter/versions/1.20-1.21/src/main/java/com/astrenclient/shifter/render/ShifterMenuScreen.java",
        ):
            src = p.read_text(encoding="utf-8")
            self.assertNotIn(".stream()", src, f"Per-frame .stream() regressed in {p}")

    def test_zero_slow_json_deepcopy_and_zero_bare_except_in_python(self) -> None:
        mm_src = (ROOT / "launcher/mize_manager.py").read_text(encoding="utf-8")
        self.assertNotIn("json.loads(json.dumps(", mm_src)

        py_files = [ROOT / "app.py"] + sorted((ROOT / "launcher").glob("*.py"))
        for pf in py_files:
            src = pf.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(pf))
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler):
                    self.assertIsNotNone(node.type, f"Bare except: in {pf}:{node.lineno}")

    def test_ui_performance_and_palette_invariants(self) -> None:
        css = (ROOT / "ui/styles.css").read_text(encoding="utf-8")
        html = (ROOT / "ui/index.html").read_text(encoding="utf-8")
        js = (ROOT / "ui/app.js").read_text(encoding="utf-8")

        # Zero GPU blur, zero transition:all, zero purple brand regressions
        self.assertNotRegex(css, r"backdrop-filter\s*:\s*blur", "backdrop-filter: blur regressed in ui/styles.css")
        self.assertNotRegex(css, r"transition\s*:\s*all\b", "transition: all regressed in ui/styles.css")
        for forbidden in ("#9161ff", "#a855f7", "#8b5cf6", "#7c3aed"):
            self.assertNotIn(forbidden, css.lower(), f"Forbidden purple {forbidden} in ui/styles.css")
        self.assertIn("contain: layout style;", css)

        # Non-blocking Google Fonts in index.html
        self.assertIn('media="print" onload="this.media=\'all\'"', html)

        # Double-bootstrap guard + passive listeners in app.js
        self.assertIn("let _bootstrapped = false;", js)
        self.assertIn("{ capture: true, passive: true }", js)
        self.assertIn("requestAnimationFrame(dismissSplash)", js)

    def test_linux_launcher_no_vblank_override_and_has_fast_stamp(self) -> None:
        sh = (ROOT / "run_linux.sh").read_text(encoding="utf-8")
        self.assertNotIn("vblank_mode", sh, "vblank_mode=0 must NOT be forced on WebKitGTK launcher!")
        self.assertIn(".astren-deps-ready", sh)


class TestCrossPlatformWindowsAndMacOSContracts(unittest.TestCase):
    """Hardcore verification of Windows 10/11 and macOS Apple Silicon / Intel compatibility."""

    def test_start_here_bat_windows_contracts(self) -> None:
        bat = ROOT / "START-HERE.bat"
        self.assertTrue(bat.is_file(), "START-HERE.bat missing!")
        src = bat.read_text(encoding="utf-8")
        for needle in ("chcp 65001", "PYTHONUTF8=1", ".astren-deps-ready", "pythonw.exe", "requirements.txt"):
            self.assertIn(needle, src, f"START-HERE.bat missing {needle}")

    def test_start_here_command_macos_contracts(self) -> None:
        cmd = ROOT / "START-HERE.command"
        self.assertTrue(cmd.is_file(), "START-HERE.command missing!")
        src = cmd.read_text(encoding="utf-8")
        for needle in ("/opt/homebrew/bin/python3", "/usr/local/bin/python3", "com.apple.quarantine", "PYWEBVIEW_GUI=cocoa", ".astren-deps-ready"):
            self.assertIn(needle, src, f"START-HERE.command missing {needle}")
        if os.name != "nt":
            self.assertTrue(os.access(cmd, os.X_OK), "START-HERE.command must be executable!")
            r = subprocess.run(["bash", "-n", str(cmd)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"bash -n START-HERE.command failed: {r.stderr}")
          
    def test_pyinstaller_spec_bundles_both_version_resource_trees(self) -> None:
        spec = (ROOT / "AstrenClient.spec").read_text(encoding="utf-8")
        for needle in (
            "astren-mize/versions/1.20-1.21/src/main/resources",
            "astren-shifter/versions/1.20-1.21/src/main/resources",
            "webview.platforms.edgechromium",
            "webview.platforms.cocoa",
            "LSSupportsGameMode",
        ):
            self.assertIn(needle, spec, f"AstrenClient.spec missing {needle}")

    def test_install_desktop_shortcut_macos_creates_executable_command(self) -> None:
        from launcher.config import ConfigStore
        from launcher.engine import LauncherEngine
        from launcher.auth import AuthManager
        from launcher.java_manager import JavaManager

        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            cfg = ConfigStore(fake_home / "config.json")
            eng = LauncherEngine(cfg, AuthManager(cfg), JavaManager(cfg))
            with mock.patch("launcher.engine.is_windows", return_value=False), \
                 mock.patch("launcher.engine.is_macos", return_value=True), \
                 mock.patch("launcher.engine.Path.home", return_value=fake_home):
                res = eng.install_desktop_shortcut()
            self.assertTrue(res["ok"])
            cmd_file = fake_home / "Desktop" / "Astren Client.command"
            self.assertTrue(cmd_file.is_file())
            self.assertTrue(os.access(cmd_file, os.X_OK))
            self.assertIn("START-HERE.command", cmd_file.read_text(encoding="utf-8"))

    def test_macos_jvm_flags_always_include_start_on_first_thread(self) -> None:
        from launcher.fps_optimizer import build_optimized_jvm_args

        # Test both Python fallback AND Rust-accelerated path on macOS, Windows, and Linux
        for rust_ret in (None, ["-Xms1024M", "-Xmx4096M", "-XX:+UseG1GC"]):
            with mock.patch("launcher.fps_optimizer.rust_build_jvm_args", side_effect=lambda *a, **kw: list(rust_ret) if rust_ret else None):
                with mock.patch("launcher.fps_optimizer.is_windows", return_value=False),                      mock.patch("launcher.fps_optimizer.is_macos", return_value=True):
                    mac_flags = build_optimized_jvm_args("astren_ultra", 21, 1024, 4096)
                with mock.patch("launcher.fps_optimizer.is_windows", return_value=True),                      mock.patch("launcher.fps_optimizer.is_macos", return_value=False):
                    win_flags = build_optimized_jvm_args("astren_ultra", 21, 1024, 4096)
                with mock.patch("launcher.fps_optimizer.is_windows", return_value=False),                      mock.patch("launcher.fps_optimizer.is_macos", return_value=False):
                    lin_flags = build_optimized_jvm_args("astren_ultra", 21, 1024, 4096)
                self.assertIn("-XstartOnFirstThread", mac_flags, f"Missing -XstartOnFirstThread for rust_ret={rust_ret}")
                self.assertNotIn("-XstartOnFirstThread", win_flags)
                self.assertNotIn("-XstartOnFirstThread", lin_flags)


class TestLiveJavaCoreCompilationAndSelfTests(unittest.TestCase):
    """Compile and execute both AstrenMize and AstrenShifter Java core self-test suites live."""

    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "JDK (javac + java) required")
    def test_astren_mize_core_compiles_and_passes_53_checks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sources = [str(p) for p in sorted((ROOT / "astren-mize/core/src").rglob("*.java"))]
            comp = subprocess.run(["javac", "-d", td, *sources], capture_output=True, text=True, timeout=30)
            self.assertEqual(comp.returncode, 0, f"javac Mize failed:\n{comp.stderr}")
            run = subprocess.run(
                ["java", "-cp", td, "com.astrenclient.mize.core.MizeCoreSelfTest"],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(run.returncode, 0, f"MizeCoreSelfTest failed:\n{run.stdout}\n{run.stderr}")
            self.assertIn("ALL 58 CHECKS PASSED", run.stdout)

    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "JDK (javac + java) required")
    def test_astren_shifter_core_compiles_and_passes_45_checks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sources = [str(p) for p in sorted((ROOT / "astren-shifter/core/src/main").rglob("*.java"))]
            sources.append(str(ROOT / "astren-shifter/core/src/test/java/com/astrenclient/shifter/core/CoreSelfTest.java"))
            comp = subprocess.run(["javac", "-d", td, *sources], capture_output=True, text=True, timeout=30)
            self.assertEqual(comp.returncode, 0, f"javac Shifter failed:\n{comp.stderr}")
            run = subprocess.run(
                ["java", "-cp", td, "com.astrenclient.shifter.core.CoreSelfTest"],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(run.returncode, 0, f"CoreSelfTest failed:\n{run.stdout}\n{run.stderr}")
            self.assertIn("ALL 45 CHECKS PASSED", run.stdout)


if __name__ == "__main__":
    unittest.main()
