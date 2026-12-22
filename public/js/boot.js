/* McShift boot: login, forced password change, role layouts, navigation and routing. */
"use strict";

const PAGES = {
  employee: {
    default: "dashboard",
    items: {
      dashboard: { label: "Employee Dashboard", icon: "dashboard", fn: () => empDashboard(), title: "Employee Dashboard", sub: "Your work summary for today" },
      schedule: { label: "My Work Schedule", icon: "calendar", fn: () => empSchedule(), title: "My Work Schedule", sub: "Daily, weekly and monthly views of your published schedule" },
      salary: { label: "Earnings Overview", icon: "wallet", fn: () => empSalary(), title: "Earnings Overview", sub: "Cutoff estimates from scheduled hours and approved overtime" },
      overtime: { label: "Overtime Requests", icon: "send", fn: () => overtimePage(), title: "Overtime Requests", sub: "Request extra hours and follow their approval status" },
      notes: { label: "Notifications", icon: "bell", fn: () => notesPage(), title: "Notifications", sub: "Schedule updates, overtime decisions and announcements" },
      profile: { label: "Profile", icon: "user", fn: () => empProfile(), title: "Profile", sub: "Your account information and employment details" },
      settings: { label: "Settings", icon: "settings", fn: () => empSettings(), title: "Settings", sub: "Time format, password and account security" }
    }
  },
  manager: {
    default: "dashboard",
    items: {
      dashboard: { label: "Dashboard", icon: "dashboard", fn: () => mgrDashboard(), title: "MIC Dashboard", sub: "Overtime overview and crew activity" },
      approvals: { label: "Pending Approvals", icon: "pen", fn: () => mgrApprovals(), title: "Pending Approvals", sub: "Review overtime requests and sign your decision" },
      records: { label: "Overtime Records", icon: "list", fn: () => mgrRecords(), title: "Overtime Records", sub: "All requests with original shift, extension and status" },
      schedules: { label: "Crew Schedule", icon: "calendar", fn: () => mgrSchedules(), title: "Crew Schedule", sub: "Read-only view of published employee schedules" },
      history: { label: "Approval History", icon: "shield", fn: () => mgrHistory(), title: "Approval History", sub: "Signed approval records" },
      notes: { label: "Notifications", icon: "bell", fn: () => notesPage(), title: "Notifications", sub: "Overtime requests and announcements" },
      settings: { label: "Settings", icon: "settings", fn: () => mgrSettings(), title: "Settings", sub: "Time format, password and account security" }
    }
  },
  admin: {
    default: "dashboard",
    items: {
      dashboard: { label: "Dashboard", icon: "dashboard", fn: () => admDashboard(), title: "Administrator Dashboard", sub: "System overview and schedule activity" },
      upload: { label: "Schedule Upload", icon: "upload", fn: () => admUpload(), title: "Schedule Upload", sub: "Upload one complete printed schedule for all employees" },
      ocr: { label: "OCR Recognition", icon: "file", fn: () => admOcr(), title: "OCR Recognition", sub: "Check extracted names, matches and shift cells before publishing" },
      schedules: { label: "Schedule Management", icon: "calendar", fn: () => admSchedules(), title: "Schedule Management", sub: "Publications, uploads and change history" },
      employees: { label: "Employee Management", icon: "users", fn: () => admEmployees(), title: "Employee Management", sub: "Create, edit, deactivate and reset employee accounts" },
      overtime: { label: "Overtime Management", icon: "send", fn: () => admOvertime(), title: "Overtime Management", sub: "All overtime requests and approval records" },
      salary: { label: "Salary Monitoring", icon: "wallet", fn: () => admSalary(), title: "Salary Monitoring", sub: "Cutoff estimates and hourly rate settings" },
      reports: { label: "Reports", icon: "chart", fn: () => admReports(), title: "Reports & Analytics", sub: "Download real records as CSV, Excel or PDF" },
      logs: { label: "Activity Logs", icon: "list", fn: () => admLogs(), title: "Activity Logs", sub: "Audit trail of important actions" },
      settings: { label: "System Settings", icon: "settings", fn: () => admSettings(), title: "System Settings", sub: "Workspace, announcements, OCR status and security" }
    }
  }
};
const ROLE_LABEL = { employee: "Employee", manager: "MIC (Manager in Charge)", admin: "Administrator" };

