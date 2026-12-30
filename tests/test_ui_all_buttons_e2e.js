/**
 * End-to-End Interactive UI Button & Control Verification Harness for Astren Client.
 * Parses the real ui/index.html DOM, boots ui/app.js in a VM sandbox, runs full bootstrap(),
 * verifies every visible button is wired, and clicks through all core controls to catch
 * dead buttons, null dereferences, broken tab targets, or silent no-ops.
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "ui", "index.html"), "utf8");
const js = fs.readFileSync(path.join(ROOT, "ui", "app.js"), "utf8");

const elementsById = new Map();
const allElements = [];

function makeEl(tag, attrs = {}) {
  const listeners = {};
  const classes = new Set((attrs.class || "").split(/\s+/).filter(Boolean));
  const dataset = {};
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("data-")) {
      const camel = k.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      dataset[camel] = v;
    }
  }
  const el = {
    tagName: tag.toUpperCase(),
    id: attrs.id || "",
    className: attrs.class || "",
    type: attrs.type || "",
    value: attrs.value || "",
    checked: false,
    disabled: false,
    textContent: "",
    _innerHTML: "",
    get innerHTML() { return this._innerHTML; },
    set innerHTML(val) {
      this._innerHTML = String(val || "");
      this.children = [];
      const re = /<(button|select|input|div|span)\b([^>]*)>/gi;
      let mm;
      while ((mm = re.exec(this._innerHTML)) !== null) {
        const a = {};
        const ar = /([a-zA-Z0-9_-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'))?/g;
        let am;
        while ((am = ar.exec(mm[2])) !== null) a[am[1]] = am[2] !== undefined ? am[2] : (am[3] !== undefined ? am[3] : "");
        this.children.push(makeEl(mm[1].toLowerCase(), a));
      }
    },
    style: { setProperty(){}, removeProperty(){} },
    options: [],
    dataset,
    children: [],
    classList: {
      add: (...c) => c.forEach((x) => classes.add(x)),
      remove: (...c) => c.forEach((x) => classes.delete(x)),
      toggle: (c, force) => {
        if (force === undefined) {
          classes.has(c) ? classes.delete(c) : classes.add(c);
        } else if (force) {
          classes.add(c);
        } else {
          classes.delete(c);
        }
      },
      contains: (c) => classes.has(c),
    },
    addEventListener(ev, fn) {
      (listeners[ev] ||= []).push(fn);
    },
    removeEventListener() {},
    getListeners(ev) {
      return listeners[ev] || [];
    },
    querySelector(sel) {
      const hits = this.querySelectorAll(sel);
      return hits[0] || null;
    },
    querySelectorAll(sel) {
      return matchSelector(sel, this.children.length ? this.children : []);
    },
    appendChild(child) {
      this.children.push(child);
      if (this.tagName === "SELECT" && child.tagName === "OPTION") {
        this.options.push(child);
      }
      return child;
    },
    prepend(child) {
      this.children.unshift(child);
      if (this.tagName === "SELECT" && child.tagName === "OPTION") {
        this.options.unshift(child);
      }
      return child;
    },
    remove() {},
    focus() {},
    scrollIntoView() {},
    click() {
      const ev = { target: this, currentTarget: this, preventDefault() {}, stopPropagation() {} };
      if (typeof this.onclick === "function") this.onclick(ev);
      (listeners.click || []).forEach((fn) => fn(ev));
    },
    getBoundingClientRect() {
      return { top: 0, left: 0, right: 100, bottom: 30, width: 100, height: 30 };
    },
    contains(other) {
      return other === this || this.children.includes(other);
    },
    closest() {
      return null;
    },
    setAttribute(k, v) {
      this._attrs[k] = v;
      if (k === "id") {
        this.id = v;
        elementsById.set(v, this);
      }
    },
    getAttribute(k) {
      return this._attrs[k] || null;
    },
    removeAttribute(k) {
      delete this._attrs[k];
    },
    _attrs: { ...attrs },
    _classes: classes,
  };
  return el;
}

function matchSelector(sel, pool) {
  const parts = sel.trim().split(/\s+/);
  const last = parts[parts.length - 1];
  const dm = last.match(/\[([a-zA-Z0-9_-]+)(?:=["']?([^"'\]]+)["']?)?\]/);
  const cm = last.match(/\.([a-zA-Z0-9_-]+)/g);
  const idm = last.match(/^#([a-zA-Z0-9_-]+)$/);
  if (idm) {
    const found = elementsById.get(idm[1]);
    return found ? [found] : [];
  }
  return pool.filter((el) => {
    if (dm) {
      if (dm[2] !== undefined) {
        if (el._attrs[dm[1]] !== dm[2]) return false;
      } else if (!(dm[1] in el._attrs)) {
        return false;
      }
    }
    if (cm) {
      for (const c of cm) {
        if (!el._classes.has(c.slice(1))) return false;
      }
    }
    if (!dm && !cm && /^[a-z]+$/i.test(last)) {
      if (el.tagName !== last.toUpperCase()) return false;
    }
    return true;
  });
}

// Parse all elements from ui/index.html
const tagRe = /<(button|select|option|input|textarea|section|aside|nav|header|main|footer|div|span|a|form|ul|li|canvas|img|p|h[1-6]|strong|small|label)\b([^>]*)>/gi;
let m;
let lastSelect = null;
while ((m = tagRe.exec(html)) !== null) {
  const tag = m[1].toLowerCase();
  const attrStr = m[2];
  const attrs = {};
  const attrRe = /([a-zA-Z0-9_-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'))?/g;
  let am;
  while ((am = attrRe.exec(attrStr)) !== null) {
    attrs[am[1]] = am[2] !== undefined ? am[2] : am[3] !== undefined ? am[3] : "";
  }
  const el = makeEl(tag, attrs);
  allElements.push(el);
  if (el.id) elementsById.set(el.id, el);
  if (tag === "select") lastSelect = el;
  if (tag === "option" && lastSelect) lastSelect.appendChild(el);
}

// Link onglet picker items under #onglet-picker-menu for picker.querySelectorAll
const pickerMenu = elementsById.get("onglet-picker-menu");
if (pickerMenu) {
  allElements
    .filter((el) => el._classes.has("onglet-pick-item"))
    .forEach((el) => pickerMenu.appendChild(el));
}

const runtimeErrors = [];
const domListeners = [];
const deferredTimers = [];

const mockConfig = {
  language: "en",
  theme: "dark",
  experimental_mode: true,
  first_run_completed: true,
  active_instance: "vanilla-latest",
  last_version: "1.21.4",
  last_loader: "fabric",
  java: { mode: "auto", ram_mb: 4096, min_ram_mb: 1024 },
  api_keys: {},
  instances: [
    { id: "vanilla-latest", name: "Astren Default", mc_version: "1.21.4", loader: "fabric", playtime_sec: 120 },
  ],
  accounts: [],
};

const apiProxy = new Proxy(
  {},
  {
    get(_, prop) {
      if (prop === "get_bootstrap") {
        return async () => ({
          config: mockConfig,
          instances_meta: [{ id: "vanilla-latest", mod_count: 2, ram_mb: 4096 }],
          platform: { os: "Windows", arch: "AMD64", ram_gb: 16, cpu_cores: 8 },
          i18n: {},
        });
      }
      if (prop === "get_versions") {
        return async () => ({
          versions: [
            { id: "1.21.4", type: "release", era: "modern", recommended_java: 21, supported_loaders: ["vanilla", "fabric"], releaseTime: "2024-12-03" },
          ],
          installed: ["1.21.4"],
        });
      }
      return async () => ({ ok: true, items: [], instances: mockConfig.instances, accounts: [], config: mockConfig });
    },
  }
);

const sandbox = {
  console: {
    log: () => {},
    warn: () => {},
    error: (...a) => runtimeErrors.push(a.map((x) => (x && x.stack ? x.stack : String(x))).join(" ")),
  },
  setTimeout: (fn, ms) => {
    if (ms && ms <= 100) deferredTimers.push(fn);
    return 1;
  },
  clearTimeout: () => {},
  setInterval: () => 1,
  clearInterval: () => {},
  requestAnimationFrame: (fn) => {
    try { fn(); } catch (_) {}
    return 1;
  },
  cancelAnimationFrame: () => {},
  localStorage: {
    _s: {},
    getItem(k) { return this._s[k] || null; },
    setItem(k, v) { this._s[k] = String(v); },
    removeItem(k) { delete this._s[k]; },
  },
  navigator: { clipboard: { writeText: async () => {} }, userAgent: "Windows" },
  matchMedia: () => ({ matches: false, addEventListener() {} }),
  URL,
  URLSearchParams,
  document: {
    readyState: "loading",
    hidden: false,
    hasFocus: () => true,
    documentElement: makeEl("html"),
    body: makeEl("body"),
    head: makeEl("head"),
    getElementById: (id) => elementsById.get(id) || null,
    createElement: (tag) => makeEl(tag),
    createDocumentFragment: () => makeEl("fragment"),
    querySelector: (sel) => matchSelector(sel, allElements)[0] || null,
    querySelectorAll: (sel) => matchSelector(sel, allElements),
    addEventListener: (ev, fn) => {
      if (ev === "DOMContentLoaded") domListeners.push(fn);
    },
  },
};
sandbox.window = sandbox;
sandbox.window.innerWidth = 1280;
sandbox.window.addEventListener = () => {};
sandbox.window.pywebview = { api: apiProxy };
sandbox.globalThis = sandbox;

(async () => {
  vm.createContext(sandbox);
  vm.runInContext(js, sandbox, { filename: "ui/app.js" });

  // Fire DOMContentLoaded + bootstrap + deferred init timers
  domListeners.forEach((fn) => fn());
  await sandbox.bootstrap();
  for (const fn of deferredTimers) {
    try { await fn(); } catch (e) { runtimeErrors.push(e.stack || String(e)); }
  }

  assert.strictEqual(runtimeErrors.length, 0, `Bootstrap logged errors:\n${runtimeErrors.join("\n")}`);

  // 1. Verify EVERY non-Shifter, non-dynamic-modal button has an active handler
  const DYNAMIC_MODAL_BTNS = new Set([
    "btn-conflict-close",
    "btn-conflict-cancel",
    "btn-conflict-replace",
  ]);
  const unwired = [];
  for (const el of allElements) {
    if (el.tagName !== "BUTTON") continue;
    if (el._attrs.onclick) continue;
    if (DYNAMIC_MODAL_BTNS.has(el.id)) continue;
    // Shifter studio is disabled in desktop launcher (hidden tab)
    if (el.id.startsWith("btn-shifter-") || el._classes.has("shifter-preset-btn") || el._classes.has("shifter-cat-btn")) {
      continue;
    }
    const hasHandler = typeof el.onclick === "function" || el.getListeners("click").length > 0;
    if (!hasHandler) {
      unwired.push(`id="${el.id}" class="${el.className}" data=${JSON.stringify(el.dataset)}`);
    }
  }
  assert.strictEqual(unwired.length, 0, `Dead buttons with NO runtime click handler:\n  ${unwired.join("\n  ")}`);

  // 2. Behavioral E2E tests for user-reported flows!
  // 2a. Home "+ New" button MUST open Profile Wizard modal!
  const modal = elementsById.get("profile-wizard-modal");
  modal.classList.add("hidden");
  elementsById.get("btn-dock-new-profile").click();
  assert.strictEqual(modal.classList.contains("hidden"), false, "#btn-dock-new-profile MUST open #profile-wizard-modal");
  // Horizon button MUST be visible because experimental_mode is true
  assert.strictEqual(elementsById.get("pw-loader-horizon").classList.contains("hidden"), false, "#pw-loader-horizon MUST be visible when experimental_mode=true");
  elementsById.get("btn-close-profile-wizard").click();
  assert.strictEqual(modal.classList.contains("hidden"), true, "#btn-close-profile-wizard MUST close modal");

  // 2b. Profiles tab "+ Horizon (EXP)" button MUST open wizard pre-selected to horizon 26.4.1!
  elementsById.get("btn-profiles-new-horizon").click();
  assert.strictEqual(modal.classList.contains("hidden"), false, "#btn-profiles-new-horizon MUST open modal");
  assert.strictEqual(vm.runInContext("state.pwLoader", sandbox), "horizon", "#btn-profiles-new-horizon MUST pre-select horizon loader");
  assert.strictEqual(elementsById.get("pw-version").value, "26.4.1", "Horizon preset MUST set version to 26.4.1");
  elementsById.get("btn-close-profile-wizard").click();

  // 2c. Profile Cards MUST be rendered into #profiles-cards-grid in the Profiles tab!
  const profGrid = elementsById.get("profiles-cards-grid");
  assert.ok(profGrid.children.length >= 1, "#profiles-cards-grid MUST render profile cards");

  // 2d. Clicking every visible sidebar rail button MUST activate an existing tab-panel without error!
  const railBtns = allElements.filter((el) => el.tagName === "BUTTON" && el._classes.has("rail-btn") && !el._classes.has("hidden"));
  assert.ok(railBtns.length >= 7, "Expected visible sidebar rail buttons");
  for (const rb of railBtns) {
    rb.click();
    const tid = rb.dataset.tab;
    const expectedPanel = tid === "mods" ? "tab-modpacks" : `tab-${tid}`;
    assert.ok(elementsById.get(expectedPanel), `Sidebar tab '${tid}' targets missing panel '#${expectedPanel}'`);
  }

  // 2e. Clicking topbar drawer toggle, sidebar toggle, onglet add, ultra-perf open/close MUST not throw!
  ["btn-toggle-launch-drawer", "btn-toggle-sidebar", "btn-onglet-add", "btn-ultra-perf", "btn-close-ultra-perf"].forEach((id) => {
    const el = elementsById.get(id);
    assert.ok(el, `Missing button #${id}`);
    el.click();
  });


  // 2f. Verify <script src="app.js"> is loaded AFTER all modals in ui/index.html
  const scriptIdx = html.indexOf('<script src="app.js"></script>');
  const ultraIdx = html.indexOf('id="ultra-perf-modal"');
  const preflightIdx = html.indexOf('id="preflight-modal"');
  assert.ok(scriptIdx > ultraIdx && scriptIdx > preflightIdx, '<script src="app.js"> MUST appear after all modals in ui/index.html');

  // 2g. Verify .pw-step-pane CSS hides inactive panes and shows .active
  const cssText = fs.readFileSync(path.join(ROOT, "ui", "styles.css"), "utf8");
  assert.ok(cssText.includes(".pw-step-pane { display: none;"), ".pw-step-pane MUST have display: none in ui/styles.css");
  assert.ok(cssText.includes(".pw-step-pane.active { display: flex; }"), ".pw-step-pane.active MUST have display: flex in ui/styles.css");

  // 2h. Full interactive Next -> Back -> Step 6 Profile Wizard transition test
  elementsById.get("btn-dock-new-profile").click();
  const panes = allElements.filter((el) => el._classes.has("pw-step-pane"));
  assert.strictEqual(panes.length, 6, "Expected 6 .pw-step-pane elements");
  assert.strictEqual(vm.runInContext("state.pwStep", sandbox), 1, "Wizard must open on Step 1");
  assert.strictEqual(panes[0].classList.contains("hidden"), false, "Step 1 pane must be visible");
  assert.strictEqual(panes[1].classList.contains("hidden"), true, "Step 2 pane must be hidden on Step 1");
  assert.strictEqual(elementsById.get("btn-pw-prev").disabled, true, "Back must be disabled on Step 1");

  elementsById.get("pw-name").value = "MyTestProfile";
  elementsById.get("btn-pw-next").click();
  assert.strictEqual(vm.runInContext("state.pwStep", sandbox), 2, "Clicking Next must advance to Step 2");
  assert.strictEqual(panes[0].classList.contains("hidden"), true, "Step 1 pane must hide on Step 2");
  assert.strictEqual(panes[1].classList.contains("hidden"), false, "Step 2 pane must be visible on Step 2");
  assert.strictEqual(elementsById.get("btn-pw-prev").disabled, false, "Back must be enabled on Step 2");

  elementsById.get("btn-pw-prev").click();
  assert.strictEqual(vm.runInContext("state.pwStep", sandbox), 1, "Clicking Back must return to Step 1");
  assert.strictEqual(panes[0].classList.contains("hidden"), false, "Step 1 pane must show again after Back");

  for (let step = 1; step < 6; step++) {
    elementsById.get("btn-pw-next").click();
  }
  assert.strictEqual(vm.runInContext("state.pwStep", sandbox), 6, "Clicking Next 5 times must reach Step 6");
  assert.strictEqual(elementsById.get("btn-pw-next").classList.contains("hidden"), true, "Next must hide on Step 6");
  assert.strictEqual(elementsById.get("btn-pw-create").classList.contains("hidden"), false, "Create Profile must show on Step 6");
  elementsById.get("btn-close-profile-wizard").click();


  // 2i. Sidebar toggle MUST toggle .expanded (matching ui/styles.css .astren-rail.expanded)
  const railEl = elementsById.get("astren-rail");
  const wasExpanded = railEl.classList.contains("expanded");
  elementsById.get("btn-toggle-sidebar").click();
  assert.strictEqual(railEl.classList.contains("expanded"), !wasExpanded, "#btn-toggle-sidebar MUST toggle .expanded on #astren-rail");
  elementsById.get("btn-toggle-sidebar").click();
  assert.strictEqual(railEl.classList.contains("expanded"), wasExpanded, "#btn-toggle-sidebar second click MUST restore #astren-rail state");

  assert.strictEqual(runtimeErrors.length, 0, `Errors after clicking buttons:\n${runtimeErrors.join("\n")}`);
  console.log(`UI E2E Button Audit PASS: ${allElements.filter((e) => e.tagName === "BUTTON").length} buttons checked, 0 dead visible buttons, 0 runtime errors.`);
})().catch((err) => {
  console.error("UI E2E Button Audit FAILED:", err.message || err);
  process.exit(1);
});
