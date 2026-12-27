/* McShift core: shared state, formatting, API client and reusable UI pieces. */
"use strict";

let me = null;
const appInfo = { org_name: "McShift", demo: false, ocr: false, ocr_model: "", announcement: "", reminder_hours: "24" };
const pref = { h12: localStorage.getItem("sw_h12") !== "0" };

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pad = n => String(n).padStart(2, "0");

/* ---------- Icons (inline SVG, currentColor) ---------- */
const ICONS = {
  dashboard: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/>',
  camera: '<path d="M4 7h3l2-3h6l2 3h3a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1z"/><circle cx="12" cy="13" r="4"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
  wallet: '<path d="M3 7a2 2 0 0 1 2-2h13v4"/><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M16 14h3"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  bell: '<path d="M18 8a6 6 0 1 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"/><path d="M10 21h4"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3h.1a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9v.1a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2 20c0-3.5 3-5.5 7-5.5s7 2 7 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.5c2.5.6 4 2.4 4 5.5"/>',
  file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M21 20H2"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  menu: '<path d="M3 6h18M3 12h18M3 18h18"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5M21 12H9"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  download: '<path d="M12 3v12M7 10l5 5 5-5"/><path d="M4 21h16"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  alert: '<path d="M12 3 2 21h20z"/><path d="M12 9v5M12 17h.01"/>',
  shield: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>',
  left: '<path d="m15 18-6-6 6-6"/>',
  right: '<path d="m9 18 6-6-6-6"/>',
  pen: '<path d="M3 21l3.5-1 11-11a2.1 2.1 0 0 0-3-3l-11 11z"/><path d="M14 7l3 3"/>',
  coffee: '<path d="M4 8h13v6a5 5 0 0 1-5 5h-3a5 5 0 0 1-5-5z"/><path d="M17 9h2a3 3 0 0 1 0 6h-2M8 3v2M12 3v2"/>',
  key: '<circle cx="7.5" cy="15.5" r="4.5"/><path d="m10.5 12.5 8-8M16 7l3 3M13 10l2 2"/>',
  send: '<path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4z"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  eyeOff: '<path d="M17.94 17.94A10.07 10.07 0 0 1 12 19c-6.5 0-10-7-10-7a18.5 18.5 0 0 1 5.06-5.94M9.9 4.24A9.1 9.1 0 0 1 12 5c6.5 0 10 7 10 7a18.4 18.4 0 0 1-2.16 3.19M14.12 14.12a3 3 0 1 1-4.24-4.24"/><path d="M1 1l22 22"/>',
  swap: '<path d="M7 4 3 8l4 4"/><path d="M3 8h14"/><path d="m17 20 4-4-4-4"/><path d="M21 16H7"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>'
};
function ic(name, cls = "") {
  return `<svg class="icon ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
}
function logoMark() {
  return `<span class="logo" aria-hidden="true"><svg viewBox="0 0 40 40"><rect width="40" height="40" rx="11" fill="#DA291C"/><path d="M11 13h18M11 20h13M11 27h9" fill="none" stroke="#fff" stroke-width="3.4" stroke-linecap="round"/><circle cx="28" cy="27" r="5.2" fill="#FFC72C"/><path d="M28 24.4V27l1.8 1.2" fill="none" stroke="#7a1a12" stroke-width="1.6" stroke-linecap="round"/></svg></span>`;
}
function wordmarkHtml() { return `<span class="wordmark">Mc<span>Shift</span></span>`; }
function brandOrg(name) {
  const v = String(name || "").trim();
  return (!v || v.toLowerCase() === "shiftwise") ? "McShift" : v;
}
function roleLabel(role) {
  return ({ employee: "Employee", manager: "MIC (Manager in Charge)", admin: "Administrator" }[role]) || String(role || "");
}

/* ---------- Formatting helpers ---------- */
function fmtTime(t) {
  if (!t) return "—";
  if (!pref.h12) return t;
  const [h, m] = t.split(":").map(Number);
  return `${((h + 11) % 12) + 1}:${pad(m)} ${h >= 12 ? "PM" : "AM"}`;
}
function fmtTimeShort(t) {
  if (!t) return "";
  if (!pref.h12) return t;
  const [h, m] = t.split(":").map(Number);
  return `${((h + 11) % 12) + 1}:${pad(m)}${h >= 12 ? "p" : "a"}`;
}
function minsOf(t) { return (+t.slice(0, 2)) * 60 + (+t.slice(3)); }
function spanMin(a, b) { return (minsOf(b) - minsOf(a) + 1440) % 1440; }
function hoursNum(mins) { return Math.round((mins / 60) * 100) / 100; }
function hoursText(mins) { const h = mins / 60; return (Math.round(h * 100) / 100).toString(); }
function money(v) {
  const n = Number(v);
  return "₱" + (isFinite(n) ? n : 0).toLocaleString("en-PH", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
function rateMoney(v) {
  if (v === null || v === undefined || v === "") return "—";
  const n = Number(v);
  if (!isFinite(n)) return esc(v);
  return "₱" + n.toLocaleString("en-PH", { minimumFractionDigits: 2, maximumFractionDigits: 3 });
}
function todayISO() { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; }
function parseISO(iso) { const [y, m, d] = String(iso).split("-").map(Number); return new Date(y, m - 1, d); }
function toISO(d) { return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; }
function addDays(iso, n) { const d = parseISO(iso); d.setDate(d.getDate() + n); return toISO(d); }
function startOfWeek(iso) { const d = parseISO(iso); d.setDate(d.getDate() - d.getDay()); return toISO(d); }
function addMonths(ym, n) { const [y, m] = ym.split("-").map(Number); const d = new Date(y, m - 1 + n, 1); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}`; }
function fmtDate(iso, opts) { return parseISO(iso).toLocaleDateString("en-US", opts || { weekday: "short", month: "short", day: "numeric" }); }
function fmtDayLong(iso) { return parseISO(iso).toLocaleDateString("en-US", { weekday: "long", year: "numeric", month: "long", day: "numeric" }); }
function monthLabel(ym) { const [y, m] = ym.split("-").map(Number); return new Date(y, m - 1, 1).toLocaleDateString("en-US", { month: "long", year: "numeric" }); }
function stampText(s) { return s ? String(s).replace("T", " ").slice(0, 16) + " UTC" : "—"; }
function shiftRange(s) {
  if (!s) return "";
  return `${fmtTime(s.start)} – ${s.end ? fmtTime(s.end) : "(end not listed)"}`;
}
function shiftRangeShort(s) {
  if (!s) return "";
  return `${fmtTimeShort(s.start)}–${s.end ? fmtTimeShort(s.end) : "?"}`;
}
function daysLabel(iso) { return fmtDate(iso, { weekday: "short", month: "short", day: "numeric" }); }