function setTitle(title, sub = "") {
  const t = $("#pageTitle"), s = $("#pageSub");
  if (t) t.textContent = title || "";
  if (s) s.textContent = sub || "";
}
function updateUnreadDot() {
  const dot = $("#unreadDot");
  if (dot) dot.hidden = !(me && me.unread > 0);
}
async function refreshUnread() {
  if (!me || me.mustChange) return;
  try { const m = await call("me"); me.unread = m.unread; updateUnreadDot(); } catch (e) { /* handled in call */ }
}
function refreshShellUser() {
  if (!me) return;
  const name = $("#chipName"); if (name) name.textContent = me.name;
  const av = $("#chipAvatar"); if (av) av.textContent = initialsOf(me.name);
  document.title = `${brandOrg(appInfo.org_name)} · ${ROLE_LABEL[me.role] || ""}`;
}

/* Mobile navigation drawer: open/close, scroll lock and Escape key. */
function setMenuOpen(open) {
  const sidebar = $("#sidebar"), scrim = $("#scrim");
  if (!sidebar) return;
  sidebar.classList.toggle("open", open);
  if (scrim) scrim.classList.toggle("show", open);
  document.body.classList.toggle("menu-open", open);
  const btn = $("#menuBtn");
  if (btn) btn.setAttribute("aria-expanded", open ? "true" : "false");
}
document.addEventListener("keydown", e => {
  if (e.key !== "Escape") return;
  const sidebar = $("#sidebar");
  if (sidebar && sidebar.classList.contains("open")) setMenuOpen(false);
});

async function doLogout() {
  try { await call("logout", {}); } catch (e) { /* session may already be gone */ }
  me = null;
  authNotice = null;
  if (location.hash) history.replaceState(null, "", location.pathname);
  loginScreen();
}

/* ---------- Sign-in screen ---------- */
let authNotice = null;

function authFeaturesHtml() {
  const points = [
    ["upload", "Smart Schedule Recognition", "Upload and organize employee work schedules."],
    ["clock", "Duty Hours Tracking", "Monitor actual working hours based on assigned shifts."],
    ["wallet", "Salary & Overtime Monitoring", "Keep track of estimated earnings and approved overtime."],
    ["calendar", "Crew Schedule Management", "Access organized work schedules and attendance information."]
  ];
  return `<ul class="auth-points">${points.map(([icon, title, text]) =>
    `<li><span class="auth-point-icon">${ic(icon)}</span><div><b>${title}</b><span>${text}</span></div></li>`).join("")}</ul>`;
}
function authBrandHtml(heading, copy, foot) {
  return `<section class="auth-brand">
      <div class="auth-deco" aria-hidden="true"></div>
      <div class="brand auth-logo">${logoMark()}${wordmarkHtml()}</div>
      <div class="auth-copy">
        <span class="auth-tagline">Your Work Schedule, Hours, and Earnings in One Place.</span>
        <h1>${heading}</h1>
        <p>${copy}</p>
      </div>
      ${authFeaturesHtml()}
      <p class="auth-foot">${foot || "McShift · Employee Schedule &amp; Workforce Management System"}</p>
    </section>`;
}

