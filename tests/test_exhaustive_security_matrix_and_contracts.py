"""Exhaustive security, combinatorial matrix, i18n placeholder, mod metadata, and recovery tests.

Covers:
1. Security & adversarial validators (path traversal, symlink escape, SSRF, Windows reserved names, shell injection)
2. Exhaustive JVM flags matrix (all presets x Java 8/17/21/24 x RAM 512MB..32GB x Win/macOS/Linux)
3. Crash Doctor real-world Minecraft crash logs (OOM, Mixin, LWJGL/GLFW, Java version mismatch, culprit mod)
4. Updater semver ordering & 1-bit tamper SHA-256 verification
5. Hardware tuner 7-tier monotonicity, RAM clamping & Java version recommendations
6. AstrenShifter preset export/import round-trip & adversarial coordinate/type fuzzing
7. i18n EN/AR key + {placeholder} parity & HTML data-i18n completeness
8. JS<->LauncherBridge API parity, zero unsafe JS primitives, Fabric mod/mixin JSON -> Java file integrity, offline UUID determinism
"""
from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import struct
import tempfile
import unittest
import uuid
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


class TestSecurityAndAdversarialValidators(unittest.TestCase):
    """Adversarial security tests against path traversal, SSRF, and injection."""

    def test_resolve_within_dir_blocks_traversal_nulls_and_symlinks(self) -> None:
        from launcher.validators import resolve_within_dir

        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "sandbox"
            base.mkdir()
            outside = Path(td) / "secret.txt"
            outside.write_text("top-secret", encoding="utf-8")

            # Valid nested path must succeed
            ok = resolve_within_dir(base, "mods/astren.jar")
            self.assertTrue(str(ok).startswith(str(base.resolve())))

            # Traversal & absolute escapes must raise ValueError
            for bad in (
                "../secret.txt",
                "mods/../../secret.txt",
                str(outside),
                "mods/\x00evil.jar",
            ):
                with self.assertRaises(ValueError, msg=f"Failed to block traversal: {bad!r}"):
                    resolve_within_dir(base, bad)

            # Symlink pointing outside base_dir must be blocked
            link = base / "escape_link"
            try:
                link.symlink_to(outside)
            except OSError:
                return
            with self.assertRaises(ValueError, msg="Failed to block symlink escape!"):
                resolve_within_dir(base, "escape_link")

    def test_validate_safe_filename_blocks_windows_reserved_and_separators(self) -> None:
        from launcher.validators import validate_safe_filename

        for good in ("astren-mize-1.0.0.jar", "My_World_2026.zip", "config.json"):
            self.assertEqual(validate_safe_filename(good), good)

        bad_names = [
            "",
            "   ",
            ".",
            "..",
            "../evil.jar",
            "sub/file.jar",
            "sub\\file.jar",
            "bad\x00name.jar",
            "CON",
            "con.txt",
            "NUL",
            "PRN.log",
            "AUX",
            "COM1",
            "LPT1",
        ]
        for bad in bad_names:
            with self.assertRaises(ValueError, msg=f"Failed to reject unsafe filename: {bad!r}"):
                validate_safe_filename(bad)

    def test_validate_https_url_blocks_non_https_and_host_mismatch(self) -> None:
        from launcher.validators import validate_https_url

        self.assertEqual(
            validate_https_url("https://api.modrinth.com/v2/search", allowed_hosts={"api.modrinth.com"}),
            "https://api.modrinth.com/v2/search",
        )
        for bad in (
            "",
            "http://api.modrinth.com/v2/search",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "ftp://example.com/a.jar",
            "https://evil.example.com/payload.jar",
        ):
            with self.assertRaises(
                ValueError,
                msg=f"Failed to reject URL: {bad!r}",
            ):
                validate_https_url(bad, allowed_hosts={"api.modrinth.com"})

    def test_validate_server_address_and_username_adversarial(self) -> None:
        from launcher.validators import validate_english_username, validate_server_address

        for good_addr in ("blocksmc.com", "play.hypixel.net:25565", "192.168.1.10:19132"):
            self.assertEqual(validate_server_address(good_addr), good_addr)

        for bad_addr in ("", "bad host.com", "evil.com;rm -rf /", "evil.com:0", "evil.com:99999", "evil.com:-1", "evil.com\nid"):
            with self.assertRaises(ValueError, msg=f"Failed to reject server address: {bad_addr!r}"):
                validate_server_address(bad_addr)

        for good_user in ("ItzOmarFire", "Steve_123", "abc"):
            self.assertEqual(validate_english_username(good_user), good_user)

        for bad_user in ("", "ab", "a" * 17, "bad user", "عمر", "user;drop", "user\x00"):
            with self.assertRaises(ValueError, msg=f"Failed to reject username: {bad_user!r}"):
                validate_english_username(bad_user)


