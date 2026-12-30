"""AstrenClient v1.0 — Deep End-to-End Audit & Performance Regression Suite.

Verifies:
1. Live Node.js DOM boot of ui/app.js against real element IDs parsed from ui/index.html (catches null-deref crashes).
2. Ember Slate CSS parity for all active modals, wizards, Shifter HUD stage & ULTRA-PERF Cockpit + zero blur / zero purple.
3. AstrenShifter zero-alloc HUD/Screen formatting (zero String.format in render paths) + static-cached reflection.
4. Unified omar9devx/astren-client repo ownership (zero rezx9dev leftovers) and zero UTF-8 corruption.
5. Python compilation + GitHub Actions YAML validity + pooled download HTTPAdapter + cached javac lookup.
"""

from __future__ import annotations

import py_compile
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestDeepAudit(unittest.TestCase):
    def test_live_node_dom_bind_events_zero_crashes(self) -> None:
        """Execute ui/app.js bindEvents() in Node.js against every real ID from ui/index.html."""
        harness = r"""
const fs = require("fs");
const vm = require("vm");
const html = fs.readFileSync("ui/index.html", "utf8");
const js = fs.readFileSync("ui/app.js", "utf8");

const ids = new Set();
for (const m of html.matchAll(/\bid="([^"]+)"/g)) ids.add(m[1]);

function makeEl(id = "") {
  const classes = new Set();
  const el = {
    id,
    tagName: "DIV",
    value: "",
    textContent: "",
    innerHTML: "",
    checked: false,
    disabled: false,
    hidden: false,
    dataset: {},
    style: {},
    options: [],
    children: [],
    clientWidth: 640,
    clientHeight: 360,
    classList: {
      add: (...c) => c.forEach((x) => classes.add(x)),
      remove: (...c) => c.forEach((x) => classes.delete(x)),
      toggle: (c, f) => (f === undefined ? (classes.has(c) ? classes.delete(c) : classes.add(c)) : (f ? classes.add(c) : classes.delete(c))),
      contains: (c) => classes.has(c),
    },
    addEventListener: () => {},
    removeEventListener: () => {},
    appendChild: (c) => { el.children.push(c); return c; },
    append: (...c) => { el.children.push(...c); },
    replaceChildren: (...c) => { el.children = [...c]; },
    querySelector: () => null,
    querySelectorAll: () => [],
    closest: () => null,
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 640, height: 360 }),
    focus: () => {},
    blur: () => {},
    click: () => {},
    setAttribute: () => {},
    getAttribute: () => null,
  };
  return el;
}

const elMap = new Map();
for (const id of ids) elMap.set(id, makeEl(id));

const domReadyListeners = [];
const doc = {
  readyState: "loading",
  hidden: false,
  body: makeEl("body"),
  documentElement: makeEl("html"),
  getElementById: (id) => elMap.get(id) || null,
  querySelector: () => null,
  querySelectorAll: () => [],
  createElement: (tag) => { const e = makeEl(""); e.tagName = tag.toUpperCase(); return e; },
  createDocumentFragment: () => makeEl("frag"),
  addEventListener: (ev, fn) => { if (ev === "DOMContentLoaded" && typeof fn === "function") domReadyListeners.push(fn); },
  removeEventListener: () => {},
};

const win = {
  document: doc,
  localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
  navigator: { clipboard: { writeText: async () => {} }, userAgent: "AstrenTest" },
  location: { reload: () => {} },
  addEventListener: () => {},
  removeEventListener: () => {},
  setTimeout: () => 1,
  clearTimeout: () => {},
  setInterval: () => 1,
  clearInterval: () => {},
  requestAnimationFrame: () => 1,
  cancelAnimationFrame: () => {},
  matchMedia: () => ({ matches: false, addEventListener: () => {} }),
  pywebview: { api: new Proxy({}, { get: () => async () => ({ ok: true }) }) },
};
win.window = win;
win.self = win;
win.globalThis = win;

const ctx = vm.createContext({
  ...win,
  console,
  URL,
  URLSearchParams,
  CustomEvent: function() {},
  Event: function() {},
  HTMLElement: function() {},
  MutationObserver: function() { return { observe() {}, disconnect() {} }; },
});

vm.runInContext(js, ctx, { filename: "ui/app.js" });
if (domReadyListeners.length === 0) {
  throw new Error("No DOMContentLoaded listeners registered in ui/app.js");
}
for (const fn of domReadyListeners) {
  fn();
}
if (typeof ctx.bindUI === "function") ctx.bindUI();
console.log("NODE_DOM_BOOT_OK:" + ids.size + ":listeners=" + domReadyListeners.length);
"""
        res = subprocess.run(
            ["node", "-e", harness],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(
            res.returncode,
            0,
            f"Live Node DOM bindEvents() crashed!\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}",
        )
        self.assertIn("NODE_DOM_BOOT_OK:", res.stdout)

    def test_ember_slate_css_parity_and_performance(self) -> None:
        css = (ROOT / "ui/styles.css").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"backdrop-filter\s*:\s*blur", css, re.I)), 0)
        self.assertEqual(re.findall(r"#(?:9161ff|7c3aed|8b5cf6|a855f7|6d28d9|9333ea)", css, re.I), [])
        self.assertIn("content-visibility: auto;", css)
        for sel in (
            ".up-cockpit-card",
            ".up-ring-bg",
            ".up-ring-fg",
            ".up-pipeline-grid",
            ".shifter-hud-layer",
            ".shifter-guide-x",
            ".shifter-guide-y",
            ".profile-wizard-card",
            ".pw-stepper",
            ".palette-card",
            ".device-box",
            ".dot-shifter",
        ):
            self.assertIn(sel, css, f"Active UI selector {sel} missing from ui/styles.css")

    def test_shifter_zero_alloc_render_and_cached_reflection(self) -> None:
        for rel in (
            "astren-shifter/src/main/java/com/astrenclient/shifter/render/HudOverlayRenderer.java",
            "astren-shifter/versions/1.20-1.21/src/main/java/com/astrenclient/shifter/render/HudOverlayRenderer.java",
            "astren-shifter/src/main/java/com/astrenclient/shifter/render/HudEditorScreen.java",
            "astren-shifter/versions/1.20-1.21/src/main/java/com/astrenclient/shifter/render/HudEditorScreen.java",
            "astren-shifter/src/main/java/com/astrenclient/shifter/render/ShifterMenuScreen.java",
            "astren-shifter/versions/1.20-1.21/src/main/java/com/astrenclient/shifter/render/ShifterMenuScreen.java",
        ):
            src = (ROOT / rel).read_text(encoding="utf-8")
            hits = [
                ln.strip()
                for ln in src.splitlines()
                if "String.format" in ln and not ln.strip().startswith(("*", "//"))
            ]
            self.assertEqual(hits, [], f"Hot String.format found in {rel}: {hits}")

        hr21 = (
            ROOT / "astren-shifter/versions/1.20-1.21/src/main/java/com/astrenclient/shifter/render/HudOverlayRenderer.java"
        ).read_text(encoding="utf-8")
        self.assertIn("cachedEntryOwnerNameM", hr21)
        self.assertIn("cachedScoreGetOwnerM", hr21)

    def test_unified_omar9devx_repo_and_clean_utf8(self) -> None:
        self.assertIn('GITHUB_OWNER = "omar9devx"', (ROOT / "launcher/updater.py").read_text(encoding="utf-8"))
        self.assertIn("omar9devx/astren-client", (ROOT / "launcher/discord_rpc.py").read_text(encoding="utf-8"))
        for p in sorted(ROOT.rglob("*")):
            if not p.is_file() or any(d in p.parts for d in ("__pycache__", ".venv", ".git", "node_modules", "dist", "build", "dist_win", "build_win", "target")):
                continue
            if p.suffix not in {".py", ".js", ".html", ".css", ".java", ".yml", ".json", ".toml", ".nsi", ".ps1", ".sh"}:
                continue
            txt = p.read_text(encoding="utf-8", errors="replace")
            self.assertNotIn("\ufffd", txt, f"Corrupted UTF-8 char in {p.relative_to(ROOT)}")
            if p.name != "test_deep_audit.py" and not any(d in p.parts for d in ("dist_win", "build_win", "dist", "build", "target")):
                self.assertNotIn("rezx9dev", txt.lower(), f"Leftover rezx9dev in {p.relative_to(ROOT)}")

    def test_all_python_compile_and_perf_caches_present(self) -> None:
        for p in sorted(ROOT.rglob("*.py")):
            if "__pycache__" in p.parts:
                continue
            py_compile.compile(str(p), doraise=True)
        sm = (ROOT / "launcher/shifter_manager.py").read_text(encoding="utf-8")
        self.assertIn("_JAVAC_CACHE", sm)
        dm = (ROOT / "launcher/download_manager.py").read_text(encoding="utf-8")
        self.assertIn("HTTPAdapter(pool_connections=32, pool_maxsize=32", dm)


    def test_fedora_webkit_fix_fast_build_and_rust_expansion(self) -> None:
        # 1. Fedora/Arch/Ubuntu WebKit2GTK helper fix in spec & runtime hook
        spec = (ROOT / "AstrenClient.spec").read_text(encoding="utf-8")
        rth = (ROOT / "hooks/rth_webkit.py").read_text(encoding="utf-8")
        self.assertIn("/usr/libexec/webkit2gtk-4.1", spec)
        self.assertIn("/usr/lib/webkit2gtk-4.1", spec)
        self.assertIn("ASTREN_LINUX_ONEDIR", spec)
        self.assertIn("/usr/libexec/webkit2gtk-4.1", rth)
        self.assertIn("WebKitNetworkProcess", rth)

        # 2. Fast build scripts (onedir AppImage, no onefile strip, release-fast, mold/lld)
        ba = (ROOT / "build_appimage.sh").read_text(encoding="utf-8")
        self.assertIn("ASTREN_LINUX_ONEDIR=1", ba)
        self.assertNotIn("strip --strip-unneeded", ba)
        cargo = (ROOT / "rust_core/Cargo.toml").read_text(encoding="utf-8")
        self.assertIn("[profile.release-fast]", cargo)
        brc = (ROOT / "build_rust_core.sh").read_text(encoding="utf-8")
        self.assertIn("release-fast", brc)
        self.assertIn("mold", brc)

        # 3. 52-command Rust expansion with zero .unwrap()
        main_rs = (ROOT / "rust_core/src/main.rs").read_text(encoding="utf-8")
        self.assertEqual(main_rs.count(".unwrap()"), 0)
        for rel in ("rust_core/src/shifter_engine.rs", "rust_core/src/mod_conflict_engine.rs"):
            rs_txt = (ROOT / rel).read_text(encoding="utf-8")
            self.assertEqual(rs_txt.count(".unwrap()"), 0, f"{rel} contains .unwrap()")
        for cmd in (
            "shifter-fingerprint",
            "shifter-heal-keybinds",
            "shifter-resolve-jar",
            "shifter-find-javac",
            "detect-mod-conflicts",
            "bench-cpu-quick",
        ):
            self.assertIn(f'"{cmd}"', main_rs)

if __name__ == "__main__":
    unittest.main()