/* ---------- API client ---------- */
async function call(path, body) {
  const opts = body === undefined
    ? { credentials: "same-origin" }
    : {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": me ? me.csrf : "" },
        body: JSON.stringify(body)
      };
  let r;
  try { r = await fetch("/api/" + path, opts); }
  catch (e) { toast("Network error. Check that the server is running.", "error"); throw new Error("Network error. Check that the server is running."); }
  let data = null;
  try { data = await r.json(); } catch (e) { data = { error: "Unexpected server response." }; }
  if (r.status === 401 && me) {
    me = null;
    toast("Your session ended. Sign in again.", "error");
    if (typeof loginScreen === "function") loginScreen();
    const err = new Error(data.error || "Please sign in.");
    err.status = 401;
    throw err;
  }
  if (!r.ok) {
    const err = new Error((data && data.error) || "Request failed.");
    err.status = r.status;
    err.data = data || {};
    throw err;
  }
  return data;
}

async function downloadUrl(url, fallbackName) {
  try {
    const r = await fetch(url, { credentials: "same-origin" });
    if (!r.ok) {
      let msg = "Download failed.";
      try { msg = (await r.json()).error || msg; } catch (e) { /* ignore */ }
      toast(msg, "error");
      return;
    }
    const blob = await r.blob();
    const m = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") || "");
    const name = m ? m[1] : fallbackName;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
    toast("Download started: " + name, "success");
  } catch (e) {
    toast("Download failed. Check your connection.", "error");
  }
}

/* ---------- Toast, modal, confirm ---------- */
function toast(message, kind = "success") {
  const box = $("#toasts");
  if (!box) return;
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.innerHTML = `${ic(kind === "error" ? "alert" : kind === "info" ? "info" : "check")}<span>${esc(message)}</span>`;
  box.appendChild(el);
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 260); }, 4200);
}