class TestJvmFlagsExhaustiveMatrix(unittest.TestCase):
    """Combinatorial matrix across all JVM presets, Java versions, RAM sizes, and OSes."""

    def test_all_presets_x_java_versions_x_ram_x_os_zero_conflicts(self) -> None:
        from launcher.fps_optimizer import build_optimized_jvm_args

        presets = ("astren_ultra", "astren_cloor", "astren_lokey", "astren_lite", "zgc", "fps", "aikar", "custom")
        javas = (8, 17, 21, 24)
        ram_pairs = ((512, 1024), (1024, 4096), (2048, 16384), (4096, 32768))
        oses = (
            ("windows", True, False),
            ("macos", False, True),
            ("linux", False, False),
        )

        checked = 0
        with mock.patch("launcher.fps_optimizer.rust_build_jvm_args", return_value=None):
            for os_name, is_win, is_mac in oses:
                with mock.patch("launcher.fps_optimizer.is_windows", return_value=is_win), \
                     mock.patch("launcher.fps_optimizer.is_macos", return_value=is_mac):
                    for preset in presets:
                        for jver in javas:
                            for min_mb, max_mb in ram_pairs:
                                flags = build_optimized_jvm_args(
                                    preset, jver, min_mb, max_mb,
                                    custom_args="-XX:+UseG1GC" if preset == "custom" else "",
                                    mc_version="1.8.9" if jver == 8 else "1.21.4",
                                )
                                checked += 1
                                self.assertTrue(len(flags) >= 10, f"Too few flags for {os_name}/{preset}/J{jver}/{max_mb}")
                                # 1. Zero duplicate flags
                                self.assertEqual(len(flags), len(set(flags)), f"Duplicate flags in {preset}/J{jver}: {flags}")
                                # 2. Never both G1GC and ZGC simultaneously
                                has_g1 = "-XX:+UseG1GC" in flags
                                has_zgc = "-XX:+UseZGC" in flags
                                self.assertFalse(has_g1 and has_zgc, f"Conflicting GCs in {preset}/J{jver}")
                                # 3. ZGenerational only on Java 21..23 (removed/deprecated in 24+, invalid <21)
                                if "-XX:+ZGenerational" in flags:
                                    self.assertTrue(21 <= jver < 24, f"-XX:+ZGenerational invalid on Java {jver} ({preset})")
                                # 4. Log4Shell protection always active
                                self.assertIn("-Dlog4j2.formatMsgNoLookups=true", flags)
                                # 5. CompressedOops disabled above 30720MB (32GB+ heap)
                                if max_mb > 30720:
                                    self.assertNotIn("-XX:+UseCompressedOops", flags)
                                # 6. OS-specific flags strictly scoped
                                if is_mac:
                                    self.assertIn("-XstartOnFirstThread", flags)
                                else:
                                    self.assertNotIn("-XstartOnFirstThread", flags)
                                if is_win:
                                    self.assertIn("-Dsun.java2d.d3d=false", flags)
                                else:
                                    self.assertNotIn("-Dsun.java2d.d3d=false", flags)

        self.assertEqual(checked, len(presets) * len(javas) * len(ram_pairs) * len(oses))


