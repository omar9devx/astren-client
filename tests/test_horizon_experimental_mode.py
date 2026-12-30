"""Comprehensive tests for Experimental Mode & Horizon (Rust 26.4.1) runtime integration."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


class TestHorizonExperimentalModeAndRuntime(unittest.TestCase):
    """Verify Experimental Mode gating, Horizon profile creation, ModHub routing, SHA-256, and perf tuning."""

    def test_experimental_mode_defaults_false_and_blocks_horizon_creation(self) -> None:
        from launcher.auth import AuthManager
        from launcher.config import ConfigStore
        from launcher.engine import LauncherEngine
        from launcher.java_manager import JavaManager

        with tempfile.TemporaryDirectory() as td:
            cfg = ConfigStore(Path(td) / "config.json")
            self.assertFalse(cfg.get("experimental_mode"))
            eng = LauncherEngine(cfg, AuthManager(cfg), JavaManager(cfg))
            with self.assertRaises(ValueError):
                eng.create_instance("HorizonTry", "26.4.1", loader="horizon")

            # Enable experimental_mode -> creation succeeds and auto-pins 26.4.1
            cfg.set("experimental_mode", True)
            with mock.patch("launcher.engine.INSTANCES_DIR", Path(td) / "instances"):
                inst = eng.create_instance("HorizonPlay", "1.21.4", loader="horizon")
            self.assertEqual(inst["loader"], "horizon")
            self.assertEqual(inst["mc_version"], "26.4.1")
            self.assertTrue(inst["experimental"])
            self.assertEqual(inst["launch_version"], "horizon-26.4.1")

    def test_horizon_performance_env_across_linux_windows_macos(self) -> None:
        from launcher.config import ConfigStore
        from launcher.horizon_runtime import build_horizon_performance_env

        with tempfile.TemporaryDirectory() as td:
            cfg = ConfigStore(Path(td) / "config.json")
            lin_env, lin_boosts = build_horizon_performance_env(cfg, cpu_cores=8, target_os="linux")
            self.assertEqual(lin_env["WGPU_POWER_PREF"], "high")
            self.assertEqual(lin_env["RAYON_NUM_THREADS"], "7")
            self.assertEqual(lin_env["DRI_PRIME"], "1")
            self.assertEqual(lin_env["__NV_PRIME_RENDER_OFFLOAD"], "1")
            self.assertEqual(lin_env["vblank_mode"], "0")
            self.assertIn("discrete-gpu", lin_boosts)

            win_env, _ = build_horizon_performance_env(cfg, cpu_cores=12, target_os="windows")
            self.assertEqual(win_env["WGPU_BACKEND"], "vulkan,dx12")
            self.assertEqual(win_env["RAYON_NUM_THREADS"], "11")

            mac_env, _ = build_horizon_performance_env(cfg, cpu_cores=10, target_os="macos")
            self.assertEqual(mac_env["WGPU_BACKEND"], "metal")
            self.assertEqual(mac_env["RAYON_NUM_THREADS"], "9")

    def test_tune_horizon_options_txt_preserves_user_keybinds(self) -> None:
        from launcher.horizon_runtime import tune_horizon_options_txt

        with tempfile.TemporaryDirectory() as td:
            gdir = Path(td)
            opts = gdir / "options.txt"
            opts.write_text("key_key.attack:key.mouse.left\nfov:0.5\n", encoding="utf-8")

            applied = tune_horizon_options_txt(gdir, total_ram_mb=4096, cpu_cores=4, disable_vsync=True)
            self.assertEqual(applied["renderDistance"], "8")
            self.assertEqual(applied["enableVsync"], "false")

            text = opts.read_text(encoding="utf-8")
            self.assertIn("key_key.attack:key.mouse.left", text)
            self.assertIn("fov:0.5", text)
            self.assertIn("maxFps:260", text)

    def test_horizon_launch_plan_uses_secure_0600_session_file_not_argv_token(self) -> None:
        from launcher.config import ConfigStore
        from launcher.horizon_runtime import build_horizon_launch_plan

        with tempfile.TemporaryDirectory() as td:
            cfg = ConfigStore(Path(td) / "config.json")
            gdir = Path(td) / "inst"
            secret_token = "SUPER_SECRET_MSA_TOKEN_XYZ"
            plan = build_horizon_launch_plan(
                binary_path="/usr/local/bin/horizon-client",
                game_dir=gdir,
                account={"type": "microsoft", "username": "Omar", "uuid": "1234", "access_token": secret_token, "xuid": "999"},
                config=cfg,
            )
            # Token MUST NEVER appear in argv!
            self.assertNotIn(secret_token, " ".join(plan["cmd"]))
            self.assertIn("--session-file", plan["cmd"])
            sf = Path(plan["session_file"])
            self.assertTrue(sf.is_file())
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(sf.stat().st_mode), 0o600)
            data = json.loads(sf.read_text(encoding="utf-8"))
            self.assertEqual(data["access_token"], secret_token)
            self.assertEqual(data["user_type"], "msa")

            # Offline account uses --name without session file
            off_plan = build_horizon_launch_plan(
                binary_path="/usr/local/bin/horizon-client",
                game_dir=gdir,
                account={"type": "cracked", "username": "ItzOmar"},
                config=cfg,
            )
            self.assertIn("--name", off_plan["cmd"])
            self.assertIn("ItzOmar", off_plan["cmd"])
            self.assertEqual(off_plan["session_file"], "")

    def test_search_horizon_mods_parsing_filtering_and_bridge_auto_routing(self) -> None:
        from launcher import horizon_runtime

        sample_index = {
            "projects": [
                {
                    "id": "zoom",
                    "name": "Horizon Zoom",
                    "summary": "Smooth optical zoom for Horizon",
                    "kind": "mod",
                    "official": True,
                    "downloads": 50000,
                    "tags": ["utility", "camera"],
                    "versions": [
                        {
                            "version": "1.2.0",
                            "url": "https://github.com/horizon-rust/horizon-mods/releases/download/zoom-1.2.0/zoom.hmod",
                            "filename": "zoom.hmod",
                            "sha256": "a" * 64,
                        }
                    ],
                },
                {
                    "id": "ember-shaders",
                    "name": "Ember Shaders",
                    "summary": "Fast wgpu shader pack",
                    "kind": "shader_pack",
                    "downloads": 12000,
                    "tags": ["shaders"],
                    "versions": [
                        {
                            "version": "0.5.0",
                            "url": "https://github.com/horizon-rust/horizon-mods/releases/download/ember/ember.hshader",
                            "filename": "ember.hshader",
                        }
                    ],
                },
            ]
        }

        with mock.patch("launcher.horizon_runtime._http_get_json", return_value=sample_index):
            horizon_runtime._MODS_INDEX_CACHE["items"] = []
            res = horizon_runtime.search_horizon_mods(query="zoom", force_refresh=True)
            self.assertTrue(res["horizon_registry"])
            self.assertEqual(res["source"], "horizon")
            self.assertEqual(len(res["items"]), 1)
            self.assertEqual(res["items"][0]["project_id"], "zoom")
            self.assertEqual(res["items"][0]["filename"], "zoom.hmod")

            shaders = horizon_runtime.search_horizon_mods(project_type="shader")
            self.assertEqual(len(shaders["items"]), 1)
            self.assertEqual(shaders["items"][0]["project_id"], "ember-shaders")

    def test_install_horizon_mod_verifies_sha256_and_blocks_zip_slip(self) -> None:
        from launcher.horizon_runtime import _safe_extract_archive, install_horizon_mod

        payload = b"HORIZON_WASM_MOD_BINARY_V1"
        good_sha = hashlib.sha256(payload).hexdigest()
        bad_sha = hashlib.sha256(b"TAMPERED").hexdigest()

        class FakeResp:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def read(self):
                return payload

        with tempfile.TemporaryDirectory() as td:
            gdir = Path(td) / "inst"
            url = "https://github.com/horizon-rust/horizon-mods/releases/download/v1/zoom.hmod"
            with mock.patch("urllib.request.urlopen", return_value=FakeResp()):
                ok = install_horizon_mod(
                    game_dir=gdir,
                    project_id="zoom",
                    title="Zoom",
                    download_url=url,
                    filename="zoom.hmod",
                    expected_sha256=good_sha,
                    project_type="mod",
                )
                self.assertTrue(ok["ok"])
                self.assertTrue((gdir / "mods" / "zoom.hmod").is_file())

                # 1-bit tamper MUST raise ValueError
                with self.assertRaises(ValueError):
                    install_horizon_mod(
                        game_dir=gdir,
                        project_id="zoom",
                        title="Zoom",
                        download_url=url,
                        filename="zoom.hmod",
                        expected_sha256=bad_sha,
                    )

            # Untrusted host MUST be blocked
            with self.assertRaises(ValueError):
                install_horizon_mod(
                    game_dir=gdir,
                    project_id="evil",
                    title="Evil",
                    download_url="https://evil.example.com/evil.hmod",
                    filename="evil.hmod",
                )

            # Zip-Slip archive extraction MUST be blocked
            evil_zip = Path(td) / "evil.zip"
            with zipfile.ZipFile(evil_zip, "w") as zf:
                zf.writestr("../../escaped.sh", "echo pwned")
            with self.assertRaises(ValueError):
                _safe_extract_archive(evil_zip, Path(td) / "extract_dir")

    def test_ui_html_and_js_wire_experimental_mode_and_horizon_mods(self) -> None:
        html = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
        js = (ROOT / "ui" / "app.js").read_text(encoding="utf-8")

        self.assertIn('id="cfg-experimental-mode"', html)
        self.assertIn('id="pw-loader-horizon"', html)
        self.assertIn('class="pw-choice hidden" id="pw-loader-horizon"', html)
        self.assertIn('id="pw-horizon-notice"', html)
        self.assertIn('id="horizon-mods-banner"', html)
        self.assertIn("syncExperimentalModeUI", js)
        self.assertIn("isActiveProfileHorizon", js)


    def test_stale_session_cleanup_and_rust_core_daemon_horizon_contracts(self) -> None:
        from launcher.fps_optimizer import build_linux_launch_env_and_cmd, configure_windows_gpu_and_fullscreen
        from launcher.horizon_runtime import cleanup_stale_horizon_sessions

        with tempfile.TemporaryDirectory() as td:
            gdir = Path(td)
            sdir = gdir / "sessions"
            sdir.mkdir()
            old_sf = sdir / "session-old123.json"
            new_sf = sdir / "session-new456.json"
            old_sf.write_text("{}", encoding="utf-8")
            new_sf.write_text("{}", encoding="utf-8")
            # Backdate old_sf by 5 minutes
            past = os.path.getmtime(old_sf) - 300
            os.utime(old_sf, (past, past))

            removed = cleanup_stale_horizon_sessions(gdir, max_age_sec=120.0)
            self.assertEqual(removed, 1)
            self.assertFalse(old_sf.exists())
            self.assertTrue(new_sf.exists())

        # Verify Linux & Windows FPS env upgrades
        _, lin_env, _ = build_linux_launch_env_and_cmd(["java"], force_linux=True, disable_vsync=True)
        self.assertEqual(lin_env.get("MESA_SHADER_CACHE_MAX_SIZE"), "2G")
        self.assertEqual(lin_env.get("DXVK_STATE_CACHE"), "1")
        self.assertEqual(lin_env.get("MESA_VK_WSI_PRESENT_MODE"), "immediate")

        win_env: dict[str, str] = {}
        configure_windows_gpu_and_fullscreen("java.exe", win_env)
        self.assertEqual(win_env.get("WGPU_POWER_PREF"), "high")
        self.assertEqual(win_env.get("DXGI_PRESENT_ALLOW_TEARING"), "1")

        # Verify rust_core has fat LTO, daemon RPC mode, and horizon_engine module wired
        cargo = (ROOT / "rust_core" / "Cargo.toml").read_text(encoding="utf-8")
        self.assertIn('lto = "fat"', cargo)
        self.assertIn("codegen-units = 1", cargo)
        main_rs = (ROOT / "rust_core" / "src" / "main.rs").read_text(encoding="utf-8")
        for token in ("mod horizon_engine;", "fn cmd_daemon()", '"horizon-detect"', '"horizon-perf-env"', '"horizon-tune-options"', '"horizon-search-mods"'):
            self.assertIn(token, main_rs)
        self.assertTrue((ROOT / "rust_core" / "src" / "horizon_engine.rs").is_file())
        rb = (ROOT / "launcher" / "rust_bridge.py").read_text(encoding="utf-8")
        self.assertIn("class _RustDaemonClient", rb)
        self.assertIn("def rust_horizon_detect", rb)




    def test_nested_horizon_archive_detected_and_no_empty_cmd(self) -> None:
        from launcher.horizon_runtime import (
            _binary_names,
            _clean_windows_path,
            build_horizon_launch_plan,
            detect_horizon_install,
        )
        client_name, _ = _binary_names()
        with tempfile.TemporaryDirectory() as tmp:
            runtimes = Path(tmp) / "runtimes"
            nested = runtimes / "horizon" / "v0.1.0" / "horizon-windows-x86_64"
            nested.mkdir(parents=True, exist_ok=True)
            bin_file = nested / client_name
            bin_file.write_bytes(b"fake-bin")
            with mock.patch("launcher.horizon_runtime.rust_horizon_detect", return_value={"installed": False, "binary_path": ""}):
                info = detect_horizon_install(runtimes)
            self.assertTrue(info["installed"])
            self.assertEqual(Path(info["binary_path"]).resolve(), bin_file.resolve())

            self.assertEqual(
                _clean_windows_path(r"\\?\C:\Users\Omar\horizon-client.exe"),
                r"C:\Users\Omar\horizon-client.exe",
            )
            with self.assertRaises(FileNotFoundError):
                build_horizon_launch_plan(
                    binary_path="",
                    game_dir=Path(tmp) / "inst",
                    account={"username": "Steve", "type": "cracked"},
                    config=None,
                )



    def test_horizon_launch_plan_skips_game_dir_for_legacy_builds_like_0_2_97(self) -> None:
        from launcher.config import ConfigStore
        from launcher.horizon_runtime import build_horizon_launch_plan

        with tempfile.TemporaryDirectory() as td:
            cfg = ConfigStore(Path(td) / "config.json")
            gdir = Path(td) / "inst"

            # Legacy Horizon v0.2.97 without --game-dir support
            legacy = build_horizon_launch_plan(
                binary_path="/usr/local/bin/horizon-client",
                game_dir=gdir,
                account={"type": "cracked", "username": "hellotest42"},
                config=cfg,
                supported_options={"--name", "--session-file", "--resources"},
            )
            self.assertNotIn("--game-dir", legacy["cmd"])
            self.assertIn("--name", legacy["cmd"])
            self.assertEqual(legacy["env_overrides"].get("HORIZON_HOME"), str(gdir))

            # Newer Horizon with --game-dir and --home support
            modern = build_horizon_launch_plan(
                binary_path="/usr/local/bin/horizon-client",
                game_dir=gdir,
                account={"type": "cracked", "username": "hellotest42"},
                config=cfg,
                supported_options={"--game-dir", "--home", "--name", "--session-file", "--resources"},
            )
            self.assertIn("--game-dir", modern["cmd"])
            self.assertIn("--home", modern["cmd"])


    def test_ensure_horizon_installed_auto_updates_and_uses_semver(self) -> None:
        from unittest.mock import patch
        from launcher import horizon_runtime as hr

        self.assertGreater(hr._parse_horizon_semver("v0.2.100"), hr._parse_horizon_semver("v0.2.97"))
        self.assertGreater(hr._parse_horizon_semver("v0.3.0"), hr._parse_horizon_semver("v0.2.99"))

        with tempfile.TemporaryDirectory() as td:
            rdir = Path(td) / "runtimes"
            old_dir = rdir / "horizon" / "v0.2.97"
            old_dir.mkdir(parents=True)
            cname, _pname = hr._binary_names()
            old_bin = old_dir / cname
            old_bin.write_bytes(b"old-bin")
            (old_dir / ".astren-horizon-version").write_text("v0.2.97", encoding="utf-8")

            # Offline fallback keeps existing binary
            with patch.object(hr, "detect_horizon_install", return_value={"installed": True, "binary_path": str(old_bin), "prepare_path": "", "version": "v0.2.97"}),                  patch.object(hr, "fetch_latest_horizon_release", side_effect=RuntimeError("offline")):
                res_off = hr.ensure_horizon_installed(rdir)
            self.assertEqual(res_off["version"], "v0.2.97")

            # Same or older release skips download
            with patch.object(hr, "detect_horizon_install", return_value={"installed": True, "binary_path": str(old_bin), "prepare_path": "", "version": "v0.2.97"}),                  patch.object(hr, "fetch_latest_horizon_release", return_value={"tag": "v0.2.97", "asset_name": "horizon-windows-x64.zip", "download_url": "https://github.com/horizon-rust/horizon/releases/download/v0.2.97/horizon-windows-x64.zip"}),                  patch("urllib.request.urlopen") as mock_open:
                res_same = hr.ensure_horizon_installed(rdir)
            self.assertEqual(res_same["version"], "v0.2.97")
            mock_open.assert_not_called()

            # Newer v0.2.100 triggers download & returns new binary (not lexicographical v0.2.97)
            import io, zipfile as _zf
            buf = io.BytesIO()
            with _zf.ZipFile(buf, "w") as z:
                z.writestr(f"horizon-pkg/{cname}", b"new-bin-100")
            buf.seek(0)

            class _FakeResp:
                def __enter__(self): return buf
                def __exit__(self, *a): return False
                def read(self, n=-1): return buf.read(n)

            with patch.object(hr, "detect_horizon_install", return_value={"installed": True, "binary_path": str(old_bin), "prepare_path": "", "version": "v0.2.97"}),                  patch.object(hr, "fetch_latest_horizon_release", return_value={"tag": "v0.2.100", "asset_name": "horizon-windows-x64.zip", "download_url": "https://github.com/horizon-rust/horizon/releases/download/v0.2.100/horizon-windows-x64.zip"}),                  patch("urllib.request.urlopen", return_value=_FakeResp()):
                res_new = hr.ensure_horizon_installed(rdir)
            self.assertEqual(res_new["version"], "v0.2.100")
            self.assertIn("v0.2.100", res_new["binary_path"])


    def test_find_prepared_horizon_resources_and_mc_26_3_detection(self) -> None:
        from launcher import horizon_runtime as hr

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mc_dir = root / "minecraft"
            (mc_dir / "versions" / "26.3").mkdir(parents=True)
            (mc_dir / "versions" / "26.3" / "26.3.json").write_text("{}", encoding="utf-8")
            self.assertEqual(hr._find_horizon_source_mc_version(mc_dir), "26.3")

            # Missing resources returns None
            self.assertIsNone(hr.find_prepared_horizon_resources(binary_path=root / "horizon-client.exe", prepared_dir=root / "empty"))

            # Official .local/horizon-client/26.3 layout with horizon-resources.json is discovered automatically
            local_prep = root / ".local" / "horizon-client" / "26.3"
            local_prep.mkdir(parents=True)
            (local_prep / "horizon-resources.json").write_text("{}", encoding="utf-8")
            found = hr.find_prepared_horizon_resources(binary_path=root / "horizon-client.exe", prepared_dir=root / "empty")
            self.assertEqual(found, local_prep)

if __name__ == "__main__":
    unittest.main()
