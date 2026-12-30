"""Tests for native Rust launch_engine.rs integration and Edition 2024 / ureq safety."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


class RustLaunchEngineTest(unittest.TestCase):
    def test_launch_engine_rs_edition2024_and_ureq_safe(self) -> None:
        rs_file = ROOT / "rust_core" / "src" / "launch_engine.rs"
        self.assertTrue(rs_file.is_file(), "rust_core/src/launch_engine.rs missing")
        src = rs_file.read_text(encoding="utf-8")
        # ureq json feature is disabled in Cargo.toml; must use into_string + serde_json::from_str
        self.assertNotIn(".into_json()", src)
        self.assertNotIn("env::set_var(", src)
        self.assertIn("pub fn cmd_build_launch_cmd", src)
        self.assertIn("pub fn cmd_preflight_audit", src)
        self.assertIn("pub fn cmd_discover_java", src)
        self.assertIn("pub fn cmd_check_github_release", src)

        main_rs = (ROOT / "rust_core" / "src" / "main.rs").read_text(encoding="utf-8")
        self.assertIn("mod launch_engine;", main_rs)
        for cmd in ("build-launch-cmd", "preflight-audit", "discover-java", "check-github-release"):
            self.assertIn(f'Some("{cmd}")', main_rs)
            self.assertIn(f'"{cmd}"', main_rs)

    def test_rust_bridge_exposes_launch_engine_helpers(self) -> None:
        from launcher import rust_bridge

        for fn_name in (
            "rust_build_launch_cmd",
            "rust_preflight_audit",
            "rust_discover_java",
            "rust_check_github_release",
        ):
            self.assertTrue(callable(getattr(rust_bridge, fn_name, None)), f"Missing {fn_name}")

        fake_cmd = {"ok": True, "cmd": ["/usr/bin/java", "-cp", "a.jar", "net.minecraft.client.main.Main"]}
        with mock.patch("launcher.rust_bridge._run_rust_json", return_value=fake_cmd):
            res = rust_bridge.rust_build_launch_cmd({"version_id": "1.21.4"})
            self.assertEqual(res, fake_cmd)

    def test_java_manager_uses_rust_discover_java_when_available(self) -> None:
        from launcher.config import ConfigStore
        from launcher.java_manager import JavaManager

        with tempfile.TemporaryDirectory() as tmp:
            fake_java = Path(tmp) / "java"
            fake_java.write_bytes(b"bin")
            cfg = ConfigStore(Path(tmp) / "cfg.json")
            jm = JavaManager(cfg)
            with mock.patch(
                "launcher.rust_bridge.rust_discover_java",
                return_value=[{"path": str(fake_java), "major": 21, "raw": "openjdk 21.0.5"}],
            ):
                found = jm.detect_local_javas(force_refresh=True)
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0]["major"], 21)
            self.assertEqual(found[0]["engine"], "rust")


if __name__ == "__main__":
    unittest.main()
