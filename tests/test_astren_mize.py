"""Comprehensive unit & integration tests for AstrenMize v1.0 (Optimizer + Ember Slate In-Game UI)."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestAstrenMize(unittest.TestCase):
    def test_mize_manager_defaults_presets_and_sync(self) -> None:
        from launcher.mize_manager import (
            apply_mize_preset,
            get_mize_status,
            load_mize_config,
            save_mize_config,
            sync_mize_for_launch,
        )

        with tempfile.TemporaryDirectory() as td:
            gdir = Path(td)
            cfg = load_mize_config(gdir)
            self.assertTrue(cfg["enabled"])
            self.assertEqual(cfg["activePreset"], "balanced")
            self.assertEqual(cfg["backdropTheme"], "ember_night")
            self.assertEqual(cfg["capePreset"], "ember_core")
            self.assertEqual(len(cfg["optimizations"]), 22)

            # Apply Competitive Max FPS preset
            comp = apply_mize_preset(gdir, "competitive")
            self.assertEqual(comp["activePreset"], "competitive")
            self.assertEqual(comp["optimizations"]["entity_cull_distance"]["value"], 48)
            self.assertEqual(comp["optimizations"]["particle_throttle"]["value"], 250)

            # Update theme & free local cape
            comp["backdropTheme"] = "arctic_frost"
            comp["capePreset"] = "carbon_gold"
            comp["lastServerName"] = "Hypixel"
            comp["lastServerIp"] = "mc.hypixel.net"
            save_mize_config(gdir, comp)

            status = get_mize_status(gdir)
            self.assertTrue(status["ok"])
            self.assertTrue(status["zeroServer"])
            self.assertTrue(status["zeroPaywall"])
            self.assertEqual(status["backdropTheme"], "arctic_frost")
            self.assertEqual(status["capePreset"], "carbon_gold")
            self.assertEqual(status["totalOptimizations"], 22)

            # Test JAR deployment + stale cleanup via sync_mize_for_launch
            fake_cache = gdir / "fake_cache"
            fake_cache.mkdir()
            jar = fake_cache / "astren-mize-1.21.4-fabric-1.0.0.jar"
            jar.write_bytes(b"PK\x03\x04fakejar")
            res = sync_mize_for_launch(gdir, "1.21.4", "fabric", cache_dir=fake_cache)
            self.assertTrue(res["active"])
            self.assertTrue((gdir / "mods" / jar.name).is_file())
            self.assertTrue((gdir / "config" / "astren_mize.json").is_file())

            # Disabling cleans up JAR
            off = sync_mize_for_launch(gdir, "1.21.4", "fabric", enabled_override=False)
            self.assertFalse(off["active"])
            self.assertFalse((gdir / "mods" / jar.name).is_file())

    def test_mize_mod_structure_and_zero_purple_guardrail(self) -> None:
        mize_root = ROOT / "astren-mize"
        self.assertTrue((mize_root / "LICENSE").is_file())
        self.assertTrue((mize_root / "src/main/resources/fabric.mod.json").is_file())
        self.assertTrue((mize_root / "src/main/resources/astren_mize.mixins.json").is_file())

        required_classes = [
            "MizeClient.java",
            "render/MizeDraw.java",
            "render/AstrenTitleScreen.java",
            "render/AstrenMizeScreen.java",
            "render/AstrenWardrobeScreen.java",
            "mixin/TitleScreenMixin.java",
            "mixin/WindowTitleMixin.java",
            "mixin/PauseScreenMixin.java",
            "mixin/FpsLimitMixin.java",
            "mixin/ParticleLimitMixin.java",
        ]
        for base in [
            mize_root / "src/main/java/com/astrenclient/mize",
            mize_root / "versions/1.20-1.21/src/main/java/com/astrenclient/mize",
        ]:
            for rel in required_classes:
                f = base / rel
                self.assertTrue(f.is_file(), f"Missing {f}")
                text = f.read_text(encoding="utf-8")
                self.assertNotIn("9161FF", text.upper())
                self.assertNotIn("A855F7", text.upper())

    def test_mize_java17_core_self_test(self) -> None:
        if not shutil.which("javac") or not shutil.which("java"):
            self.skipTest("JDK not available")
        with tempfile.TemporaryDirectory() as td:
            core_files = sorted(str(p) for p in (ROOT / "astren-mize/core/src/main/java/com/astrenclient/mize/core").glob("*.java"))
            test_file = str(ROOT / "astren-mize/core/src/test/java/com/astrenclient/mize/core/MizeCoreSelfTest.java")
            c = subprocess.run(["javac", "-d", td, *core_files, test_file], capture_output=True, text=True, check=False)
            self.assertEqual(c.returncode, 0, c.stderr)
            r = subprocess.run(["java", "-cp", td, "com.astrenclient.mize.core.MizeCoreSelfTest"], capture_output=True, text=True, check=False)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("ALL 58 CHECKS PASSED", r.stdout)

    def test_engine_and_app_wire_mize(self) -> None:
        from launcher.mize_manager import _select_mize_adapter_dir
        engine_src = (ROOT / "launcher/engine.py").read_text(encoding="utf-8")
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("sync_mize_for_launch", engine_src)
        self.assertIn("minecraft_dir=MINECRAFT_DIR", engine_src)
        self.assertIn("java_path=java_exe", engine_src)
        self.assertIn("def get_mize_config", app_src)
        self.assertIn("def save_mize_config", app_src)
        self.assertIn("def apply_mize_preset", app_src)
        self.assertEqual(
            _select_mize_adapter_dir(ROOT, "26.4"),
            ROOT / "astren-mize/src/main/java",
        )
        self.assertEqual(
            _select_mize_adapter_dir(ROOT, "1.21.4"),
            ROOT / "astren-mize/versions/1.20-1.21/src/main/java",
        )
        # Verify MC 26.4 TitleScreen has asymmetric layout + bouncing yellow splashes + ClientTickEvents swap
        ts26 = (ROOT / "astren-mize/src/main/java/com/astrenclient/mize/render/AstrenTitleScreen.java").read_text(encoding="utf-8")
        ep26 = (ROOT / "astren-mize/src/main/java/com/astrenclient/mize/platform/FabricEntrypoint.java").read_text(encoding="utf-8")
        self.assertIn("drawSplash", ts26)
        self.assertIn("nextSplash", ts26)
        self.assertIn("ClientTickEvents.END_CLIENT_TICK", ep26)
        self.assertIn("setScreenAndShow(new AstrenTitleScreen())", ep26)


    def test_build_size_reduction_guardrails(self) -> None:
        spec = (ROOT / "AstrenClient.spec").read_text(encoding="utf-8")
        appimg = (ROOT / "build_appimage.sh").read_text(encoding="utf-8")
        cargo = (ROOT / "rust_core/Cargo.toml").read_text(encoding="utf-8")
        self.assertIn("libLLVM", spec)
        self.assertIn("libicudata", spec)
        self.assertIn("astren-mize/core/src/main/java", spec)
        self.assertIn("strip --strip-debug", appimg)
        self.assertIn('strip = "symbols"', cargo.split("[profile.release-fast]")[1])

    def test_fps_perf_engine_and_mods_safety(self) -> None:
        from launcher.config import DEFAULT_CONFIG
        from launcher.fps_perf import run_fps_perf_startup_scan

        # Default MC version is 26.4 and FPS-PERF can_edit_mods is False by default
        self.assertEqual(DEFAULT_CONFIG["last_version"], "26.4")
        self.assertTrue(DEFAULT_CONFIG["fps_perf"]["enabled"])
        self.assertFalse(DEFAULT_CONFIG["fps_perf"]["can_edit_mods"])

        class _MemCfg:
            def __init__(self):
                self.data = {"fps_perf.enabled": True, "fps_perf.can_edit_mods": False}
            def get(self, k, d=None):
                return self.data.get(k, d)
            def set(self, k, v):
                self.data[k] = v

        with tempfile.TemporaryDirectory() as td:
            gdir = Path(td)
            mods = gdir / "mods"
            mods.mkdir()
            sentinel = mods / "user_custom_mod.jar"
            sentinel.write_bytes(b"custom")
            cfg = _MemCfg()
            rep = run_fps_perf_startup_scan(cfg, game_dir=gdir)
            self.assertTrue(rep["ok"])
            self.assertFalse(rep["can_edit_mods"])
            self.assertFalse(rep["mods_edited"])
            self.assertEqual(rep["mods_policy"], "protected_read_only")
            self.assertIn(rep["mode"], {"low_end", "balanced", "max_fps"})
            self.assertTrue(sentinel.is_file())
            self.assertTrue((gdir / "config" / "astren_mize.json").is_file())

        html = (ROOT / "ui/index.html").read_text(encoding="utf-8")
        self.assertIn('id="set-fps-perf-edit-mods"', html)
        self.assertIn("FPS-PERF can edit mods", html)

if __name__ == "__main__":
    unittest.main()

    def test_ember_ui_pack_generation_and_options_sync(self) -> None:
        import zipfile
        from launcher.ember_ui_pack import PACK_OPTION_ENTRY, sync_ember_ui_pack

        with tempfile.TemporaryDirectory() as td:
            gdir = Path(td)
            opts = gdir / "options.txt"
            opts.write_text('resourcePacks:["vanilla","file/UserPack.zip"]\n', encoding="utf-8")

            res = sync_ember_ui_pack(gdir, enabled=True, theme_id="ember_night")
            self.assertTrue(res["ok"])
            pack = Path(str(res["pack"]))
            self.assertTrue(pack.is_file())

            with zipfile.ZipFile(pack) as zf:
                names = set(zf.namelist())
                for required in (
                    "pack.mcmeta",
                    "pack.png",
                    "assets/minecraft/textures/gui/sprites/widget/button.png",
                    "assets/minecraft/textures/gui/sprites/widget/button_highlighted.png",
                    "assets/minecraft/textures/gui/sprites/widget/slider_handle.png",
                    "assets/minecraft/textures/gui/sprites/widget/checkbox_selected.png",
                    "assets/minecraft/textures/gui/sprites/widget/tab_selected.png",
                    "assets/minecraft/textures/gui/sprites/widget/text_field_highlighted.png",
                    "assets/minecraft/textures/gui/sprites/widget/scroller.png",
                    "assets/minecraft/textures/gui/menu_background.png",
                    "assets/minecraft/textures/gui/menu_list_background.png",
                ):
                    self.assertIn(required, names, f"Missing {required}")
                    if required.endswith(".png"):
                        self.assertTrue(zf.read(required).startswith(b"\x89PNG\r\n\x1a\n"))

            opts_text = opts.read_text(encoding="utf-8")
            self.assertIn("file/UserPack.zip", opts_text)
            self.assertIn(PACK_OPTION_ENTRY, opts_text)

            sync_ember_ui_pack(gdir, enabled=False)
            opts_after = opts.read_text(encoding="utf-8")
            self.assertIn("file/UserPack.zip", opts_after)
            self.assertNotIn(PACK_OPTION_ENTRY, opts_after)