function loginScreen() {
  document.title = "Sign In · McShift";
  $("#modal-root").innerHTML = "";
  const notice = authNotice;
  authNotice = null;
  const flash = notice
    ? `<div class="${notice.kind === "error" ? "form-error" : notice.kind === "info" ? "info-box" : "success-box"}" role="status">${ic(notice.kind === "error" ? "alert" : notice.kind === "info" ? "info" : "check")}<div>${esc(notice.text)}</div></div>`
    : "";
  $("#app").innerHTML = `
    <div class="auth">
      ${authBrandHtml("Manage Your Work.<br>Track Your Progress.", "An organized workspace for managing employee schedules, tracking working hours, monitoring earnings, and handling overtime activities.")}
      <section class="auth-panel">
        <div class="auth-card">
          <div class="auth-mobile auth-mobile-logo">${logoMark()}${wordmarkHtml()}</div>
          <div class="auth-card-head">
            <span class="eyebrow">Welcome back</span>
            <h2>Sign In</h2>
            <p class="muted">Sign in to your McShift workspace.</p>
          </div>
          <div id="authFlash">${flash}</div>
          <form id="loginForm" novalidate>
            <div class="field"><label for="lu">Username</label><input id="lu" name="username" autocomplete="username" required autocapitalize="none" spellcheck="false" placeholder="Enter your username"></div>
            <div class="field"><div class="label-row"><label for="lp">Password</label><a class="auth-link" href="#/forgot">Forgot Password?</a></div><input id="lp" name="password" type="password" autocomplete="current-password" required placeholder="Enter your password"></div>
            <div class="form-error" id="loginErr" hidden></div>
            <button class="btn primary lg block" id="loginBtn" type="submit">Sign In</button>
          </form>
          <p class="auth-switch">New to McShift? <a href="#/register">Create an account</a></p>
        </div>
        <p class="auth-legal">McShift · Employee Schedule &amp; Workforce Management System</p>
      </section>
    </div>`;
  if (notice && notice.username) $("#lu").value = notice.username;
  const form = $("#loginForm"), err = $("#loginErr"), btn = $("#loginBtn");
  form.onsubmit = async e => {
    e.preventDefault();
    err.hidden = true;
    const username = $("#lu").value.trim(), password = $("#lp").value;
    if (!username || !password) { err.textContent = "Enter your username and password."; err.hidden = false; return; }
    btn.disabled = true;
    btn.textContent = "Signing in…";
    try {
      await call("login", { username, password });
      history.replaceState(null, "", location.pathname);
      await start();
    } catch (ex) {
      err.textContent = ex.message;
      err.hidden = false;
      btn.disabled = false;
      btn.textContent = "Sign In";
    }
  };
}

/* ---------- Shared auth helpers (registration and password reset screens) ---------- */
function authShellHtml({ docTitle, heading, copy, title, sub, card, foot }) {
  document.title = docTitle + " · McShift";
  $("#modal-root").innerHTML = "";
  $("#app").innerHTML = `
    <div class="auth">
      ${authBrandHtml(heading, copy, foot)}
      <section class="auth-panel">
        <div class="auth-card">
          <div class="auth-mobile auth-mobile-logo">${logoMark()}${wordmarkHtml()}</div>
          <div class="auth-card-head">
            <h2>${title}</h2>
            ${sub ? `<p class="muted">${sub}</p>` : ""}
          </div>
          ${card}
        </div>
        <p class="auth-legal">McShift · Employee Schedule &amp; Workforce Management System</p>
      </section>
    </div>`;
}

function pwChecks(pw) {
  return {
    len: pw.length >= 10 && pw.length <= 128,
    lower: /[a-z]/.test(pw),
    upper: /[A-Z]/.test(pw),
    digit: /[0-9]/.test(pw)
  };
}
function pwMeter(pw) {
  const c = pwChecks(pw);
  let score = 0;
  if (pw) {
    if (c.len) score += 1;
    if (c.lower && c.upper) score += 1;
    if (c.digit) score += 1;
    if (c.len && (pw.length >= 14 || /[^A-Za-z0-9]/.test(pw))) score += 1;
  }
  const valid = c.len && c.lower && c.upper && c.digit;
  const labels = ["Very weak", "Weak", "Fair", "Good", "Strong"];
  return { c, valid, score: Math.min(4, score), label: pw ? labels[Math.min(4, score)] : "" };
}
function pwError(pw) {
  const m = pwMeter(pw);
  if (!m.c.len) return "The password must be 10–128 characters long.";
  if (!m.c.lower || !m.c.upper || !m.c.digit) return "The password needs an uppercase letter, a lowercase letter and a number.";
  return "";
}
function pwFieldHtml(id, label, autocomplete, extra = "") {
  return `<div class="field"><label for="${id}">${label}</label>
    <div class="pw-wrap"><input id="${id}" type="password" autocomplete="${autocomplete}" required maxlength="128" autocapitalize="none" spellcheck="false">
    <button type="button" class="pw-eye" data-eye="${id}" aria-label="Show password" aria-pressed="false">${ic("eye")}</button></div>
    ${extra}</div>`;
}
function pwUiHtml(prefix) {
  return `<div class="pw-strength" data-pw-meter="${prefix}" aria-live="polite">
      <div class="pw-bars"><i></i><i></i><i></i><i></i></div>
      <span class="pw-strength-text">Use 10+ characters with uppercase, lowercase and a number.</span>
    </div>
    <ul class="pw-rules" data-pw-rules="${prefix}">
      <li data-rule="len">At least 10 characters</li>
      <li data-rule="lower">One lowercase letter</li>
      <li data-rule="upper">One uppercase letter</li>
      <li data-rule="digit">One number</li>
    </ul>`;
}
function updatePwUi(prefix, pw) {
  const m = pwMeter(pw);
  const meter = $(`[data-pw-meter="${prefix}"]`);
  if (meter) {
    meter.querySelector(".pw-bars").className = "pw-bars" + (m.score ? " s" + m.score : "");
    meter.querySelector(".pw-strength-text").textContent = pw
      ? "Password strength: " + m.label + (m.valid ? "" : " (not complete yet)")
      : "Use 10+ characters with uppercase, lowercase and a number.";
  }
  const rules = $(`[data-pw-rules="${prefix}"]`);
  if (rules) $$("li", rules).forEach(li => li.classList.toggle("ok", !!m.c[li.dataset.rule]));
}
function bindPwUi(prefix, inputId) {
  const input = $("#" + inputId);
  if (!input) return;
  input.addEventListener("input", () => updatePwUi(prefix, input.value));
  updatePwUi(prefix, input.value);
}
function bindPwToggles(root = document) {
  $$(".pw-eye", root).forEach(btn => {
    const input = $("#" + btn.dataset.eye, root);
    if (!input) return;
    btn.onclick = () => {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.innerHTML = ic(show ? "eyeOff" : "eye");
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
      btn.setAttribute("aria-pressed", show ? "true" : "false");
      input.focus();
    };
  });
}