class TestCrashDoctorRealWorldPatterns(unittest.TestCase):
    """Feed real Minecraft crash logs into Crash Doctor and verify accurate diagnosis."""

    def test_diagnoses_major_crash_categories_and_clean_exit(self) -> None:
        from launcher.crash_doctor import analyze_crash_log, extract_culprit_mod

        # Clean exit returns None
        self.assertIsNone(analyze_crash_log(["[main/INFO]: Stopping!"], exit_code=0))

        # OOM
        oom = analyze_crash_log(
            ["java.lang.OutOfMemoryError: Java heap space", "at net.minecraft.client.Minecraft.run()"],
            exit_code=1,
        )
        self.assertIsNotNone(oom)
        self.assertTrue(any(k in json.dumps(oom).lower() for k in ("ram", "memory", "heap", "oom")))

        # Java version mismatch
        jver = analyze_crash_log(
            ["java.lang.UnsupportedClassVersionError: class file version 65.0, this Java Runtime only recognizes up to 61.0"],
            exit_code=1,
        )
        self.assertIsNotNone(jver)
        self.assertIn("java", json.dumps(jver).lower())

        # GLFW / OpenGL driver error
        gl = analyze_crash_log(
            ["GLFW error 65542: WGL: The driver does not appear to support OpenGL"],
            exit_code=-1,
        )
        self.assertIsNotNone(gl)
        self.assertTrue(any(k in json.dumps(gl).lower() for k in ("gpu", "opengl", "driver", "graphics")))

        # Mixin crash with culprit mod
        mixin_lines = [
            "org.spongepowered.asm.mixin.transformer.throwables.MixinTransformerError: An unexpected critical error was encountered",
            "Caused by: org.spongepowered.asm.mixin.injection.throwables.InvalidInjectionException",
            "from mod sodium (sodium-fabric-0.5.8.jar)",
        ]
        mx = analyze_crash_log(mixin_lines, exit_code=1)
        self.assertIsNotNone(mx)
        culprit = extract_culprit_mod(mixin_lines)
        self.assertIsInstance(culprit, str)
        # Adversarial empty / binary garbage never crashes extract_culprit_mod
        self.assertEqual(extract_culprit_mod([]), "")
        self.assertIsInstance(extract_culprit_mod(["\x00\xff\xfe", "a" * 50000]), str)


class TestUpdaterAndSha256Integrity(unittest.TestCase):
    """Verify semver parsing edge cases and 1-bit tamper detection in SHA-256 verifier."""

    def test_parse_semver_ordering_and_garbage_resilience(self) -> None:
        from launcher.updater import parse_semver

        self.assertLess(parse_semver("1.0.0"), parse_semver("1.0.1"))
        self.assertLess(parse_semver("1.2.0"), parse_semver("1.10.0"))
        self.assertEqual(parse_semver("v1.0.0"), parse_semver("1.0.0"))
        self.assertGreater(parse_semver("26.4"), parse_semver("1.21.4"))
        # Malformed strings never crash
        for weird in ("", "   ", "dev-build", "v", "1.2.x"):
            self.assertIsInstance(parse_semver(weird), tuple)

    def test_verify_update_sha256_detects_single_bit_tamper(self) -> None:
        from launcher.updater import verify_update_sha256

        with tempfile.TemporaryDirectory() as td:
            payload = Path(td) / "AstrenClient-update.zip"
            data = bytearray(b"AstrenClient v1.0.0 authentic release payload" * 100)
            payload.write_bytes(bytes(data))
            good_hash = hashlib.sha256(bytes(data)).hexdigest()

            # Direct hex hash matches
            res_ok = verify_update_sha256(payload, good_hash)
            self.assertTrue(res_ok.get("ok"), f"Expected valid hash to pass: {res_ok}")

            # Manifest file matches
            manifest = Path(td) / "SHA256SUMS.txt"
            manifest.write_text(f"{good_hash}  AstrenClient-update.zip\n", encoding="utf-8")
            res_manifest = verify_update_sha256(payload, manifest)
            self.assertTrue(res_manifest.get("ok"), f"Expected valid manifest to pass: {res_manifest}")

            # Flip 1 single bit in payload -> MUST fail!
            data[42] ^= 0x01
            payload.write_bytes(bytes(data))
            res_bad = verify_update_sha256(payload, good_hash)
            self.assertFalse(res_bad.get("ok"), "1-bit tampered update file was NOT rejected!")


