"""Hardcore release-readiness static, security, IPC, i18n, and CI contract tests.

Catches subtle production bugs before release:
1. 100% JS <-> Python LauncherBridge method parity.
2. 100% EN/AR i18n key parity + zero missing keys in ui/index.html & ui/app.js.
3. Zero unescaped dynamic fields inside ui/app.js .innerHTML template literals (XSS guard).
4. Windows UTF-8 safety: zero open()/read_text()/write_text() without encoding= in production Python.
5. Python AST safety: zero bare except, eval/exec, shell=True, or mutable defaults in production code.
6. Panic-free Rust production code: zero .unwrap(), .expect(, panic!(, todo!(, unimplemented!(, unsafe.
7. Updater hardening: UTF-8 chcp 65001, Arabic paths, batch metacharacter rejection, safe_name traversal.
8. ConfigStore auto-recovery from 0-byte and truncated/corrupted JSON + legacy migration.
9. CI workflow parity: -OneFile, chmod +x *.sh *.command, zero legacy branding or old-owner leftovers.
10. Cross-artifact version (1.0.0) & repository ownership (omar9devx/astren-client) parity.
"""

from __future__ import annotations

import ast
import json
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestReleaseReadinessHardcore(unittest.TestCase):
    def test_01_js_to_python_launcher_bridge_parity(self) -> None:
        tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"), filename="app.py")
        bridge_methods: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "LauncherBridge":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                        bridge_methods.add(item.name)

        self.assertGreater(len(bridge_methods), 80, "Expected LauncherBridge to expose public IPC methods")
        js = (ROOT / "ui/app.js").read_text(encoding="utf-8")
        called = set(re.findall(r"\bapi\(\)\s*\.\s*([a-zA-Z0-9_]+)\s*\(", js))
        called |= set(re.findall(r"\bwindow\.pywebview\.api\.([a-zA-Z0-9_]+)\s*\(", js))
        called |= set(re.findall(r'\bcallApi\(\s*["\']([a-zA-Z0-9_]+)["\']', js))
        missing = sorted(called - bridge_methods)
        self.assertEqual(missing, [], f"JS calls missing LauncherBridge methods: {missing}")

    def test_02_i18n_en_ar_html_js_complete_parity(self) -> None:
        from launcher import i18n

        en_keys = set(i18n.TRANSLATIONS["en"].keys())
        ar_keys = set(i18n.TRANSLATIONS["ar"].keys())
        self.assertEqual(sorted(en_keys - ar_keys), [], "Keys present in EN but missing in AR")
        self.assertEqual(sorted(ar_keys - en_keys), [], "Keys present in AR but missing in EN")

        html = (ROOT / "ui/index.html").read_text(encoding="utf-8")
        js = (ROOT / "ui/app.js").read_text(encoding="utf-8")
        html_keys = set(re.findall(r'data-i18n(?:-[a-z]+)?=["\']([^"\']+)["\']', html))
        js_keys = set(re.findall(r'\bt\(\s*["\']([a-zA-Z0-9_]+)["\']', js))

        self.assertEqual(sorted(html_keys - en_keys), [], "HTML data-i18n keys missing from EN")
        self.assertEqual(sorted(html_keys - ar_keys), [], "HTML data-i18n keys missing from AR")
        self.assertEqual(sorted(js_keys - en_keys), [], "JS t() keys missing from EN")
        self.assertEqual(sorted(js_keys - ar_keys), [], "JS t() keys missing from AR")

    def test_03_js_innerhtml_xss_guard(self) -> None:
        js = (ROOT / "ui/app.js").read_text(encoding="utf-8")
        self.assertIn("function escapeHtml(", js)
        suspects: list[str] = []
        for m in re.finditer(r"\.innerHTML\s*[+]?=\s*`([^`]*)`", js, re.S):
            tpl = m.group(1)
            line_no = js.count("\n", 0, m.start()) + 1
            for em in re.finditer(r"\$\{([^}]+)\}", tpl):
                expr = em.group(1).strip()
                if any(
                    tok in expr
                    for tok in (".name", ".title", ".description", ".summary", ".author", ".message", ".error", ".ip", ".address", ".version", ".path", "err.")
                ):
                    if not any(
                        safe in expr
                        for safe in ("esc(", "escapeHtml(", "encodeURIComponent(", "Number(", "String(", "JSON.stringify")
                    ):
                        suspects.append(f"ui/app.js:{line_no}: ${{{expr[:80]}}}")
        self.assertEqual(suspects, [], f"Potential unescaped innerHTML interpolations: {suspects}")

    def test_04_windows_utf8_encoding_safety_in_production_python(self) -> None:
        py_files = [ROOT / "app.py", ROOT / "dev.py"] + sorted((ROOT / "launcher").glob("*.py"))
        missing_enc: list[str] = []
        for pf in py_files:
            tree = ast.parse(pf.read_text(encoding="utf-8"), filename=str(pf))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Attribute) and node.func.attr in ("read_text", "write_text"):
                        if not any(kw.arg == "encoding" for kw in node.keywords):
                            missing_enc.append(f"{pf.relative_to(ROOT)}:{node.lineno} .{node.func.attr}()")
                    if isinstance(node.func, ast.Name) and node.func.id == "open":
                        is_bin = False
                        if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str) and "b" in node.args[1].value:
                            is_bin = True
                        for kw in node.keywords:
                            if kw.arg == "mode" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str) and "b" in kw.value.value:
                                is_bin = True
                        if not is_bin and not any(kw.arg == "encoding" for kw in node.keywords):
                            missing_enc.append(f"{pf.relative_to(ROOT)}:{node.lineno} open()")
        self.assertEqual(missing_enc, [], f"Missing encoding='utf-8' in text I/O: {missing_enc}")

    def test_05_python_ast_security_and_hygiene(self) -> None:
        py_files = [ROOT / "app.py", ROOT / "dev.py"] + sorted((ROOT / "launcher").glob("*.py"))
        violations: list[str] = []
        for pf in py_files:
            tree = ast.parse(pf.read_text(encoding="utf-8"), filename=str(pf))
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler) and node.type is None:
                    violations.append(f"BARE_EXCEPT {pf.relative_to(ROOT)}:{node.lineno}")
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):
                        violations.append(f"EVAL_EXEC {pf.relative_to(ROOT)}:{node.lineno}")
                    for kw in node.keywords:
                        if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                            violations.append(f"SHELL_TRUE {pf.relative_to(ROOT)}:{node.lineno}")
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for d in node.args.defaults + [x for x in node.args.kw_defaults if x is not None]:
                        if isinstance(d, (ast.List, ast.Dict, ast.Set)):
                            violations.append(f"MUTABLE_DEFAULT {pf.relative_to(ROOT)}:{node.lineno} {node.name}")
        self.assertEqual(violations, [], f"AST hygiene/security violations: {violations}")

    def test_06_rust_production_zero_panic_zero_unsafe(self) -> None:
        violations: list[str] = []
        for rs in sorted((ROOT / "rust_core/src").glob("*.rs")):
            in_test = False
            for idx, line in enumerate(rs.read_text(encoding="utf-8").splitlines(), 1):
                if "#[cfg(test)]" in line:
                    in_test = True
                if in_test:
                    continue
                stripped = line.strip()
                if stripped.startswith("//"):
                    continue
                for pat in (".unwrap()", ".expect(", "panic!(", "todo!(", "unimplemented!(", "unsafe "):
                    if pat in stripped:
                        violations.append(f"{rs.relative_to(ROOT)}:{idx} ({pat})")
        self.assertEqual(violations, [], f"Forbidden Rust production patterns: {violations}")

    def test_07_updater_swap_script_utf8_and_injection_hardening(self) -> None:
        from launcher.updater import _build_windows_portable_swap_script

        bat = _build_windows_portable_swap_script(
            Path("C:/Users/أحمد/AppData/Local/new.exe"),
            Path("C:/Users/أحمد/Desktop/Astren Client/AstrenClient.exe"),
            1234,
        )
        self.assertIn("chcp 65001 >nul", bat)
        self.assertIn("1234", bat)
        self.assertIn("أحمد", bat)

        for bad_path in (
            Path('C:/tmp/a" & calc.exe'),
            Path("C:/tmp/a\ncalc.exe"),
            Path("C:/tmp/a|calc.exe"),
            Path("C:/tmp/a&calc.exe"),
        ):
            with self.assertRaises(ValueError):
                _build_windows_portable_swap_script(bad_path, Path("C:/AstrenClient.exe"), 1234)
        with self.assertRaises(ValueError):
            _build_windows_portable_swap_script(Path("C:/a.exe"), Path("C:/b.exe"), 0)

    def test_08_config_store_auto_recovers_corrupted_and_empty_json(self) -> None:
        from launcher.config import ConfigStore

        with tempfile.TemporaryDirectory() as td:
            for payload in ("", "{broken-json", "[]", "null"):
                cfg_path = Path(td) / f"cfg_{abs(hash(payload))}.json"
                cfg_path.write_text(payload, encoding="utf-8")
                store = ConfigStore(path=cfg_path)
                self.assertEqual(store.get("last_loader"), "fabric")
                self.assertEqual(store.get("optimization")["process_priority"], "normal")
                parsed = json.loads(cfg_path.read_text(encoding="utf-8"))
                self.assertIsInstance(parsed, dict)

    def test_09_ci_workflows_consistency_and_branding_gate(self) -> None:
        for wf_name in ("build-appimage.yml", "zip-to-release.yml"):
            wf = (ROOT / ".github/workflows" / wf_name).read_text(encoding="utf-8")
            self.assertIn("build_exe.ps1 -OneFile", wf, f"{wf_name} must pass -OneFile to build_exe.ps1")
            self.assertIn("chmod +x *.sh *.command", wf, f"{wf_name} must chmod +x *.command")
            self.assertNotIn("obsidian", wf.lower(), f"{wf_name} must not mention legacy branding")
            self.assertNotIn("rezx" + "9dev", wf.lower(), f"{wf_name} must not mention old repo owner")

    def test_10_version_and_repo_ownership_parity(self) -> None:
        from launcher import __version__
        from launcher.updater import GITHUB_OWNER, GITHUB_REPO

        self.assertEqual(__version__, "1.0.0")
        self.assertEqual(GITHUB_OWNER, "omar9devx")
        self.assertEqual(GITHUB_REPO, "astren-client")

        cargo = (ROOT / "rust_core/Cargo.toml").read_text(encoding="utf-8")
        self.assertIn('version = "1.0.0"', cargo)
        nsi = (ROOT / "installer/AstrenClientSetup.nsi").read_text(encoding="utf-8")
        self.assertIn('!define APP_VERSION "1.0.0"', nsi)
        self.assertIn("https://github.com/omar9devx/astren-client", nsi)
        vinfo = (ROOT / "installer/version_info.txt").read_text(encoding="utf-8")
        self.assertIn("https://github.com/omar9devx/astren-client", vinfo)


    def test_11_macos_xstart_on_first_thread_guaranteed_in_python_and_rust(self) -> None:
        from unittest import mock
        from launcher.astren_launch import build_launch_command_python

        with tempfile.TemporaryDirectory() as td:
            mc = Path(td)
            base_dir = mc / "versions" / "1.21.4"
            base_dir.mkdir(parents=True)
            (base_dir / "1.21.4.json").write_text(json.dumps({
                "id": "1.21.4",
                "mainClass": "net.minecraft.client.main.Main",
                "libraries": [],
                "arguments": {"jvm": ["-Dbase=1"], "game": ["--version", "1.21.4"]},
            }), encoding="utf-8")
            ver_id = "fabric-loader-0.16.10-1.21.4"
            ver_dir = mc / "versions" / ver_id
            ver_dir.mkdir(parents=True)
            ver_json = {
                "id": ver_id,
                "inheritsFrom": "1.21.4",
                "mainClass": "net.fabricmc.loader.impl.launch.knot.KnotClient",
                "libraries": [{"name": "net.fabricmc:fabric-loader:0.16.10"}],
                "arguments": {"jvm": ["-Dtest=1"], "game": ["--version", ver_id]},
            }
            (ver_dir / f"{ver_id}.json").write_text(json.dumps(ver_json), encoding="utf-8")
            with mock.patch("launcher.astren_launch.sys.platform", "darwin"):
                cmd = build_launch_command_python(
                    mc,
                    ver_id,
                    {"executablePath": "java", "jvmArguments": ["-Xmx2G"], "username": "Tester"},
                )
            self.assertEqual(cmd.count("-XstartOnFirstThread"), 1, f"Expected exactly one -XstartOnFirstThread on macOS: {cmd}")
            self.assertLess(cmd.index("-XstartOnFirstThread"), cmd.index("net.fabricmc.loader.impl.launch.knot.KnotClient"))

        rs_src = (ROOT / "rust_core/src/astren_launch.rs").read_text(encoding="utf-8")
        self.assertIn('cfg!(target_os = "macos")', rs_src)
        self.assertIn("-XstartOnFirstThread", rs_src)
        self.assertIn("-Dlog4j.configurationFile=", rs_src)

    def test_12_linux_rth_webkit_sets_dmabuf_guard_and_host_fallbacks(self) -> None:
        rth = (ROOT / "hooks/rth_webkit.py").read_text(encoding="utf-8")
        self.assertIn("WEBKIT_DISABLE_DMABUF_RENDERER", rth)
        for distro_path in (
            "/usr/libexec/webkit2gtk-4.1",
            "/usr/lib/webkit2gtk-4.1",
            "/usr/lib/x86_64-linux-gnu/webkit2gtk-4.1",
            "/usr/lib/aarch64-linux-gnu/webkit2gtk-4.1",
        ):
            self.assertIn(distro_path, rth)

    def test_13_windows_updater_detached_process_and_macos_zip_support(self) -> None:
        upd = (ROOT / "launcher/updater.py").read_text(encoding="utf-8")
        self.assertIn("DETACHED_PROCESS", upd)
        self.assertIn("CREATE_NEW_PROCESS_GROUP", upd)
        self.assertIn("CREATE_NO_WINDOW", upd)
        self.assertIn('(".dmg", ".zip")', upd)

    def test_14_all_repo_json_files_valid_and_zero_duplicate_python_defs(self) -> None:
        bad_json: list[str] = []
        for jf in sorted(ROOT.rglob("*.json")):
            if any(d in jf.parts for d in (".git", "target", "node_modules", "__pycache__", ".venv", "dist", "build")):
                continue
            try:
                json.loads(jf.read_text(encoding="utf-8"))
            except Exception as exc:
                bad_json.append(f"{jf.relative_to(ROOT)}: {exc}")
        self.assertEqual(bad_json, [], f"Invalid JSON files found: {bad_json}")

        dups: list[str] = []
        py_files = [ROOT / "app.py", ROOT / "dev.py"] + sorted((ROOT / "launcher").glob("*.py"))
        for pf in py_files:
            tree = ast.parse(pf.read_text(encoding="utf-8"), filename=str(pf))
            for node in ast.walk(tree):
                if isinstance(node, (ast.Module, ast.ClassDef)):
                    seen: dict[str, int] = {}
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            if item.name in seen:
                                dups.append(f"{pf.relative_to(ROOT)}:{item.lineno} duplicate {item.name}")
                            seen[item.name] = item.lineno
        self.assertEqual(dups, [], f"Duplicate Python definitions: {dups}")

    def test_15_zero_hardcoded_tmp_or_unguarded_posix_in_launcher(self) -> None:
        py_files = [ROOT / "app.py"] + sorted((ROOT / "launcher").glob("*.py"))
        bad: list[str] = []
        for pf in py_files:
            for idx, line in enumerate(pf.read_text(encoding="utf-8").splitlines(), 1):
                s = line.strip()
                if s.startswith("#"):
                    continue
                if '"/tmp/' in s or "'/tmp/" in s:
                    bad.append(f"{pf.relative_to(ROOT)}:{idx} hardcoded /tmp")
                if ("os.getuid(" in s or "os.geteuid(" in s or "SIGKILL" in s) and not any(
                    g in s for g in ("getattr", "hasattr", "nt")
                ):
                    bad.append(f"{pf.relative_to(ROOT)}:{idx} unguarded POSIX call")
        self.assertEqual(bad, [], f"Cross-platform path/POSIX violations: {bad}")


    def test_16_i18n_nav_java_and_zero_swapped_arabic_in_english(self) -> None:
        from launcher.i18n import TRANSLATIONS
        ar_re = re.compile(r"[\u0600-\u06FF]")
        self.assertEqual(TRANSLATIONS["en"]["nav_java"], "Java")
        self.assertEqual(TRANSLATIONS["ar"]["nav_java"], "جافا")
        swapped = [
            k for k, v in TRANSLATIONS["en"].items()
            if k != "lang_ar" and ar_re.search(str(v))
        ]
        self.assertEqual(swapped, [], f"Arabic text leaked into English i18n keys: {swapped}")

    def test_17_legacy_gpu_prefers_opengl_and_clamps_18fps_bottlenecks(self) -> None:
        from launcher.fps_optimizer import (
            apply_gpu_adaptive_fps_options,
            apply_graphics_api_preference,
            choose_graphics_api_preference,
            is_legacy_or_weak_gpu,
        )
        quadro = {"name": "Quadro K2100M/PCIe/SSE2", "vendor": "nvidia", "gpu_class": "dedicated_mid"}
        self.assertTrue(is_legacy_or_weak_gpu(quadro))
        self.assertEqual(choose_graphics_api_preference(quadro, "26.4.1", os_name="windows"), "prefer_opengl")

        with tempfile.TemporaryDirectory() as td:
            gd = Path(td)
            (gd / "options.txt").write_text(
                "graphicsApiPreference:prefer_vulkan\nrenderDistance:12\nsimulationDistance:12\nmipmapLevels:4\nenableVsync:true\n",
                encoding="utf-8",
            )
            gfx = apply_graphics_api_preference(gd, "26.4.1", quadro, os_name="windows")
            self.assertEqual(gfx["preference"], "prefer_opengl")
            res = apply_gpu_adaptive_fps_options(gd, quadro, fps_perf_mode="balanced")
            self.assertTrue(res["updated"])
            self.assertTrue(res["legacy_gpu"])
            out = (gd / "options.txt").read_text(encoding="utf-8")
            self.assertIn("graphicsApiPreference:prefer_opengl", out)
            self.assertIn("renderDistance:7", out)
            self.assertIn("simulationDistance:5", out)
            self.assertIn("mipmapLevels:0", out)
            self.assertIn("enableVsync:false", out)

    def test_18_fps_perf_native_ram_gpu_awareness_and_fast_gc_cache(self) -> None:
        from launcher.fps_perf import _classify_mode
        self.assertEqual(_classify_mode(80.0, 24.0, 8, legacy_gpu=True)[0], "low_end")
        self.assertEqual(_classify_mode(65.0, 24.0, 8, legacy_gpu=False)[0], "max_fps")
        eng_src = (ROOT / "launcher/engine.py").read_text(encoding="utf-8")
        self.assertIn("optimization.fast_gc_cache", eng_src)
        self.assertIn("apply_gpu_adaptive_fps_options", eng_src)


    def test_19_shifter_auto_fabric_api_and_no_cross_version_sibling_leak(self) -> None:
        from launcher.shifter_manager import _fabric_api_matches_mc
        self.assertTrue(_fabric_api_matches_mc("fabric-api-0.115.0+1.21.4.jar", "1.21.4"))
        self.assertFalse(_fabric_api_matches_mc("fabric-api-0.97.0+1.20.4.jar", "1.21.4"))
        sh_src = (ROOT / "launcher/shifter_manager.py").read_text(encoding="utf-8")
        mz_src = (ROOT / "launcher/mize_manager.py").read_text(encoding="utf-8")
        self.assertNotIn("exact or minor or all_sibling", sh_src)
        self.assertNotIn("exact or minor or all_sibling", mz_src)
        eng_src = (ROOT / "launcher/engine.py").read_text(encoding="utf-8")
        self.assertIn("ensure_fabric_api_in_mods", eng_src)

    def test_20_windows_webview2_no_ignore_gpu_blocklist(self) -> None:
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        wv_lines = [ln for ln in app_src.splitlines() if "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS" in ln]
        self.assertTrue(wv_lines)
        for ln in wv_lines:
            self.assertNotIn("--ignore-gpu-blocklist", ln)

if __name__ == "__main__":
    unittest.main()
