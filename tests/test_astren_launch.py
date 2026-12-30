"""Comprehensive Phase 1 verification tests for AstrenLaunch (1.20+ Modded-Only Rust-First Engine)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from launcher import astren_launch as al
from launcher import engine as eng_mod
from launcher import rust_bridge

ROOT = Path(__file__).resolve().parent.parent


class AstrenLaunchPhase1Tests(unittest.TestCase):
    def test_version_gate_enforces_1_20_plus_only(self) -> None:
        # Supported 1.20+, 1.21+, 26.x+, and 23w12a+ snapshots
        for v in ("1.20", "1.20.1", "1.20.4", "1.20.6", "1.21", "1.21.4", "1.21.11", "26.1", "26.4", "23w12a", "25w14a"):
            self.assertTrue(al.is_supported_mc_version(v), f"Expected supported: {v}")
        # Legacy < 1.20 must be rejected
        for v in ("", "1.7.10", "1.8.9", "1.12.2", "1.16.5", "1.18.2", "1.19.4", "23w11a", "22w46a"):
            self.assertFalse(al.is_supported_mc_version(v), f"Expected unsupported: {v}")

    def test_no_vanilla_policy_enforced_strictly(self) -> None:
        for bad in ("", None, "vanilla", "VANILLA", "  vanilla  ", "unknown_loader"):
            with self.assertRaises(ValueError):
                al.validate_modded_loader(bad)  # type: ignore[arg-type]

        for good in ("fabric", "Fabric", "quilt", "neoforge", "forge"):
            self.assertEqual(al.validate_modded_loader(good), good.strip().lower())

    def test_classify_mc_version_never_offers_vanilla(self) -> None:
        for v in ("1.20.1", "1.20.4", "1.21.4", "26.1", "26.4"):
            meta = eng_mod.classify_mc_version(v)
            self.assertTrue(meta["supported"])
            self.assertNotIn("vanilla", meta["supported_loaders"])
            self.assertIn("fabric", meta["supported_loaders"])
            self.assertIn("quilt", meta["supported_loaders"])

    def test_engine_rejects_vanilla_install_and_profile_creation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mc_dir = Path(tmp) / "minecraft"
            v_dir = mc_dir / "versions" / "1.21.4"
            v_dir.mkdir(parents=True)
            (v_dir / "1.21.4.json").write_text('{"id": "1.21.4"}', encoding="utf-8")
            (v_dir / "1.21.4.jar").write_bytes(b"jar")

            with patch.object(eng_mod, "MINECRAFT_DIR", mc_dir):
                inst = object.__new__(eng_mod.LauncherEngine)
                inst._log = lambda msg, level="info": None  # type: ignore[attr-defined]
                # Vanilla must never report as locally installed playable loader
                self.assertIsNone(inst.is_version_installed_locally("1.21.4", "vanilla"))
                # Vanilla install must raise ValueError
                with self.assertRaisesRegex(ValueError, "modded-only|Vanilla"):
                    inst.install_vanilla_or_loader("1.21.4", "vanilla")
                # Pre-1.20 install must raise ValueError
                with self.assertRaisesRegex(ValueError, "1.20"):
                    inst.install_vanilla_or_loader("1.19.4", "fabric")
                # create_instance with vanilla must raise ValueError
                with self.assertRaisesRegex(ValueError, "modded-only|Vanilla"):
                    inst.create_instance("TestProfile", "1.21.4", "vanilla")

    def test_astren_launch_prefers_rust_native_for_fabric_and_quilt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            engine = al.AstrenLaunch(Path(tmp))
            fake_rust = {
                "ok": True,
                "version_id": "fabric-loader-0.16.10-1.21.4",
                "downloaded": 14,
                "skipped": 82,
                "elapsed_ms": 410,
            }
            fallback = MagicMock()
            with patch.object(al, "rust_astren_launch_install", return_value=fake_rust) as mock_rust:
                vid = engine.install_modded("1.21.4", "fabric", fallback_installer=fallback)
            self.assertEqual(vid, "fabric-loader-0.16.10-1.21.4")
            mock_rust.assert_called_once()
            fallback.install_fabric.assert_not_called()

    def test_astren_launch_falls_back_to_python_game_installer_when_binary_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            engine = al.AstrenLaunch(Path(tmp))
            fallback = MagicMock()
            fallback.install_quilt.return_value = "quilt-loader-0.27.1-1.21.4"
            with patch.object(al, "rust_astren_launch_install", return_value=None):
                vid = engine.install_modded("1.21.4", "quilt", task_id="t1", fallback_installer=fallback)
            self.assertEqual(vid, "quilt-loader-0.27.1-1.21.4")
            fallback.install_quilt.assert_called_once_with("1.21.4", task_id="t1", loader_version=None)

    def test_astren_launch_phase2_neoforge_and_forge_require_java_and_route_to_rust(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            engine = al.AstrenLaunch(Path(tmp))
            with self.assertRaisesRegex(ValueError, "Java"):
                engine.install_modded("1.21.4", "neoforge")
            with self.assertRaisesRegex(ValueError, "Java"):
                engine.install_modded("1.21.4", "forge")

            fake_nf = {
                "ok": True,
                "version_id": "neoforge-21.4.123",
                "downloaded": 18,
                "skipped": 40,
                "processors_run": 4,
                "elapsed_ms": 620,
            }
            with patch.object(al, "rust_astren_launch_install", return_value=fake_nf) as mock_rust:
                vid = engine.install_modded("1.21.4", "neoforge", java_exe="/usr/bin/java")
            self.assertEqual(vid, "neoforge-21.4.123")
            mock_rust.assert_called_once()

    def test_native_pkce_auth_and_zero_mll_across_codebase(self) -> None:
        import base64
        import hashlib
        import urllib.parse
        from launcher import auth as auth_mod

        url, state, verifier = auth_mod.build_microsoft_pkce_login_data("cid-test", "http://127.0.0.1:28465/callback")
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(parsed.hostname, "login.microsoftonline.com")
        self.assertEqual(qs["state"][0], state)
        self.assertEqual(qs["code_challenge_method"][0], "S256")
        expected_challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        self.assertEqual(qs["code_challenge"][0], expected_challenge)

        # Verify minecraft-launcher-lib is 100% gone from runtime code & packaging
        for rel in ("requirements.txt", "app.py", "AstrenClient.spec", "launcher/auth.py", "launcher/engine.py"):
            content = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("minecraft_launcher_lib", content, f"Found mll in {rel}")
            self.assertNotIn("minecraft-launcher-lib", content, f"Found mll in {rel}")

    def test_pure_python_command_builder_enforces_1_20_plus_and_modded_only(self) -> None:
        import json as _json

        with tempfile.TemporaryDirectory() as tmp:
            mc_dir = Path(tmp)
            # Base 1.21.4 JSON + JAR
            bdir = mc_dir / "versions" / "1.21.4"
            bdir.mkdir(parents=True)
            (bdir / "1.21.4.jar").write_bytes(b"jar")
            (bdir / "1.21.4.json").write_text(_json.dumps({
                "id": "1.21.4",
                "type": "release",
                "mainClass": "net.minecraft.client.main.Main",
                "assetIndex": {"id": "19"},
                "libraries": [],
                "arguments": {
                    "jvm": ["-Djava.library.path=${natives_directory}", "-cp", "${classpath}"],
                    "game": ["--username", "${auth_player_name}", "--version", "${version_name}"],
                },
            }), encoding="utf-8")

            # Vanilla profile without inheritsFrom MUST be rejected
            with self.assertRaisesRegex(ValueError, "Vanilla"):
                al.build_launch_command_python(mc_dir, "1.21.4", {"executablePath": "java"})

            # Modded Fabric profile inheriting 1.21.4 MUST succeed
            f_id = "fabric-loader-0.16.10-1.21.4"
            fdir = mc_dir / "versions" / f_id
            fdir.mkdir(parents=True)
            (fdir / f"{f_id}.json").write_text(_json.dumps({
                "id": f_id,
                "inheritsFrom": "1.21.4",
                "mainClass": "net.fabricmc.loader.impl.launch.knot.KnotClient",
                "libraries": [],
                "arguments": {"jvm": ["-DFabricMcEmu=1"], "game": []},
            }), encoding="utf-8")

            cmd = al.build_launch_command_python(mc_dir, f_id, {
                "executablePath": "/usr/bin/java",
                "username": "Steve",
                "jvmArguments": ["-Xmx4G"],
            })
            self.assertEqual(cmd[0], "/usr/bin/java")
            self.assertIn("-Xmx4G", cmd)
            self.assertIn("-DFabricMcEmu=1", cmd)
            self.assertIn("net.fabricmc.loader.impl.launch.knot.KnotClient", cmd)
            self.assertIn("Steve", cmd)

    def test_rust_phase2_processor_contracts_and_zero_unwrap(self) -> None:
        al_rs = (ROOT / "rust_core" / "src" / "astren_launch.rs").read_text(encoding="utf-8")
        self.assertNotIn(".unwrap()", al_rs)
        self.assertIn("fn run_install_profile_processors", al_rs)
        self.assertIn("fn install_neoforge_or_forge", al_rs)
        self.assertIn("fn resolve_neoforge_version", al_rs)
        self.assertIn("fn resolve_forge_version", al_rs)
        self.assertIn('"phase": 2', al_rs)
        self.assertIn('"minecraft_launcher_lib_required": false', al_rs)

    def test_astren_launch_command_builder_uses_rust_astren_launch_cmd_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            engine = al.AstrenLaunch(Path(tmp))
            fake_cmd = {"ok": True, "cmd": ["java", "-Xmx4G", "net.fabricmc.loader.impl.launch.knot.KnotClient"], "missing_libs": []}
            with patch.object(al, "rust_astren_launch_cmd", return_value=fake_cmd) as mock_al, \
                 patch.object(al, "rust_build_launch_cmd") as mock_legacy:
                res = engine.build_launch_command({"version_id": "fabric-loader-0.16.10-1.21.4"})
            self.assertEqual(res, fake_cmd)
            mock_al.assert_called_once()
            mock_legacy.assert_not_called()

    def test_rust_source_and_bridge_contracts_phase1(self) -> None:
        # Bridge exports & capability registry
        for cap in (
            "astren-launch-info",
            "astren-launch-plan",
            "astren-launch-install",
            "astren-launch-verify",
            "astren-launch-cmd",
        ):
            self.assertIn(cap, rust_bridge.RUST_CAPABILITIES)

        for fn_name in (
            "rust_astren_launch_info",
            "rust_astren_launch_plan",
            "rust_astren_launch_install",
            "rust_astren_launch_verify",
            "rust_astren_launch_cmd",
        ):
            self.assertTrue(callable(getattr(rust_bridge, fn_name)))

        # Rust source contracts
        main_rs = (ROOT / "rust_core" / "src" / "main.rs").read_text(encoding="utf-8")
        self.assertIn("mod astren_launch;", main_rs)
        for cmd in (
            'Some("astren-launch-info")',
            'Some("astren-launch-plan")',
            'Some("astren-launch-install")',
            'Some("astren-launch-verify")',
            'Some("astren-launch-cmd")',
        ):
            self.assertIn(cmd, main_rs)

        al_rs = (ROOT / "rust_core" / "src" / "astren_launch.rs").read_text(encoding="utf-8")
        self.assertIn("pub fn cmd_info", al_rs)
        self.assertIn("pub fn cmd_plan", al_rs)
        self.assertIn("pub fn cmd_install", al_rs)
        self.assertIn("pub fn cmd_verify", al_rs)
        self.assertIn("pub fn cmd_build_cmd", al_rs)
        self.assertIn("is_supported_mc_1_20_plus", al_rs)
        self.assertIn("validate_modded_loader", al_rs)
        self.assertIn('"vanilla_supported": false', al_rs)

        # UI removes Vanilla loader choices while keeping vanilla_clean backdrop theme
        ui_html = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('<option value="vanilla">Vanilla</option>', ui_html)
        self.assertNotIn('data-loader-pill="vanilla"', ui_html)
        self.assertNotIn('data-pw-loader="vanilla"', ui_html)
        self.assertIn('<option value="vanilla_clean">Vanilla Clean</option>', ui_html)


    def test_turbo_v21_rust_and_python_optimizations(self) -> None:
        al_rs = (ROOT / "rust_core" / "src" / "astren_launch.rs").read_text(encoding="utf-8")
        self.assertNotIn(".unwrap()", al_rs)
        for marker in (
            "struct MirrorHealth",
            "fn auto_worker_count",
            "fn is_file_valid_mode",
            "vec![0u8; 262144]",
            "lpt_largest_first_scheduling",
            "adaptive_mirror_circuit_breaker",
            "parallel_sha1_verify",
            "2.1.0-turbo",
        ):
            self.assertIn(marker, al_rs)

        # Verify Python O(1) verification fingerprint cache hit & automatic invalidation
        with tempfile.TemporaryDirectory() as tmp:
            mc_dir = Path(tmp)
            v_id = "fabric-loader-0.16.10-1.21.4"
            v_dir = mc_dir / "versions" / v_id
            v_dir.mkdir(parents=True)
            v_json = v_dir / f"{v_id}.json"
            v_json.write_text('{"id": "fabric-loader-0.16.10-1.21.4"}', encoding="utf-8")

            engine = al.AstrenLaunch(mc_dir)
            fake_ok = {"ok": True, "verified_files": 42, "missing_count": 0, "threads": 8, "elapsed_ms": 14}
            with patch.object(al, "rust_astren_launch_verify", return_value=fake_ok) as mock_v:
                r1 = engine.verify_installation(v_id)
                r2 = engine.verify_installation(v_id)
                self.assertTrue(r1["ok"])
                self.assertTrue(r2["cached"])
                self.assertEqual(mock_v.call_count, 1)

                # Mutating version JSON invalidates cache automatically
                v_json.write_text('{"id": "fabric-loader-0.16.10-1.21.4", "extra": true}', encoding="utf-8")
                r3 = engine.verify_installation(v_id)
                self.assertFalse(r3.get("cached", False))
                self.assertEqual(mock_v.call_count, 2)



    def test_audit_fixes_log4j2_quickplay_argfile_and_neoforge_1201(self) -> None:
        import json as _json
        import threading
        from launcher.download_manager import DownloadCancelledError

        with tempfile.TemporaryDirectory() as tmp:
            mc_dir = Path(tmp)
            bdir = mc_dir / "versions" / "1.21.4"
            bdir.mkdir(parents=True)
            (bdir / "1.21.4.jar").write_bytes(b"jar")
            (mc_dir / "assets" / "log_configs").mkdir(parents=True)
            (mc_dir / "assets" / "log_configs" / "client-1.12.xml").write_text("<Configuration/>", encoding="utf-8")
            (bdir / "1.21.4.json").write_text(_json.dumps({
                "id": "1.21.4",
                "type": "release",
                "mainClass": "net.minecraft.client.main.Main",
                "assetIndex": {"id": "19"},
                "logging": {
                    "client": {
                        "argument": "-Dlog4j.configurationFile=${path}",
                        "file": {"id": "client-1.12.xml"},
                    }
                },
                "libraries": [],
                "arguments": {
                    "jvm": ["-cp", "${classpath}"],
                    "game": [
                        "--username", "${auth_player_name}",
                        "--clientId", "${clientid}",
                        "--xuid", "${auth_xuid}",
                        {"rules": [{"action": "allow", "features": {"is_quick_play_multiplayer": True}}], "value": ["--quickPlayMultiplayer", "${quickPlayMultiplayer}"]},
                    ],
                },
            }), encoding="utf-8")

            f_id = "fabric-loader-0.16.10-1.21.4"
            fdir = mc_dir / "versions" / f_id
            fdir.mkdir(parents=True)
            (fdir / f"{f_id}.json").write_text(_json.dumps({
                "id": f_id,
                "inheritsFrom": "1.21.4",
                "mainClass": "net.fabricmc.loader.impl.launch.knot.KnotClient",
                "libraries": [],
                "arguments": {"jvm": [], "game": []},
            }), encoding="utf-8")

            # log4j2 + QuickPlay + clientid/xuid in Python fallback
            cmd = al.build_launch_command_python(mc_dir, f_id, {
                "executablePath": "/usr/bin/java",
                "username": "Steve",
                "clientId": "cid-42",
                "xuid": "xuid-77",
                "quickPlayMultiplayer": "mc.example.org:25565",
            })
            self.assertTrue(any(a.startswith("-Dlog4j.configurationFile=") and "client-1.12.xml" in a for a in cmd))
            self.assertIn("cid-42", cmd)
            self.assertIn("xuid-77", cmd)
            self.assertIn("--quickPlayMultiplayer", cmd)
            self.assertIn("mc.example.org:25565", cmd)

            # @argfile mode in Python fallback
            af_cmd = al.build_launch_command_python(mc_dir, f_id, {
                "executablePath": "/usr/bin/java",
                "username": "Steve",
                "useArgfile": True,
            })
            self.assertEqual(len(af_cmd), 2)
            self.assertTrue(af_cmd[1].startswith("@"))
            self.assertIn("client-1.12.xml", Path(af_cmd[1][1:]).read_text(encoding="utf-8"))

            # cancel_event propagates DownloadCancelledError from rust_astren_launch_install
            engine = al.AstrenLaunch(mc_dir)
            ev = threading.Event()
            ev.set()
            with patch.object(al, "rust_astren_launch_install", return_value={"ok": False, "cancelled": True}):
                with self.assertRaises(DownloadCancelledError):
                    engine.install_modded("1.21.4", "fabric", cancel_event=ev)

            # NeoForge 1.20.1 uses legacy net.neoforged:forge endpoint
            with patch.object(al, "resilient_fetch_json", return_value={"versions": ["1.20.1-47.1.100", "1.20.1-47.1.106"]}) as mock_fetch:
                v1201 = al._resolve_neoforge_version_py("1.20.1")
            self.assertEqual(v1201, "1.20.1-47.1.106")
            self.assertIn("net/neoforged/forge", mock_fetch.call_args[0][0])

        # Verify rust_bridge passes --stdin and engine checks sha512 for mrpack
        rb_src = (ROOT / "launcher" / "rust_bridge.py").read_text(encoding="utf-8")
        self.assertIn('"astren-launch-cmd", "--stdin"', rb_src)
        self.assertIn("cancel_event: threading.Event | None = None", rb_src)
        eng_src = (ROOT / "launcher" / "engine.py").read_text(encoding="utf-8")
        self.assertIn("hashlib.sha512()", eng_src)
        self.assertIn("cancel_event=self.downloads.get_cancel_event(", eng_src)

if __name__ == "__main__":
    unittest.main()