class TestHardwareTunerAndJavaRecommendations(unittest.TestCase):
    """Boundary tests for RAM clamping, 7-tier hardware profiling, and Java version mapping."""

    def test_clamp_safe_ram_mb_never_exceeds_host_or_drops_below_floor(self) -> None:
        from launcher.hardware_tuner import clamp_safe_ram_mb

        for total_mb in (2048, 4096, 8192, 16384, 32768, 65536):
            for req in (-500, 0, 256, 1024, 4096, 16384, 131072):
                clamped = clamp_safe_ram_mb(req, total_ram_mb=total_mb)
                self.assertGreaterEqual(clamped, 512, f"Clamped RAM below 512MB for req={req}, total={total_mb}")
                self.assertLess(clamped, total_mb, f"Clamped RAM >= total host RAM for req={req}, total={total_mb}")

    def test_7_tier_progression_and_jvm_preset_recommendations(self) -> None:
        from launcher.hardware_tuner import classify_sub_tier, compute_tier_profile, recommend_optimal_jvm_preset

        samples = [
            (2048, 2),
            (4096, 4),
            (8192, 4),
            (16384, 8),
            (32768, 12),
            (65536, 16),
        ]
        prev_max_ram = 0
        for ram_mb, cores in samples:
            tier, sub = classify_sub_tier(total_ram_mb=ram_mb, cpu_cores=cores)
            self.assertTrue(tier and sub)
            prof = compute_tier_profile(tier, total_ram_mb=ram_mb, cpu_cores=cores)
            self.assertIn("ram_mb", prof)
            self.assertGreaterEqual(prof["ram_mb"], prev_max_ram)
            prev_max_ram = prof["ram_mb"]
            preset = recommend_optimal_jvm_preset(ram_mb, cores, java_major=21)
            self.assertIsInstance(preset, str)
            self.assertTrue(len(preset) > 0)

    def test_recommend_java_major_across_mc_eras(self) -> None:
        from launcher.java_manager import recommend_java_major

        self.assertEqual(recommend_java_major("1.8.9"), 8)
        self.assertEqual(recommend_java_major("1.12.2"), 8)
        self.assertEqual(recommend_java_major("1.18.2"), 17)
        self.assertEqual(recommend_java_major("1.20.1"), 17)
        self.assertGreaterEqual(recommend_java_major("1.21.4"), 21)
        self.assertGreaterEqual(recommend_java_major("26.4"), 21)