function openModal({ title, html, size = "" }) {
  const root = $("#modal-root");
  root.innerHTML = `<div class="modal-overlay" id="modalOverlay">
    <div class="modal ${size}" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <div class="modal-head"><h2>${esc(title)}</h2><button class="icon-btn" id="modalClose" aria-label="Close dialog">${ic("x")}</button></div>
      <div class="modal-body">${html}</div>
    </div></div>`;
  const overlay = $("#modalOverlay");
  const onKey = e => { if (e.key === "Escape") close(); };
  function close() {
    document.removeEventListener("keydown", onKey);
    if (root.firstChild) root.innerHTML = "";
  }
  document.addEventListener("keydown", onKey);
  $("#modalClose").onclick = close;
  overlay.addEventListener("mousedown", e => { if (e.target === overlay) close(); });
  return { root, body: overlay.querySelector(".modal-body"), close };
}

function confirmDialog({ title = "Are you sure?", message, confirmLabel = "Confirm", danger = false }) {
  return new Promise(resolve => {
    let result = false, finished = false;
    const modal = openModal({
      title, size: "sm",
      html: `<p class="modal-text">${esc(message)}</p>
        <div class="modal-actions">
          <button class="btn ghost" id="cNo">Cancel</button>
          <button class="btn ${danger ? "danger" : "primary"}" id="cYes">${esc(confirmLabel)}</button>
        </div>`
    });
    const onEsc = e => { if (e.key === "Escape") finish(false); };
    function finish(value) {
      if (finished) return;
      finished = true;
      result = value;
      document.removeEventListener("keydown", onEsc);
      modal.close();
      resolve(value);
    }
    document.addEventListener("keydown", onEsc);
    modal.root.querySelector("#cNo").onclick = () => finish(false);
    modal.root.querySelector("#cYes").onclick = () => finish(true);
    modal.root.querySelector("#modalClose").onclick = () => finish(false);
    modal.root.querySelector("#modalOverlay").addEventListener("mousedown", e => {
      if (e.target.id === "modalOverlay") finish(false);
    });
  });
}

/* ---------- Shared UI builders ---------- */
const STATUS_TONE = {
  pending: "amber", approved: "green", rejected: "red", cancelled: "gray",
  active: "green", inactive: "gray", employee: "gray", manager: "amber", admin: "red",
  published: "green", review: "amber",
  "VERIFIED": "green", "NEEDS REVIEW": "amber", "UNMATCHED": "red", "INVALID": "red", skipped: "gray",
  "PENDING_VERIFICATION": "amber", "VERIFIED_EMPLOYEE_SCAN": "green", "MATCHED": "green", "CONFLICT": "red",
  "REJECTED": "red", "APPROVED": "green", "SUBMITTED": "blue", "PREVIEW": "gray", "PUBLISHED": "green",
  "REVIEW": "amber", "PARTIAL": "amber", "NO_OFFICIAL_SCHEDULE": "gray", "CANCELLED": "gray", "OFFICIAL": "blue"
};
function badge(status, text) {
  const s = String(status || "");
  const tone = STATUS_TONE[s] || "blue";
  const label = text || (s.charAt(0).toUpperCase() + s.slice(1));
  return `<span class="badge ${tone}">${esc(label)}</span>`;
}
function loadingBlock(text = "Loading…") {
  return `<div class="loading">${ic("refresh", "spin")}<span>${esc(text)}</span></div>`;
}
function errorBlock(msg) {
  return `<div class="error-box">${ic("alert")}<div><b>Something went wrong</b><p>${esc(msg || "Please try again.")}</p></div></div>`;
}
function emptyState(title, text, iconName = "file", action = "") {
  return `<div class="empty">${ic(iconName)}<h3>${esc(title)}</h3><p>${esc(text)}</p>${action}</div>`;
}
function statCard({ label, value, sub = "", icon = "chart", tone = "blue" }) {
  return `<div class="stat card">
    <div class="stat-icon ${tone}">${ic(icon)}</div>
    <div class="stat-body"><span class="stat-label">${esc(label)}</span><b class="stat-value">${value}</b>${sub ? `<span class="stat-sub">${sub}</span>` : ""}</div>
  </div>`;
}
function tableHtml(headers, rowsHtml, emptyText = "Nothing to show yet.") {
  return `<div class="table-wrap"><table>
    <thead><tr>${headers.map(h => `<th>${h}</th>`).join("")}</tr></thead>
    <tbody>${rowsHtml.join("") || `<tr><td colspan="${headers.length}"><div class="empty small"><p>${esc(emptyText)}</p></div></td></tr>`}</tbody>
  </table></div>`;
}
function pagerHtml(page, pages) {
  if (pages <= 1) return "";
  return `<div class="pager">
    <button class="btn ghost sm" data-page="${page - 1}" ${page <= 0 ? "disabled" : ""}>${ic("left")} Prev</button>
    <span class="muted small">Page ${page + 1} of ${pages}</span>
    <button class="btn ghost sm" data-page="${page + 1}" ${page >= pages - 1 ? "disabled" : ""}>Next ${ic("right")}</button>
  </div>`;
}
function bindPager(root, page, pages, onPage) {
  $$("[data-page]", root).forEach(btn => {
    btn.onclick = () => {
      if (btn.disabled) return;
      const next = Number(btn.dataset.page);
      if (next >= 0 && next < pages) onPage(next);
    };
  });
}
function infoRow(label, value) {
  return `<div class="kv-row"><span>${esc(label)}</span><b>${value}</b></div>`;
}