/* ---------- Create account (self-registration, default role: employee) ---------- */
function registerScreen() {
  authShellHtml({
    docTitle: "Create an account",
    heading: "Join your crew on McShift.",
    copy: "Create your employee account to see your own work schedule, approved overtime and earnings estimates. Manager and administrator roles are assigned only by an administrator.",
    title: "Create Account",
    sub: "New accounts are employee accounts. Use your real name as printed on the schedule.",
    card: `<form id="regForm" novalidate>
        <div class="field"><label for="rgName">Full name <span class="req">*</span></label><input id="rgName" name="name" autocomplete="name" required maxlength="80" placeholder="Example: Ana Demo"></div>
        <div class="field"><label for="rgUser">Username <span class="req">*</span></label><input id="rgUser" name="username" autocomplete="username" required minlength="3" maxlength="32" autocapitalize="none" spellcheck="false" placeholder="Example: ana.demo"><span class="hint">3–32 letters, digits, dot, dash or underscore. It must be unique.</span></div>
        <div class="field"><label for="rgEmail">Email address <span class="req">*</span></label><input id="rgEmail" name="email" type="email" autocomplete="email" required maxlength="254" autocapitalize="none" spellcheck="false" placeholder="name@example.com"><span class="hint">Used only for password recovery. It must be unique.</span></div>
        ${pwFieldHtml("rgPw", 'Password <span class="req">*</span>', "new-password", pwUiHtml("rg"))}
        ${pwFieldHtml("rgPw2", 'Confirm password <span class="req">*</span>', "new-password")}
        <div class="form-error" id="regErr" hidden></div>
        <button class="btn primary lg block" id="regBtn" type="submit">Create Account</button>
      </form>
      <p class="auth-switch">Already have an account? <a href="#/">Sign in</a></p>`
  });
  bindPwToggles();
  bindPwUi("rg", "rgPw");
  const form = $("#regForm"), err = $("#regErr"), btn = $("#regBtn");
  form.onsubmit = async e => {
    e.preventDefault();
    err.hidden = true;
    const fail = m => { err.textContent = m; err.hidden = false; };
    const name = $("#rgName").value.trim(), username = $("#rgUser").value.trim(), email = $("#rgEmail").value.trim();
    const pw = $("#rgPw").value, again = $("#rgPw2").value;
    if (!name || !username || !email || !pw || !again) return fail("Fill in all required fields.");
    if (name.length < 2) return fail("Enter your full name.");
    if (!/^[A-Za-z0-9._-]{3,32}$/.test(username)) return fail("Username must be 3–32 letters, digits, dot, dash or underscore.");
    if (!/^[^\s@]+@[^\s@]+\.[A-Za-z]{2,}$/.test(email)) return fail("Enter a valid email address.");
    const bad = pwError(pw);
    if (bad) return fail(bad);
    if (pw !== again) return fail("The two passwords do not match.");
    btn.disabled = true;
    btn.textContent = "Creating account…";
    try {
      const r = await call("register", { name, username, email, password: pw, confirm: again });
      authNotice = { kind: "success", text: r.message || "Your account was created. Sign in with your new username and password.", username: r.username || username };
      history.replaceState(null, "", location.pathname);
      loginScreen();
    } catch (ex) {
      fail(ex.message);
      btn.disabled = false;
      btn.textContent = "Create Account";
    }
  };
}