class TestShifterProfileRoundTripAndFuzzing(unittest.TestCase):
    """Test AstrenShifter config export/import round-trip and adversarial payload normalization."""

    def test_shifter_presets_export_import_round_trip(self) -> None:
        from launcher.shifter_manager import (
            apply_shifter_preset,
            export_shifter_profile,
            import_shifter_profile,
            load_shifter_config,
        )

        with tempfile.TemporaryDirectory() as td:
            src_dir = Path(td) / "inst_src"
            dst_dir = Path(td) / "inst_dst"
            src_dir.mkdir()
            dst_dir.mkdir()

            for preset in ("pvp", "esports", "bedwars", "crystal", "fps", "survival", "minimal"):
                applied = apply_shifter_preset(src_dir, preset)
                self.assertIsInstance(applied, dict)
                exported = export_shifter_profile(src_dir)
                parsed = json.loads(exported)
                self.assertIsInstance(parsed, dict)

                imported = import_shifter_profile(dst_dir, exported)
                reloaded = load_shifter_config(dst_dir)
                self.assertEqual(imported.get("modules"), reloaded.get("modules"))

    def test_shifter_normalize_sanitizes_adversarial_types_and_coords(self) -> None:
        from launcher.shifter_manager import normalize_shifter_config

        evil_inputs = [
            None,
            {},
            {"modules": "not-a-dict", "hudScale": "NaN", "theme": 12345},
            {
                "modules": {
                    "fps": {"enabled": "yes", "x": -999999, "y": 999999, "scale": 500.0},
                    "__proto__": {"polluted": True},
                },
            },
        ]
        for raw in evil_inputs:
            clean = normalize_shifter_config(raw)  # type: ignore[arg-type]
            self.assertIsInstance(clean, dict)
            self.assertIsInstance(clean.get("modules"), dict)
            self.assertNotIn("__proto__", clean["modules"])
            fps_mod = clean["modules"].get("fps")
            if isinstance(fps_mod, dict) and "x" in fps_mod:
                self.assertGreaterEqual(fps_mod["x"], 0.0)
                self.assertLessEqual(fps_mod["x"], 1.0)


class TestI18nPlaceholderAndHtmlCompleteness(unittest.TestCase):
    """Guarantee EN and AR translations share exact keys and {placeholder} tokens, plus 100% HTML coverage."""

    def test_en_ar_key_and_placeholder_parity(self) -> None:
        from launcher.i18n import get_translations

        tr = get_translations()
        en, ar = tr["en"], tr["ar"]
        self.assertEqual(set(en.keys()), set(ar.keys()), "EN and AR i18n key sets diverged!")

        ph_re = re.compile(r"\{([a-zA-Z0-9_]+)\}")
        mismatches: list[str] = []
        for k in sorted(en.keys()):
            en_ph = sorted(ph_re.findall(str(en[k])))
            ar_ph = sorted(ph_re.findall(str(ar[k])))
            if en_ph != ar_ph:
                mismatches.append(f"{k}: EN={en_ph} vs AR={ar_ph}")
        self.assertEqual(mismatches, [], f"i18n placeholder mismatches:\n" + "\n".join(mismatches))

    def test_every_html_i18n_attribute_exists_in_en_and_ar(self) -> None:
        from launcher.i18n import get_translations

        tr = get_translations()
        en, ar = tr["en"], tr["ar"]
        html = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
        keys = set(re.findall(r'data-i18n(?:-[a-z]+)?="([^"]+)"', html))
        self.assertGreater(len(keys), 150)
        missing_en = sorted(k for k in keys if k not in en)
        missing_ar = sorted(k for k in keys if k not in ar)
        self.assertEqual(missing_en, [], f"HTML data-i18n missing in EN: {missing_en}")
        self.assertEqual(missing_ar, [], f"HTML data-i18n missing in AR: {missing_ar}")


