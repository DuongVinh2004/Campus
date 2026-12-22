// Strict UI crawler for runtime 8015 (local demo accounts only; passwords are read from the local credential files
// and never printed). For one account it opens every page at desktop/mobile x light/dark and records, per page:
//   document status and final URL, console errors, page errors, failed requests;
//   horizontal overflow, elements sticking out of the viewport, clipped text;
//   every control: accessible name, role, size (WCAG 2.2 target 24 px), placeholder-only inputs, buttons without type
//   inside forms, href="#", duplicated names; images without alt; h1 count and heading-level skips; landmarks;
//   colour contrast of every text element (WCAG AA 4.5:1, 3:1 for large text); keyboard focus visibility;
//   timing (TTFB, DCL, LCP, CLS, JS bytes); the visible text (for the language audit) and a screenshot.
// At desktop/light it also clicks every control that does not write data (writes are exercised by the flow
// harnesses) and records what happened: dialog (with name, focus inside, Esc closes), navigation, network calls,
// DOM changes, errors. A control whose click changes nothing is reported as dead.
// Usage: node ui_strict_crawl.mjs <out-dir> <username|anon> [--pages a,b] [--modes desktop-light,mobile-light,...] [--no-click]
import { chromium } from "../../../apps/web/node_modules/@playwright/test/index.mjs";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..").replaceAll("\\", "/") + "/";
const BASE = process.env.CAMPUS_BASE || "http://127.0.0.1:8015";
const args = process.argv.slice(2);
const out = args[0];
const username = args[1] || "anon";
const opt = (name, fallback) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : fallback; };
const ALL_PAGES = "login,offline,chat,services,services/procedures,tickets,schedule,rooms,notifications,announcements,announcements/manage,policy/simulator,privacy,learning,memory,staff,admin,admin/features,knowledge,knowledge/documents,knowledge/sources,knowledge/freshness,knowledge/quality,knowledge/crawl,knowledge/policy-rules,knowledge/policy-graph,knowledge/policy-impact,registration,training,training/approvals,training/assignments";
const pages = opt("--pages", ALL_PAGES).split(",").filter(Boolean).map((p) => "/" + p.replace(/^\/+/, ""));
const modes = opt("--modes", "desktop-light,mobile-light,desktop-dark,mobile-dark").split(",");
const doClick = !args.includes("--no-click");
const MODE = {
  "desktop-light": { viewport: { width: 1360, height: 900 }, dark: false },
  "mobile-light": { viewport: { width: 375, height: 812 }, dark: false, mobile: true },
  "desktop-dark": { viewport: { width: 1360, height: 900 }, dark: true },
  "mobile-dark": { viewport: { width: 375, height: 812 }, dark: true, mobile: true },
  "tablet-light": { viewport: { width: 768, height: 1024 }, dark: false },
  "desktop-en": { viewport: { width: 1360, height: 900 }, dark: false, lang: "en" },
};
// Controls that are never clicked: sign out, downloads/print, microphone/camera/file pickers, language and theme
// switches (they persist a preference; both are covered by their own modes). Every other control is clicked while
// every mutating /v1 request (anything but GET/HEAD and preview calls) is blocked and recorded, so a click can never
// write data or send a paid chat turn, and a control that writes without a preview/confirmation step shows up.
const SKIP = /đăng xuất|tải về|tải xuống|^xuất|\bin\b|ghi âm|micro|giọng nói|chụp|tiếng anh|tiếng việt|english|vietnamese|giao diện (tối|sáng)|chọn tệp|đính kèm|tải lên|upload/i;

function credentialsFor(user) {
  const dir = ROOT + "infra/local/knowledge-platform-20261023/";
  for (const f of ["student", "staff", "owner"]) {
    const c = JSON.parse(fs.readFileSync(dir + f + "-credentials.json", "utf8"));
    if (c.username === user) return c;
  }
  const contributor = JSON.parse(fs.readFileSync(dir + "contributor-ctv.demo01-credentials.json", "utf8"));
  if (contributor.username === user) return contributor;
  for (const a of JSON.parse(fs.readFileSync(dir + "campus-directory-credentials.json", "utf8")).accounts) if (a.username === user) return a;
  for (const a of JSON.parse(fs.readFileSync(ROOT + "infra/local/learning-materials-20261104-01/credentials.json", "utf8")).accounts) if (a.username === user) return a;
  throw new Error("no credentials for " + user);
}

fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });

async function newContext(mode) {
  const m = MODE[mode];
  const ctx = await browser.newContext({ viewport: m.viewport, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh", colorScheme: m.dark ? "dark" : "light",
    isMobile: !!m.mobile, hasTouch: !!m.mobile, deviceScaleFactor: 1 });
  if (m.lang) await ctx.addCookies([{ name: "lang", value: m.lang, url: BASE }]);
  if (username !== "anon") {
    const c = credentialsFor(username);
    const r = await ctx.request.post(BASE + "/v1/knowledge/platform/session", { data: { username: c.username, password: c.password }, headers: { Origin: BASE } });
    if (r.status() !== 200) throw new Error(`login ${username} -> ${r.status()}`);
  }
  return ctx;
}

// Collected in the page: everything static about the screen.
function inspect() {
  const visible = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none" && Number(s.opacity) > 0.01; };
  const parse = (c) => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; };
  const lum = ({ r, g, b }) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const blend = (fg, bg) => ({ r: fg.r * fg.a + bg.r * (1 - fg.a), g: fg.g * fg.a + bg.g * (1 - fg.a), b: fg.b * fg.a + bg.b * (1 - fg.a), a: 1 });
  const bgOf = (el) => {
    const layers = [];
    for (let n = el; n; n = n.parentElement) {
      const s = getComputedStyle(n);
      if (s.backgroundImage && s.backgroundImage !== "none" && !s.backgroundImage.startsWith("url(")) return null; // gradient: unknown
      const c = parse(s.backgroundColor);
      if (c && c.a > 0) { layers.push(c); if (c.a >= 1) break; }
    }
    let base = { r: 255, g: 255, b: 255, a: 1 };
    if (!layers.length || layers[layers.length - 1].a < 1) base = document.documentElement.matches(".dark,[data-theme=dark]") || matchMedia("(prefers-color-scheme: dark)").matches ? { r: 18, g: 18, b: 18, a: 1 } : base;
    let c = base;
    for (const l of layers.reverse()) c = blend(l, c);
    return c;
  };
  const nameOf = (el) => {
    const labelled = (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean).map((id) => document.getElementById(id)?.textContent || "").join(" ").trim();
    const fromLabel = el.labels ? [...el.labels].map((l) => l.innerText).join(" ").trim() : "";
    const img = el.querySelector?.("img[alt]")?.getAttribute("alt") || "";
    return (el.getAttribute("aria-label") || labelled || fromLabel || (el.tagName === "INPUT" && ["submit", "button"].includes(el.type) ? el.value : "") || el.innerText || img || el.getAttribute("title") || "").trim().replace(/\s+/g, " ");
  };
  const W = innerWidth;
  const controls = [];
  const names = new Map();
  for (const el of document.querySelectorAll("button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button], [role=tab], [role=link], [role=checkbox], [role=switch], [role=menuitem], [tabindex]:not([tabindex='-1'])")) {
    if (!visible(el)) continue;
    const r = el.getBoundingClientRect();
    const name = nameOf(el);
    const tag = el.tagName.toLowerCase();
    const inline = tag === "a" && el.closest("p, li") && getComputedStyle(el).display === "inline";
    const issues = [];
    if (!name) issues.push("no-name");
    if ((tag === "input" || tag === "textarea" || tag === "select") && !el.getAttribute("aria-label") && !el.getAttribute("aria-labelledby") && !(el.labels && el.labels.length) && !el.getAttribute("title")) issues.push(el.getAttribute("placeholder") ? "placeholder-only-label" : "no-label");
    if (!inline && (r.width < 24 || r.height < 24) && !["checkbox", "radio"].includes(el.type)) issues.push(`target<24 (${Math.round(r.width)}x${Math.round(r.height)})`);
    if ((el.type === "checkbox" || el.type === "radio") && (r.width < 16 || r.height < 16)) issues.push(`small-checkbox (${Math.round(r.width)}x${Math.round(r.height)})`);
    if (tag === "button" && !el.getAttribute("type") && el.closest("form")) issues.push("button-without-type-in-form");
    if (tag === "a" && (/^#?$/.test(el.getAttribute("href")) || /^javascript:/i.test(el.getAttribute("href")))) issues.push("href-#");
    if (el.getAttribute("role") === "button" && tag !== "button" && el.tabIndex < 0) issues.push("role-button-not-focusable");
    if (r.right > W + 1 || r.left < -1) issues.push("outside-viewport");
    const key = name.toLowerCase();
    if (name && tag !== "input") names.set(key, (names.get(key) || 0) + 1);
    controls.push({ tag, role: el.getAttribute("role") || undefined, type: el.getAttribute("type") || undefined, name: name.slice(0, 90), href: el.getAttribute("href") || undefined,
      disabled: el.disabled || el.getAttribute("aria-disabled") === "true" || undefined, expanded: el.getAttribute("aria-expanded") || undefined,
      w: Math.round(r.width), h: Math.round(r.height), issues });
  }
  const contrast = [];
  const clipped = [];
  const seen = new Set();
  for (const el of document.querySelectorAll("body *")) {
    if (!visible(el) || ["SCRIPT", "STYLE", "SVG", "PATH", "NOSCRIPT"].includes(el.tagName)) continue;
    const own = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join("").trim();
    if (!own) continue;
    const s = getComputedStyle(el);
    const fg = parse(s.color);
    const bg = bgOf(el);
    if (fg && bg) {
      const c = blend(fg, bg);
      const L1 = lum(c), L2 = lum(bg);
      const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
      const size = parseFloat(s.fontSize);
      const large = size >= 24 || (size >= 18.66 && Number(s.fontWeight) >= 700);
      const need = large ? 3 : 4.5;
      const disabled = el.closest("[disabled],[aria-disabled=true]");
      if (ratio < need && !disabled) {
        const k = own.slice(0, 40) + "|" + ratio.toFixed(2);
        if (!seen.has(k)) { seen.add(k); contrast.push({ text: own.slice(0, 60), ratio: Number(ratio.toFixed(2)), need, size, color: s.color, bg: `rgb(${Math.round(bg.r)}, ${Math.round(bg.g)}, ${Math.round(bg.b)})` }); }
      }
    }
    if (parseFloat(s.fontSize) < 12) clipped.push({ kind: "font<12px", text: own.slice(0, 60), size: s.fontSize });
    const hidden = ["hidden", "clip"].includes(s.overflowX) || ["hidden", "clip"].includes(s.overflow);
    if (hidden && el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 2) clipped.push({ kind: s.textOverflow === "ellipsis" ? (el.getAttribute("title") ? "ellipsis-with-title" : "ellipsis-no-title") : "clipped", text: own.slice(0, 80), w: el.clientWidth, sw: el.scrollWidth });
  }
  const headings = [...document.querySelectorAll("h1,h2,h3,h4,h5,h6")].filter(visible).map((h) => ({ level: Number(h.tagName[1]), text: h.innerText.trim().slice(0, 90) }));
  const skips = [];
  for (let i = 1; i < headings.length; i++) if (headings[i].level > headings[i - 1].level + 1) skips.push(`${headings[i - 1].level}->${headings[i].level} «${headings[i].text.slice(0, 40)}»`);
  const wide = [...document.querySelectorAll("body *")].filter((el) => { if (!visible(el)) return false; const r = el.getBoundingClientRect(); return r.right > W + 2 && r.width < W * 3; })
    .filter((el) => !el.closest("[style*=overflow], .overflow-x-auto, .overflow-auto, .overflow-x-scroll"))
    .slice(0, 8).map((el) => `${el.tagName.toLowerCase()}.${(el.className && el.className.baseVal === undefined ? el.className : "").toString().split(" ").slice(0, 2).join(".")} right=${Math.round(el.getBoundingClientRect().right)}`);
  const imgs = [...document.querySelectorAll("img")].filter(visible).filter((i) => !i.hasAttribute("alt")).map((i) => i.src.slice(-60));
  const dupNames = [...names.entries()].filter(([, n]) => n > 1).map(([k, n]) => `${k.slice(0, 50)} ×${n}`);
  const text = (document.querySelector("main") || document.body).innerText;
  const all = document.body.innerText;
  return {
    title: document.title, lang: document.documentElement.lang, url: location.pathname + location.search,
    hOverflow: document.documentElement.scrollWidth > W + 1 ? document.documentElement.scrollWidth - W : 0, wide,
    h1: headings.filter((h) => h.level === 1).length, headings: headings.slice(0, 25), headingSkips: skips,
    landmarks: { main: document.querySelectorAll("main").length, nav: document.querySelectorAll("nav").length, navUnlabeled: [...document.querySelectorAll("nav")].filter((n) => !n.getAttribute("aria-label") && !n.getAttribute("aria-labelledby")).length },
    controls, dupNames, imgsNoAlt: imgs, contrast: contrast.slice(0, 60), contrastCount: contrast.length, clipped: clipped.slice(0, 40), clippedCount: clipped.length,
    codes: [...new Set(all.match(/\b[A-Z][A-Z0-9]*_[A-Z0-9_]{2,}\b/g) || [])].slice(0, 30),
    junk: [...new Set(all.match(/\b(undefined|null|NaN|\[object Object\]|Invalid Date|true|false)\b/g) || [])],
    alerts: [...document.querySelectorAll("[role=alert]")].filter(visible).map((a) => a.innerText.trim().slice(0, 200)).filter(Boolean),
    text: text.slice(0, 20000),
  };
}

async function timing(page) {
  return page.evaluate(() => new Promise((resolve) => {
    const nav = performance.getEntriesByType("navigation")[0] || {};
    let lcp = 0, cls = 0;
    try { new PerformanceObserver((l) => { for (const e of l.getEntries()) lcp = Math.max(lcp, e.startTime); }).observe({ type: "largest-contentful-paint", buffered: true }); } catch {}
    try { new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) cls += e.value; }).observe({ type: "layout-shift", buffered: true }); } catch {}
    setTimeout(() => {
      const res = performance.getEntriesByType("resource");
      const js = res.filter((r) => r.initiatorType === "script" || r.name.endsWith(".js")).reduce((s, r) => s + (r.transferSize || r.encodedBodySize || 0), 0);
      resolve({ ttfb: Math.round(nav.responseStart || 0), dcl: Math.round(nav.domContentLoadedEventEnd || 0), load: Math.round(nav.loadEventEnd || 0), lcp: Math.round(lcp), cls: Number(cls.toFixed(3)), jsKB: Math.round(js / 1024), requests: res.length });
    }, 300);
  }));
}