/* ---------- Forgot password (step 1: request the reset email) ---------- */
function forgotScreen() {
  authShellHtml({
    docTitle: "Forgot password",
    heading: "Forgot your password?",
    copy: "Enter the email address linked to your McShift account. We will send a secure link that lets you choose a new password.",
    title: "Forgot Password",
    sub: "Enter your account email address and we will send reset instructions.",
    card: `<div id="forgotBody">
        <form id="forgotForm" novalidate>
          <div class="field"><label for="fpEmail">Email address <span class="req">*</span></label><input id="fpEmail" name="email" type="email" autocomplete="email" required maxlength="254" autocapitalize="none" spellcheck="false" placeholder="name@example.com"></div>
          <div class="form-error" id="forgotErr" hidden></div>
          <button class="btn primary lg block" id="forgotBtn" type="submit">Send reset link</button>
        </form>
        <p class="auth-switch"><a href="#/">Back to sign in</a></p>
      </div>`
  });
  const form = $("#forgotForm"), err = $("#forgotErr"), btn = $("#forgotBtn");
  form.onsubmit = async e => {
    e.preventDefault();
    err.hidden = true;
    const email = $("#fpEmail").value.trim();
    if (!/^[^\s@]+@[^\s@]+\.[A-Za-z]{2,}$/.test(email)) { err.textContent = "Enter a valid email address."; err.hidden = false; return; }
    btn.disabled = true;
    btn.textContent = "Sending…";
    try {
      const r = await call("forgot", { email });
      const devNote = (r.devNote || "Email is not configured, so this reset link is shown here instead of being sent.")
        .replace(/^Development only:\s*/i, "");
      const dev = r.devResetUrl
        ? `<div class="auth-dev"><b>Development only.</b> ${esc(devNote)}<br><a href="${esc(r.devResetUrl)}">Open reset link</a></div>`
        : "";
      $("#forgotBody").innerHTML = `<div class="success-box" role="status">${ic("check")}<div>${esc(r.message || "If an account exists with that email address, password reset instructions will be sent.")}</div></div>
        ${dev}
        <p class="auth-switch"><a href="#/">Back to sign in</a></p>`;
    } catch (ex) {
      err.textContent = ex.message;
      err.hidden = false;
      btn.disabled = false;
      btn.textContent = "Send reset link";
    }
  };
}

/* ---------- Reset password (step 2: choose a new password from the email link) ---------- */
function resetScreen(token) {
  authShellHtml({
    docTitle: "Reset password",
    heading: "Choose a new password.",
    copy: "Your reset link is secure and works only once. Choose a strong password that you have not used before.",
    title: "Reset Password",
    sub: "Choose a new password for your McShift account.",
    card: `<div id="resetBody">${loadingBlock("Checking your reset link…")}</div>`
  });
  const body = $("#resetBody");
  const invalid = msg => {
    body.innerHTML = `<div class="form-error" role="alert">${esc(msg || "This reset link is invalid, expired or already used.")}</div>
      <p class="note">Request a new reset link to continue.</p>
      <div class="auth-links"><a href="#/forgot">Request a new reset link</a><a href="#/">Back to sign in</a></div>`;
  };
  if (!token) { invalid(); return; }
  fetch(`/api/reset/check?token=${encodeURIComponent(token)}`, { credentials: "same-origin" })
    .then(r => r.json().then(d => ({ ok: r.ok, d })))
    .then(res => {
      if (!res.ok || !res.d || !res.d.valid) return invalid();
      body.innerHTML = `<form id="resetForm" novalidate>
          ${pwFieldHtml("rsPw", 'New password <span class="req">*</span>', "new-password", pwUiHtml("rs"))}
          ${pwFieldHtml("rsPw2", 'Confirm new password <span class="req">*</span>', "new-password")}
          <div class="form-error" id="resetErr" hidden></div>
          <button class="btn primary lg block" id="resetBtn" type="submit">Reset password</button>
        </form>
        <p class="auth-switch"><a href="#/">Back to sign in</a></p>`;
      bindPwToggles(body);
      bindPwUi("rs", "rsPw");
      const form = $("#resetForm"), err = $("#resetErr"), btn = $("#resetBtn");
      form.onsubmit = async e => {
        e.preventDefault();
        err.hidden = true;
        const fail = m => { err.textContent = m; err.hidden = false; };
        const pw = $("#rsPw").value, again = $("#rsPw2").value;
        if (!pw || !again) return fail("Fill in both password fields.");
        const bad = pwError(pw);
        if (bad) return fail(bad);
        if (pw !== again) return fail("The two passwords do not match.");
        btn.disabled = true;
        btn.textContent = "Saving…";
        try {
          const r = await call("reset", { token, password: pw, confirm: again });
          authNotice = { kind: "success", text: r.message || "Your password was reset. Sign in with your new password.", username: r.username || "" };
          history.replaceState(null, "", location.pathname);
          loginScreen();
        } catch (ex) {
          fail(ex.message);
          btn.disabled = false;
          btn.textContent = "Reset password";
        }
      };
    })
    .catch(() => invalid("Cannot reach the McShift server. Check your connection and reload this page."));
}