/* Time format toggle, shared by the top bar and settings. */
function setTimeFormat(h12) {
  pref.h12 = h12;
  localStorage.setItem("sw_h12", h12 ? "1" : "0");
  const btn = $("#fmtBtn");
  if (btn) btn.querySelector("span").textContent = h12 ? "12-hour" : "24-hour";
  if (typeof route === "function" && me && !me.mustChange) route();
}

/* Mobile tables: label each cell from its header so CSS can stack rows as cards. */
function enhanceTables(root = document) {
  const scope = root && root.querySelectorAll ? root : document;
  scope.querySelectorAll("table").forEach(table => {
    if (table.classList.contains("review-table")) {
      const wrap = table.closest(".table-wrap");
      if (wrap) wrap.classList.add("review-wrap");
      return;
    }
    if (table.dataset.enhanced) return;
    const heads = $$("thead th", table).map(th => th.textContent.trim());
    if (!heads.length) return;
    $$("tbody tr", table).forEach(tr => {
      $$("td", tr).forEach((td, i) => {
        if (!td.hasAttribute("colspan")) td.setAttribute("data-label", heads[i] || "");
      });
    });
    table.dataset.enhanced = "1";
    const wrap = table.closest(".table-wrap");
    if (wrap) wrap.classList.add("rtable");
  });
}
function watchTables() {
  enhanceTables(document);
  if (typeof MutationObserver === "undefined") return;
  let pending = false;
  const obs = new MutationObserver(() => {
    if (pending) return;
    pending = true;
    setTimeout(() => { pending = false; enhanceTables(document); }, 20);
  });
  ["#app", "#modal-root"].forEach(sel => { const el = $(sel); if (el) obs.observe(el, { childList: true, subtree: true }); });
}

/* Page scaffold: sets the title, shows a loader, then runs the loader function. */
function page(title, sub, loader) {
  if (typeof setTitle === "function") setTitle(title, sub || "");
  const host = $("#view");
  host.innerHTML = loadingBlock();
  window.scrollTo({ top: 0, behavior: "instant" in window ? "instant" : "auto" });
  Promise.resolve().then(() => loader(host)).then(() => enhanceTables(host)).catch(err => {
    if (host.isConnected) host.innerHTML = errorBlock(err && err.message);
  });
}

/* Client-side validation helper, mirrors the server rules for schedule cells. */
const CELL_RE = /^\s*(OFF\.?|RD|REST(?:\s+DAY)?|DAY\s+OFF|([01]?\d|2[0-3]):?[0-5]\d(\s*(?:-|–|—|\bto\b)\s*([01]?\d|2[0-3]):?[0-5]\d)?)\s*$/i;
function cellIsValid(value) { return CELL_RE.test(String(value || "")); }

/* Start table enhancement after the document is ready. */
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", watchTables);
else watchTables();