async function focusCheck(page) {
  // Tab through up to 60 stops; a stop whose outline and box-shadow equal the unfocused state is "focus not visible".
  return page.evaluate(async () => {
    const stops = [];
    const els = [...document.querySelectorAll("a[href], button:not([disabled]), input:not([type=hidden]):not([disabled]), select, textarea, summary, [tabindex]:not([tabindex='-1'])")]
      .filter((el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== "hidden"; }).slice(0, 60);
    for (const el of els) {
      const before = getComputedStyle(el);
      const b = [before.outlineStyle, before.outlineWidth, before.boxShadow, before.borderColor, before.backgroundColor].join("|");
      el.focus({ focusVisible: true });
      await new Promise((r) => requestAnimationFrame(r));
      const after = getComputedStyle(el);
      const a = [after.outlineStyle, after.outlineWidth, after.boxShadow, after.borderColor, after.backgroundColor].join("|");
      const visibleRing = (after.outlineStyle !== "none" && parseFloat(after.outlineWidth) > 0) || a !== b;
      if (document.activeElement === el && !visibleRing) stops.push((el.getAttribute("aria-label") || el.innerText || el.getAttribute("placeholder") || el.tagName).trim().slice(0, 50));
      el.blur();
    }
    return { checked: els.length, invisible: stops };
  });
}