class TestBridgeApiModMetadataAndOfflineUuid(unittest.TestCase):
    """Verify JS<->Python bridge contract, Fabric mod/mixin JSON integrity, and offline UUID spec."""

    def test_every_js_pywebview_api_call_exists_and_no_unsafe_eval(self) -> None:
        from app import LauncherBridge

        js = (ROOT / "ui" / "app.js").read_text(encoding="utf-8")
        # Zero unsafe dynamic JS execution primitives
        self.assertIsNone(re.search(r"\beval\s*\(", js), "Unsafe eval() found in ui/app.js!")
        self.assertIsNone(re.search(r"\bnew\s+Function\s*\(", js), "Unsafe new Function() found in ui/app.js!")
        self.assertIsNone(re.search(r"\bdocument\.write\s*\(", js), "Unsafe document.write() found in ui/app.js!")

        # Every pywebview.api.<method> call must map to a real public callable on LauncherBridge
        called_methods = sorted(set(re.findall(r"(?:pywebview\.api|api\(\))\??\.([a-zA-Z0-9_]+)\s*\(", js)))
        self.assertGreaterEqual(len(called_methods), 100)
        public_methods = {
            name for name, obj in inspect.getmembers(LauncherBridge, predicate=callable)
            if not name.startswith("_")
        }
        missing = [m for m in called_methods if m not in public_methods]
        self.assertEqual(missing, [], f"JS calls nonexistent LauncherBridge methods: {missing}")

    def test_all_fabric_mod_and_mixin_json_reference_existing_java_files(self) -> None:
        checked_mods = 0
        checked_mixins = 0
        for mod_root in (ROOT / "astren-mize", ROOT / "astren-shifter"):
            for mod_json in sorted(mod_root.rglob("fabric.mod.json")):
                if "build" in mod_json.parts:
                    continue
                checked_mods += 1
                data = json.loads(mod_json.read_text(encoding="utf-8"))
                self.assertIn("id", data)
                self.assertIn("version", data)
                src_java = mod_json.parent.parent / "java"
                # Verify entrypoints exist as .java files
                for ep_list in (data.get("entrypoints") or {}).values():
                    for ep in ep_list:
                        cls_name = ep if isinstance(ep, str) else ep.get("value", "")
                        java_file = src_java / (cls_name.replace(".", "/") + ".java")
                        self.assertTrue(
                            java_file.is_file(),
                            f"Missing entrypoint class {cls_name} referenced in {mod_json}",
                        )
                # Verify mixins.json files and every listed mixin class exist
                for mx_entry in data.get("mixins") or []:
                    mx_name = mx_entry if isinstance(mx_entry, str) else mx_entry.get("config", "")
                    mx_path = mod_json.parent / mx_name
                    self.assertTrue(mx_path.is_file(), f"Missing mixin config {mx_name} in {mod_json}")
                    mx_data = json.loads(mx_path.read_text(encoding="utf-8"))
                    pkg = mx_data["package"].replace(".", "/")
                    for section in ("mixins", "client", "server"):
                        for cls in mx_data.get(section) or []:
                            checked_mixins += 1
                            java_file = src_java / pkg / (cls.replace(".", "/") + ".java")
                            self.assertTrue(
                                java_file.is_file(),
                                f"Missing mixin class {cls} referenced in {mx_path}",
                            )
        self.assertEqual(checked_mods, 2, "Expected 2 primary fabric.mod.json files (astren-mize + astren-shifter)")
        self.assertGreaterEqual(checked_mixins, 10, "Expected at least 10 verified mixin classes")

    def test_offline_uuid_rfc_determinism_and_collision_freedom(self) -> None:
        from launcher.auth import offline_uuid

        # Standard Minecraft OfflinePlayer UUIDv3 spec
        expected_steve = str(uuid.uuid3(uuid.NAMESPACE_DNS, ""))  # just sanity check uuid module
        _ = expected_steve
        md5_bytes = bytearray(hashlib.md5(b"OfflinePlayer:Steve").digest())
        md5_bytes[6] = (md5_bytes[6] & 0x0F) | 0x30
        md5_bytes[8] = (md5_bytes[8] & 0x3F) | 0x80
        mc_steve = str(uuid.UUID(bytes=bytes(md5_bytes)))
        self.assertEqual(offline_uuid("Steve"), mc_steve)
        self.assertNotEqual(offline_uuid("Steve"), offline_uuid("steve"))

        seen = {offline_uuid(f"Player_{i}") for i in range(500)}
        self.assertEqual(len(seen), 500)

    def test_skin_manager_accepts_valid_64x64_png_and_rejects_corrupt_data(self) -> None:
        from launcher.config import ConfigStore
        from launcher.skins import SkinManager

        def make_png(w: int, h: int) -> bytes:
            raw = b"".join(b"\x00" + b"\xf9\x73\x16\xff" * w for _ in range(h))
            def chunk(t: bytes, d: bytes) -> bytes:
                return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
            return (
                b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw))
                + chunk(b"IEND", b"")
            )

        from launcher.auth import AuthManager
        import zipfile

        with tempfile.TemporaryDirectory() as td:
            cfg = ConfigStore(Path(td) / "config.json")
            am = AuthManager(cfg)
            sm = SkinManager(cfg, am, skins_dir=Path(td) / "skins")
            good_png = Path(td) / "ember_skin.png"
            good_png.write_bytes(make_png(64, 64))
            bad_png = Path(td) / "corrupt.png"
            bad_png.write_bytes(b"NOT_A_REAL_PNG_FILE_123456")

            added = sm.import_from_file(str(good_png), model="classic")
            self.assertIsInstance(added, dict)
            self.assertTrue(added.get("selected_skin_id"))
            with self.assertRaises((ValueError, OSError)):
                sm.import_from_file(str(bad_png), model="classic")

            # Also verify offline skin resource pack generation produces a valid ZIP with PNG + pack.mcmeta
            gdir = Path(td) / "game_dir"
            gdir.mkdir()
            am.add_cracked_account("EmberTester")
            sm.select_skin(added["selected_skin_id"])
            sm.sync_offline_resource_pack(gdir)
            zips = list((gdir / "resourcepacks").glob("*.zip"))
            self.assertTrue(len(zips) >= 1, "No offline skin resource pack ZIP generated")
            with zipfile.ZipFile(zips[0], "r") as zf:
                self.assertIsNone(zf.testzip())
                self.assertIn("pack.mcmeta", zf.namelist())


    def test_all_version_tree_mixins_json_match_java_files(self) -> None:
        checked = 0
        for mod_root in (ROOT / "astren-mize", ROOT / "astren-shifter"):
            for mx_path in sorted(mod_root.rglob("*.mixins.json")):
                if "build" in mx_path.parts:
                    continue
                mx_data = json.loads(mx_path.read_text(encoding="utf-8"))
                pkg = mx_data["package"].replace(".", "/")
                java_roots = [mx_path.parent.parent / "java"]
                legacy_java = mod_root / "versions" / "1.20-1.21" / "src" / "main" / "java"
                if legacy_java.is_dir():
                    java_roots.append(legacy_java)
                for src_java in java_roots:
                    for section in ("mixins", "client", "server"):
                        for cls in mx_data.get(section) or []:
                            checked += 1
                            java_file = src_java / pkg / (cls.replace(".", "/") + ".java")
                            self.assertTrue(java_file.is_file(), f"Missing mixin {cls} under {src_java} from {mx_path}")
        self.assertGreaterEqual(checked, 20)

    def test_zero_system_exit_in_mods_and_zero_hardcoded_secrets(self) -> None:
        secret_re = re.compile(r"(?:ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z\-_]{30,}|sk-[A-Za-z0-9]{24,})")
        for mod_root in (ROOT / "astren-mize", ROOT / "astren-shifter"):
            for jf in mod_root.rglob("*.java"):
                if "build" in jf.parts or "SelfTest" in jf.name:
                    continue
                src = jf.read_text(encoding="utf-8")
                self.assertNotIn("System.exit(", src, f"Dangerous System.exit() found in mod {jf}")
                self.assertIsNone(secret_re.search(src), f"Hardcoded secret pattern found in {jf}")
        for pyf in (ROOT / "launcher").rglob("*.py"):
            src = pyf.read_text(encoding="utf-8")
            self.assertIsNone(secret_re.search(src), f"Hardcoded secret pattern found in {pyf}")


if __name__ == "__main__":
    unittest.main()