/* ---------- Auth router (sign in, create account, forgot and reset) ---------- */
function parseAuthHash() {
  const raw = (location.hash || "").replace(/^#\/?/, "");
  const [path, qs = ""] = raw.split("?");
  return { path, token: new URLSearchParams(qs).get("token") || "" };
}
function authRoute() {
  if (me && !me.mustChange) return route();
  if (me && me.mustChange) return passwordScreen();
  const { path, token } = parseAuthHash();
  if (path === "register") return registerScreen();
  if (path === "forgot") return forgotScreen();
  if (path === "reset") return resetScreen(token);
  return loginScreen();
}

/* ---------- Forced password change (first sign-in or after a reset) ---------- */
function passwordScreen() {
  document.title = "Set a new password · McShift";
  $("#modal-root").innerHTML = "";
  $("#app").innerHTML = `
    <div class="auth">
      ${authBrandHtml("Choose a private password.", "Your account still uses a temporary password. Set your own password before you continue. Only you should know it.", "Signed in as @" + esc(me.username))}
      <section class="auth-panel">
        <div class="auth-card">
          <div class="auth-mobile auth-mobile-logo">${logoMark()}${wordmarkHtml()}</div>
          <div class="auth-card-head">
            <span class="eyebrow">Account security</span>
            <h2>Set a New Password</h2>
            <p class="muted">Hello ${esc(me.name)}. Enter the temporary password and choose a new one (10+ characters).</p>
          </div>
          <form id="chgForm" novalidate>
            <div class="field"><label for="cu">Temporary password</label><input id="cu" type="password" autocomplete="current-password" required></div>
            <div class="field"><label for="cn">New password (10+ characters)</label><input id="cn" type="password" autocomplete="new-password" minlength="10" required></div>
            <div class="field"><label for="cn2">Repeat new password</label><input id="cn2" type="password" autocomplete="new-password" minlength="10" required></div>
            <div class="form-error" id="chgErr" hidden></div>
            <button class="btn primary lg block" type="submit">Save password and continue</button>
            <button class="btn ghost block" type="button" id="chgOut">Sign out</button>
          </form>
        </div>
        <p class="auth-legal">McShift · Employee Schedule &amp; Workforce Management System</p>
      </section>
    </div>`;
  $("#chgOut").onclick = () => doLogout();
  $("#chgForm").onsubmit = async e => {
    e.preventDefault();
    const err = $("#chgErr");
    err.hidden = true;
    const fail = m => { err.textContent = m; err.hidden = false; };
    const oldPw = $("#cu").value, newPw = $("#cn").value, again = $("#cn2").value;
    if (newPw.length < 10) return fail("The new password needs at least 10 characters.");
    if (newPw !== again) return fail("The two new passwords do not match.");
    if (newPw === oldPw) return fail("Choose a password different from the temporary one.");
    try {
      await call("password", { old: oldPw, new: newPw });
      me.mustChange = 0;
      toast("Password saved. Welcome to McShift.", "success");
      await start();
    } catch (ex) { fail(ex.message); }
  };
}

/* ---------- Role shell ---------- */
function renderShell() {
  const conf = PAGES[me.role];
  const navHtml = Object.entries(conf.items).map(([key, item]) =>
    `<a href="#${key}" data-nav="${key}">${ic(item.icon)}<span>${esc(item.label)}</span></a>`).join("");
  $("#app").innerHTML = `
    <div class="shell">
      <aside class="sidebar" id="sidebar" aria-label="Main navigation">
        <div class="brand brand-sidebar">${logoMark()}${wordmarkHtml()}</div>
        <div class="nav-label">${esc(ROLE_LABEL[me.role] || "Menu")}</div>
        <nav class="nav" id="nav">${navHtml}</nav>
        <div class="sidebar-foot">
          <div class="eyebrow">Account</div>
          <div class="user-chip">
            <span class="avatar" id="chipAvatar">${esc(initialsOf(me.name))}</span>
            <div><b id="chipName">${esc(me.name)}</b><small>@${esc(me.username)}</small></div>
          </div>
          <button type="button" class="btn ghost-side sm block" id="logoutBtn">${ic("logout")} Sign out</button>
        </div>
      </aside>
      <div class="scrim" id="scrim"></div>
      <div class="main">
        <header class="topbar">
          <button type="button" class="icon-btn only-mobile" id="menuBtn" aria-label="Open menu" aria-controls="sidebar" aria-expanded="false">${ic("menu")}</button>
          <span class="topbar-logo only-mobile" aria-hidden="true">${logoMark()}</span>
          <div class="topbar-title"><h1 id="pageTitle">Dashboard</h1><p id="pageSub" class="muted small"></p></div>
          <div class="topbar-actions">
            <button type="button" class="chip" id="fmtBtn" title="Switch between 12-hour and 24-hour time">${ic("clock")}<span>${pref.h12 ? "12-hour" : "24-hour"}</span></button>
            <a class="icon-btn bell" href="#notes" aria-label="Notifications">${ic("bell")}<span class="dot" id="unreadDot" hidden></span></a>
          </div>
        </header>
        <main class="view" id="view"></main>
      </div>
    </div>`;
  const sidebar = $("#sidebar"), scrim = $("#scrim");
  $("#menuBtn").onclick = () => setMenuOpen(!sidebar.classList.contains("open"));
  scrim.onclick = () => setMenuOpen(false);
  $("#logoutBtn").onclick = () => doLogout();
  $("#fmtBtn").onclick = () => setTimeFormat(!pref.h12);
  updateUnreadDot();
  refreshShellUser();
}

/* ---------- Router ---------- */
function route() {
  if (!me) return loginScreen();
  if (me.mustChange) return passwordScreen();
  const conf = PAGES[me.role];
  const requested = (location.hash || "").replace(/^#\/?/, "").split("?")[0];
  const key = conf.items[requested] ? requested : conf.default;
  const item = conf.items[key];
  $$("#nav a").forEach(a => a.classList.toggle("active", a.dataset.nav === key));
  const sidebar = $("#sidebar"), scrim = $("#scrim");
  if (sidebar) sidebar.classList.remove("open");
  if (scrim) scrim.classList.remove("show");
  document.body.classList.remove("menu-open");
  const menuBtn = $("#menuBtn");
  if (menuBtn) menuBtn.setAttribute("aria-expanded", "false");
  setTitle(item.title, item.sub || "");
  item.fn();
  window.setTimeout(refreshUnread, 300);
}

/* ---------- Start ---------- */
async function start() {
  try {
    const r = await fetch("/api/me", { credentials: "same-origin" });
    if (!r.ok) { me = null; authRoute(); return; }
    me = await r.json();
  } catch (e) {
    $("#app").innerHTML = `<div class="boot-screen"><p>Cannot reach the McShift server. Start the server and reload this page.</p></div>`;
    return;
  }
  if (me.mustChange) { passwordScreen(); return; }
  try { const s = await call("settings"); Object.assign(appInfo, s); } catch (e) { /* defaults are fine */ }
  renderShell();
  route();
}

window.addEventListener("hashchange", () => {
  if (me && !me.mustChange) route();
  else if (!me) authRoute();
  else passwordScreen();
});
start();