const report = { username, base: BASE, startedAt: new Date().toISOString(), pages: [] };
const watchers = (page, bucket) => {
  page.on("console", (m) => { if (m.type() === "error") bucket.console.push(m.text().slice(0, 300)); });
  page.on("pageerror", (e) => bucket.console.push("pageerror: " + String(e).slice(0, 300)));
  page.on("response", (r) => { if (r.status() >= 400 && r.url().startsWith(BASE)) bucket.failed.push(`${r.status()} ${r.request().method()} ${r.url().replace(BASE, "").slice(0, 160)}`); });
  page.on("request", () => { bucket.requests += 1; });
};

for (const mode of modes) {
  const ctx = await newContext(mode);
  for (const p of pages) {
    const page = await ctx.newPage();
    const bucket = { console: [], failed: [], requests: 0 };
    watchers(page, bucket);
    let status = 0;
    try {
      const resp = await page.goto(BASE + p, { waitUntil: "networkidle", timeout: 45000 });
      status = resp ? resp.status() : 0;
    } catch (e) { bucket.console.push("goto: " + String(e).slice(0, 200)); }
    await page.waitForTimeout(900);
    const info = await page.evaluate(inspect).catch((e) => ({ error: String(e).slice(0, 300) }));
    const perf = await timing(page).catch(() => ({}));
    const focus = mode === "desktop-light" ? await focusCheck(page).catch((e) => ({ error: String(e).slice(0, 200) })) : undefined;
    const shot = `${out}/${username}_${mode}${p.replace(/\//g, "_")}.png`;
    await page.screenshot({ path: shot, fullPage: true }).catch(() => {});
    const entry = { mode, path: p, status, ...info, perf, focus, console: [...bucket.console], failed: [...bucket.failed], clicks: undefined };

    if (doClick && mode === "desktop-light" && info.url && !info.url.startsWith("/login") || (doClick && mode === "desktop-light" && p === "/login")) {
      const clicks = [];
      const blocked = [];
      await page.route(BASE + "/v1/**", (route) => {
        const req = route.request();
        if (["GET", "HEAD"].includes(req.method()) || /preview/i.test(req.url())) return route.continue();
        blocked.push(`${req.method()} ${req.url().replace(BASE, "").slice(0, 120)}`);
        return route.abort("blockedbyclient");
      });
      page.on("dialog", (d) => { blocked.push("native-dialog: " + d.message().slice(0, 80)); d.dismiss().catch(() => {}); });
      page.on("download", (d) => { blocked.push("download: " + d.suggestedFilename()); d.cancel().catch(() => {}); });
      const candidates = (info.controls || []).filter((c) => !c.disabled && (c.tag === "button" || c.tag === "summary" || ["button", "tab", "switch", "menuitem"].includes(c.role)));
      const occurrence = new Map();
      const kinds = new Map();
      for (const c of candidates) {
        const n = occurrence.get(c.name) || 0;
        occurrence.set(c.name, n + 1);
        if (!c.name) { clicks.push({ name: "(không tên)", result: "skipped-no-name" }); continue; }
        if (SKIP.test(c.name)) { clicks.push({ name: c.name, result: "skipped" }); continue; }
        // Rows of one list (tickets, rooms, history) behave alike: click the first 3 of a kind, record the rest.
        const signature = c.name.replace(/[0-9]+/g, "#").split(" ").slice(0, 2).join(" ").toLowerCase();
        const seenKind = (kinds.get(signature) || 0) + 1;
        kinds.set(signature, seenKind);
        if (seenKind > 3 || clicks.filter((k) => k.mut !== undefined).length >= 60) { clicks.push({ name: c.name, result: "skipped-repeat" }); continue; }
        const before = { console: bucket.console.length, failed: bucket.failed.length, requests: bucket.requests, url: page.url() };
        const loc = page.locator("button, summary, [role=button], [role=tab], [role=switch], [role=menuitem]").filter({ visible: true });
        const handle = await (async () => {
          const all = await loc.all();
          let k = 0;
          for (const h of all) {
            const nm = await h.evaluate((el) => (el.getAttribute("aria-label") || (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean).map((id) => document.getElementById(id)?.textContent || "").join(" ").trim() || el.innerText || el.getAttribute("title") || "").trim().replace(/\s+/g, " ").slice(0, 90)).catch(() => "");
            if (nm === c.name) { if (k === n) return h; k += 1; }
          }
          return null;
        })();
        if (!handle) { clicks.push({ name: c.name, result: "not-found-after-reset" }); continue; }
        const mutations = await page.evaluate(() => { window.__mut = 0; window.__mo?.disconnect(); window.__mo = new MutationObserver((l) => { window.__mut += l.length; }); window.__mo.observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true }); return 0; });
        void mutations;
        try { await handle.click({ timeout: 4000 }); } catch (e) { clicks.push({ name: c.name, result: "click-failed", error: String(e).split("\n")[0].slice(0, 160) }); continue; }
        await page.waitForTimeout(900);
        const after = await page.evaluate(() => {
          const dlg = [...document.querySelectorAll("[role=dialog],[role=alertdialog],dialog[open]")].find((d) => { const r = d.getBoundingClientRect(); return r.width > 0 && r.height > 0; });
          const name = dlg ? (dlg.getAttribute("aria-label") || (dlg.getAttribute("aria-labelledby") && document.getElementById(dlg.getAttribute("aria-labelledby"))?.innerText) || "").trim() : undefined;
          return { mut: window.__mut || 0, dialog: !!dlg, dialogName: name, focusInside: dlg ? dlg.contains(document.activeElement) : undefined, url: location.href };
        }).catch(() => ({ mut: -1 }));
        const writes = blocked.splice(0);
        const res = { name: c.name, writes, mut: after.mut, requests: bucket.requests - before.requests, newConsole: bucket.console.slice(before.console), newFailed: bucket.failed.slice(before.failed) };
        if (after.url !== before.url) res.navigated = after.url.replace(BASE, "");
        if (after.dialog) {
          res.dialog = { name: after.dialogName || "", focusInside: after.focusInside };
          await page.keyboard.press("Escape");
          await page.waitForTimeout(400);
          res.dialog.escCloses = !(await page.evaluate(() => !![...document.querySelectorAll("[role=dialog],[role=alertdialog],dialog[open]")].find((d) => d.getBoundingClientRect().width > 0)));
        }
        const realConsole = res.newConsole.filter((m) => !/ERR_FAILED|net::ERR_|blocked-by-audit/i.test(m));
        res.result = res.newFailed.some((f) => /^5/.test(f)) || realConsole.length ? "error" : (writes.length && !res.dialog ? "write-without-dialog" : (res.mut === 0 && !res.requests && !res.navigated && !res.dialog ? "no-effect" : "ok"));
        clicks.push(res);
        // Reset state for the next control.
        if (res.navigated || res.dialog || res.mut > 0) {
          await page.goto(BASE + p, { waitUntil: "networkidle", timeout: 45000 }).catch(() => {});
          await page.waitForTimeout(500);
        }
      }
      entry.clicks = clicks;
    }
    report.pages.push(entry);
    const c = entry.controls || [];
    console.log(JSON.stringify({ mode, path: p, status, url: entry.url, ms: perf.load, console: entry.console.length, failed: entry.failed.length, controls: c.length,
      ctlIssues: c.filter((x) => x.issues.length).length, contrast: entry.contrastCount, clipped: entry.clippedCount, hOverflow: entry.hOverflow,
      clicks: entry.clicks ? entry.clicks.length : undefined, clickErr: entry.clicks ? entry.clicks.filter((k) => k.result === "error").length : undefined,
      noEffect: entry.clicks ? entry.clicks.filter((k) => k.result === "no-effect").length : undefined }));
    await page.close();
  }
  await ctx.close();
}
report.finishedAt = new Date().toISOString();
fs.writeFileSync(path.join(out, `${username}.json`), JSON.stringify(report, null, 1));
await browser.close();
