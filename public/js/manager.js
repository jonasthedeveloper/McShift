/* Manager / MIC pages: dashboard, approvals with signature pad, records, schedules and history. */
"use strict";

function mgrDashboard() {
  page("MIC Dashboard", "", async host => {
    const d = await call("dashboard");
    const pending = d.pending || [];
    const pendingHtml = pending.slice(0, 4).map(o => `<article class="req-card pending">
      <div class="req-head">
        <div><b>${esc(o.employee_name)} · ${esc(o.day)}</b><div class="muted tiny">Ref ${esc(o.ref || "#" + o.id)} · submitted ${stampText(o.created)}</div></div>
        ${badge("pending")}
      </div>
      <div class="req-meta">
        <span>${ic("clock")} Original ${fmtTime(o.start)} – ${fmtTime(o.old_end)}</span>
        <span>${ic("plus")} Extension ${fmtTime(o.ext_start || o.old_end)} – ${fmtTime(o.new_end)} (${hoursText(o.minutes)} h)</span>
      </div>
      <div class="req-reason"><b>Reason:</b> ${esc(o.reason)}</div>
      <div class="form-actions"><button type="button" class="btn primary sm" data-open="${o.id}">${ic("pen")} Review &amp; decide</button></div>
    </article>`).join("");

    const historyHtml = (d.recent_approvals || []).map(a => `<div class="list-item">
      <div class="list-icon ${a.decision === "approved" ? "green" : "red"}">${ic(a.decision === "approved" ? "check" : "x")}</div>
      <div class="list-body"><b>${esc(a.employee_name)} · ${esc(a.day)}</b><p>${esc(a.ref || "")} ${a.decision} by ${esc(a.manager_name)}</p></div>
      <span class="timeline-time">${stampText(a.created)}</span>
    </div>`).join("");

    host.innerHTML = `
      ${d.announcement ? `<div class="info-box">${ic("bell")}<div><b>Announcement</b><p>${esc(d.announcement)}</p></div></div>` : ""}
      <div class="stat-grid">
        ${statCard({ label: "Pending approvals", value: d.pending_count, sub: d.pending_count ? "Waiting for your decision" : "All caught up", icon: "pen", tone: d.pending_count ? "amber" : "gray" })}
        ${statCard({ label: "Approved requests", value: d.approved_count, sub: "Recorded with signature", icon: "check", tone: "green" })}
        ${statCard({ label: "Rejected requests", value: d.rejected_count, sub: "With remarks", icon: "x", tone: "red" })}
        ${statCard({ label: "Active employees", value: d.employees, sub: "Can submit requests", icon: "users", tone: "blue" })}
      </div>
      <div class="grid cols-2-1">
        <div class="card">
          <div class="card-head"><div><div class="card-title">Pending Overtime Requests</div><div class="card-sub">Review the original shift, requested extension and reason</div></div><a class="btn ghost sm" href="#approvals">All pending</a></div>
          <div class="card-body"><div class="req-list">${pendingHtml || emptyState("No pending approvals", "New overtime requests from employees will appear here.", "check")}</div></div>
        </div>
        <div class="grid">
          <div class="card">
            <div class="card-head"><div><div class="card-title">Recent Decisions</div></div><a class="btn ghost sm" href="#history">Full history</a></div>
            <div class="card-body"><div class="list">${historyHtml || `<p class="muted small">No decisions yet.</p>`}</div></div>
          </div>
          <div class="card">
            <div class="card-head"><div><div class="card-title">Quick Links</div></div></div>
            <div class="card-body grid">
              <a class="btn soft" href="#approvals">${ic("pen")} Review pending approvals</a>
              <a class="btn ghost" href="#schedules">${ic("calendar")} View crew schedule</a>
              <a class="btn ghost" href="#records">${ic("list")} Overtime records</a>
            </div>
          </div>
        </div>
      </div>`;

    $$("[data-open]", host).forEach(b => { b.onclick = () => openReviewModal(pending.find(o => o.id === Number(b.dataset.open))); });
  });
}

function mgrApprovals() {
  page("Pending Approvals", "", async host => {
    const list = (await call("overtime")).filter(o => o.status === "pending");
    host.innerHTML = list.length
      ? `<div class="info-box">${ic("shield")}<div>Only pending requests are shown. Approving needs your drawn signature and your password. Rejecting needs a reason. Both are saved in the approval history and the activity log.</div></div>
        <div class="req-list">${list.map(o => otCard(o, { showEmployee: true, actions: `<div class="form-actions"><button type="button" class="btn primary sm" data-open="${o.id}">${ic("pen")} Review &amp; decide</button></div>` })).join("")}</div>`
      : emptyState("No pending approvals", "New overtime requests from employees will appear here. Approved and rejected requests are in Overtime Records.", "check", `<a class="btn soft sm" href="#records">Open overtime records</a>`);
    $$("[data-open]", host).forEach(b => { b.onclick = () => openReviewModal(list.find(o => o.id === Number(b.dataset.open))); });
  });
}

/* ---------- Signature pad (mouse, touch and stylus through pointer events) ---------- */
function signaturePadHtml(id = "pad") {
  return `<div class="sig-wrap" id="sigWrap">
    <canvas class="sig-pad" id="${id}" width="640" height="190" aria-label="Signature pad. Draw your signature here."></canvas>
    <div class="sig-tools">
      <span class="sig-hint" id="sigHint">Draw your signature with a mouse, finger or stylus.</span>
      <button type="button" class="btn ghost sm" id="sigClear">${ic("refresh")} Clear signature</button>
    </div>
  </div>`;
}

function mountSignaturePad(canvas, wrap, hint) {
  const g = canvas.getContext("2d");
  let drawing = false, strokes = 0, last = null;
  /* Size the drawing surface to the visible pad so strokes and the saved PNG keep the same shape. */
  const fit = () => {
    const cw = canvas.clientWidth, ch = canvas.clientHeight;
    if (!cw || !ch) return false;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.round(cw * dpr), h = Math.round(ch * dpr);
    const changed = canvas.width !== w || canvas.height !== h;
    if (changed) { canvas.width = w; canvas.height = h; }
    g.lineWidth = 2.4 * dpr; g.lineCap = "round"; g.lineJoin = "round"; g.strokeStyle = "#242424";
    return changed;
  };
  fit();
  const onResize = () => {
    if (!canvas.isConnected) { window.removeEventListener("resize", onResize); return; }
    if (strokes > 0) return;
    if (fit()) paintHint();
  };
  window.addEventListener("resize", onResize);
  const point = e => {
    const r = canvas.getBoundingClientRect();
    return [(e.clientX - r.left) * (canvas.width / r.width), (e.clientY - r.top) * (canvas.height / r.height)];
  };
  const paintHint = () => {
    if (wrap) wrap.classList.toggle("signed", strokes > 0);
    if (hint) hint.textContent = strokes > 0 ? "Signature captured. Use Clear to draw again." : "Draw your signature with a mouse, finger or stylus.";
  };
  const down = e => {
    drawing = true; strokes++; last = point(e);
    try { canvas.setPointerCapture(e.pointerId); } catch (err) { /* not fatal */ }
    g.beginPath(); g.moveTo(last[0], last[1]); g.lineTo(last[0] + 0.1, last[1] + 0.1); g.stroke();
    paintHint(); e.preventDefault();
  };
  const move = e => {
    if (!drawing) return;
    const p = point(e);
    g.beginPath(); g.moveTo(last[0], last[1]); g.lineTo(p[0], p[1]); g.stroke();
    last = p; e.preventDefault();
  };
  const up = () => { drawing = false; };
  canvas.addEventListener("pointerdown", down);
  canvas.addEventListener("pointermove", move);
  canvas.addEventListener("pointerup", up);
  canvas.addEventListener("pointercancel", up);
  canvas.addEventListener("pointerleave", up);
  return {
    isSigned: () => strokes > 0,
    clear() { g.clearRect(0, 0, canvas.width, canvas.height); strokes = 0; paintHint(); },
    toDataURL: () => canvas.toDataURL("image/png")
  };
}

function openReviewModal(o) {
  if (!o) return;
  const extStart = o.ext_start || o.old_end;
  const modal = openModal({
    title: `Review overtime request ${o.ref || "#" + o.id}`, size: "lg",
    html: `
      <div class="grid cols-2">
        <div class="kv-box"><b>${esc(o.employee_name || o.name)}</b><span>${esc(o.day)} · submitted ${stampText(o.created)}</span></div>
        <div class="kv-box"><b>${hoursText(o.minutes)} additional hour(s)</b><span>Requested extension ${fmtTime(extStart)} – ${fmtTime(o.new_end)}</span></div>
      </div>
      <div class="kv">
        ${infoRow("Original shift", `${fmtTime(o.start)} – ${fmtTime(o.old_end)}`)}
        ${infoRow("Requested extension", `${fmtTime(extStart)} – ${fmtTime(o.new_end)}`)}
        ${infoRow("Total requested additional hours", hoursText(o.minutes) + " h")}
      </div>
      <div class="req-reason"><b>Reason:</b> ${esc(o.reason)}</div>
      <div class="field">
        <label for="revRemarks">Remarks <span class="hint">Required when rejecting</span></label>
        <textarea id="revRemarks" maxlength="300" placeholder="Add a note for the employee. A rejection reason is required."></textarea>
      </div>
      <div class="field">
        <label>Digital signature <span class="hint">Required to approve</span></label>
        ${signaturePadHtml("pad")}
      </div>
      <div class="field">
        <label for="revPw">Your password <span class="hint">Confirms your identity for approval</span></label>
        <input id="revPw" type="password" autocomplete="current-password" placeholder="Required to approve">
      </div>
      <div class="form-error" id="revErr" hidden></div>
      <p class="note">Your manager account, name, signature image, decision, remarks and the time are saved in the approval record. Approved overtime then appears in the employee's salary estimate.</p>
      <div class="modal-actions">
        <button type="button" class="btn ghost" id="revClose">Cancel</button>
        <button type="button" class="btn danger-soft" id="revReject">${ic("x")} Reject request</button>
        <button type="button" class="btn primary" id="revApprove">${ic("pen")} Sign &amp; approve</button>
      </div>`
  });
  const body = modal.body;
  const pad = mountSignaturePad($("#pad", body), $("#sigWrap", body), $("#sigHint", body));
  $("#sigClear", body).onclick = () => pad.clear();
  const err = $("#revErr", body);
  const fail = msg => { err.textContent = msg; err.hidden = false; };
  const busy = on => { ["revApprove", "revReject", "revClose"].forEach(id => { $("#" + id, body).disabled = on; }); };
  $("#revClose", body).onclick = () => modal.close();

  $("#revReject", body).onclick = async () => {
    err.hidden = true;
    const remarks = $("#revRemarks", body).value.trim();
    if (!remarks) return fail("Give a reason for rejecting the request.");
    busy(true);
    try {
      await call("decide", { id: o.id, approve: false, remarks });
      modal.close();
      toast(`Request ${o.ref || ""} rejected. The employee was notified.`.replace(/\s+/g, " "), "success");
      afterDecision();
    } catch (e) { busy(false); fail(e.message); }
  };

  $("#revApprove", body).onclick = async () => {
    err.hidden = true;
    const pw = $("#revPw", body).value;
    const remarks = $("#revRemarks", body).value.trim();
    if (!pad.isSigned()) return fail("Draw your signature in the signature pad before approving.");
    if (!pw) return fail("Enter your password to confirm this approval.");
    busy(true);
    try {
      await call("decide", { id: o.id, approve: true, remarks, password: pw, signature: pad.toDataURL() });
      modal.close();
      toast("Request approved and signed. The employee was notified.", "success");
      afterDecision();
    } catch (e) { busy(false); fail(e.message); }
  };
}

function afterDecision() {
  if (me.role === "manager" && location.hash === "#approvals") mgrApprovals();
  else route();
  refreshUnread();
}

/* ---------- Overtime details modal (shared with admin) ---------- */
function viewOvertimeModal(o) {
  if (!o) return;
  const extStart = o.ext_start || o.old_end;
  openModal({
    title: `Overtime request ${o.ref || "#" + o.id}`, size: "lg",
    html: `
      <div class="grid cols-2">
        <div class="kv-box"><b>${esc(o.employee_name || o.name)}</b><span>${esc(o.day)} · submitted ${stampText(o.created)}</span></div>
        <div class="kv-box"><b>${badge(o.status)}</b><span>${hoursText(o.minutes)} additional hour(s)</span></div>
      </div>
      <div class="kv">
        ${infoRow("Original shift", `${fmtTime(o.start)} – ${fmtTime(o.old_end)}`)}
        ${infoRow("Requested extension", `${fmtTime(extStart)} – ${fmtTime(o.new_end)}`)}
        ${infoRow("Reason", esc(o.reason))}
        ${o.status === "cancelled" ? infoRow("Cancelled at", stampText(o.decided)) : ""}
        ${o.manager_name || o.manager ? infoRow("Decided by", esc(o.manager_name || o.manager)) : ""}
        ${o.decided && o.status !== "cancelled" ? infoRow("Decided at", stampText(o.decided)) : ""}
        ${o.remarks ? infoRow(o.status === "rejected" ? "Rejection reason" : "Remarks", esc(o.remarks)) : ""}
      </div>
      ${o.signature ? `<div><div class="eyebrow">Digital signature</div><img class="sig-full" src="${esc(o.signature)}" alt="Manager's drawn signature"></div>` : `<p class="note">No signature is recorded for this request.</p>`}`
  });
}

/* ---------- Records ---------- */
function mgrRecords() {
  page("Overtime Records", "", async host => {
    const all = await call("overtime");
    let status = "all", q = "", pageIdx = 0;
    const per = 8;
    host.innerHTML = `
      <div class="toolbar">
        <div class="search">${ic("search")}<input type="search" id="recQ" placeholder="Search ref, employee, date or reason" aria-label="Search overtime records"></div>
        <select id="recStatus" aria-label="Filter by status">${["all", "pending", "approved", "rejected", "cancelled"].map(s => `<option value="${s}">${s[0].toUpperCase() + s.slice(1)}</option>`).join("")}</select>
      </div>
      <div id="recList"></div>`;
    const draw = () => {
      const f = all.filter(o => (status === "all" || o.status === status) && (!q || `${o.ref || ""} ${o.employee_name || o.name} ${o.day} ${o.reason}`.toLowerCase().includes(q)));
      const pages = Math.max(1, Math.ceil(f.length / per));
      if (pageIdx >= pages) pageIdx = pages - 1;
      const rows = f.slice(pageIdx * per, pageIdx * per + per).map(o => `<tr>
        <td class="nowrap">${esc(o.ref || "#" + o.id)}</td>
        <td><b>${esc(o.employee_name || o.name)}</b></td>
        <td class="nowrap">${esc(o.day)}</td>
        <td class="nowrap">${fmtTime(o.start)} – ${fmtTime(o.old_end)}</td>
        <td class="nowrap">${fmtTime(o.ext_start || o.old_end)} – ${fmtTime(o.new_end)}</td>
        <td class="nowrap">${hoursText(o.minutes)} h</td>
        <td>${badge(o.status)}</td>
        <td class="nowrap">${esc(o.manager_name || o.manager || "—")}</td>
        <td><div class="actions"><button type="button" class="btn ghost sm" data-view="${o.id}">${ic("eye")} Details</button></div></td>
      </tr>`).join("");
      $("#recList", host).innerHTML = `<div class="card">${tableHtml(["Ref", "Employee", "Date", "Original shift", "Requested extension", "Hours", "Status", "Decided by", ""], rows ? [rows] : [], "No overtime records match these filters.")}<div class="pager-wrap">${pagerHtml(pageIdx, pages)}</div></div>`;
      bindPager($("#recList", host), pageIdx, pages, n => { pageIdx = n; draw(); });
      $$("[data-view]", host).forEach(b => { b.onclick = () => viewOvertimeModal(all.find(o => o.id === Number(b.dataset.view))); });
    };
    $("#recQ", host).oninput = e => { q = e.target.value.trim().toLowerCase(); pageIdx = 0; draw(); };
    $("#recStatus", host).onchange = e => { status = e.target.value; pageIdx = 0; draw(); };
    draw();
  });
}

/* ---------- Employee schedules (read-only) ---------- */
function mgrSchedules() {
  page("Crew Schedule", "", async host => {
    const employees = (await call("employees")).filter(e => e.role === "employee" || e.role === undefined);
    if (!employees.length) {
      host.innerHTML = emptyState("No employees yet", "Ask an administrator to add employee accounts and publish a schedule.", "users");
      return;
    }
    const st = { view: "month", selected: todayISO(), week: startOfWeek(todayISO()), month: todayISO().slice(0, 7) };
    host.innerHTML = `<div class="toolbar">
        <label class="inline">Employee <select id="empPick" aria-label="Choose employee">${employees.map(e => `<option value="${e.id}">${esc(e.name)} (${esc(e.username)})${e.active === 0 ? " — inactive" : ""}</option>`).join("")}</select></label>
        <span class="muted small">Read-only view of published schedules. Employees see only their own schedule.</span>
      </div>
      <div id="schedHost" class="grid"></div>`;
    const load = async () => {
      const el = $("#schedHost", host);
      el.innerHTML = loadingBlock();
      try {
        const list = await call("shifts?user_id=" + encodeURIComponent($("#empPick", host).value));
        const shifts = Object.fromEntries(list.map(s => [s.day, s]));
        el.innerHTML = `<div class="info-box">${ic("eye")}<div>Showing the published schedule of <b>${esc(employees.find(e => String(e.id) === $("#empPick", host).value).name)}</b>. Daily, weekly and monthly views are available. Use the time button in the top bar to switch 12/24-hour display.</div></div>
          <div id="mgrGrid"></div>`;
        renderScheduler($("#mgrGrid", el), shifts, st);
      } catch (err) { el.innerHTML = errorBlock(err.message); }
    };
    $("#empPick", host).onchange = load;
    load();
  });
}

/* ---------- Approval history ---------- */
function mgrHistory() {
  page("Approval History", "", async host => {
    const all = await call("approvals");
    let q = "", pageIdx = 0;
    const per = 8;
    host.innerHTML = `
      <div class="toolbar">
        <div class="search">${ic("search")}<input type="search" id="hisQ" placeholder="Search ref, employee or manager" aria-label="Search approval history"></div>
        <span class="muted small">${all.length} signed decision record(s)</span>
      </div>
      <div id="hisList"></div>`;
    const draw = () => {
      const f = all.filter(a => !q || `${a.ref || ""} ${a.employee_name} ${a.manager_name} ${a.day} ${a.decision}`.toLowerCase().includes(q));
      const pages = Math.max(1, Math.ceil(f.length / per));
      if (pageIdx >= pages) pageIdx = pages - 1;
      const rows = f.slice(pageIdx * per, pageIdx * per + per).map(a => `<tr>
        <td class="nowrap">${esc(a.ref || "#" + a.id)}</td>
        <td><b>${esc(a.employee_name)}</b></td>
        <td class="nowrap">${esc(a.day)}</td>
        <td>${badge(a.decision)}</td>
        <td class="nowrap">${hoursText(a.ext_minutes)} h</td>
        <td>${esc(a.manager_name)}</td>
        <td class="nowrap">${stampText(a.created)}</td>
        <td><div class="actions"><button type="button" class="btn ghost sm" data-sig="${a.id}">${ic("pen")} Signature</button></div></td>
      </tr>`).join("");
      $("#hisList", host).innerHTML = `<div class="card">${tableHtml(["Ref", "Employee", "Date", "Decision", "Approved hours", "Manager", "Decided at", ""], rows ? [rows] : [], "No approval records yet.")}<div class="pager-wrap">${pagerHtml(pageIdx, pages)}</div></div>`;
      bindPager($("#hisList", host), pageIdx, pages, n => { pageIdx = n; draw(); });
      $$("[data-sig]", host).forEach(b => { b.onclick = () => openSignatureRecord(all.find(a => a.id === Number(b.dataset.sig))); });
    };
    $("#hisQ", host).oninput = e => { q = e.target.value.trim().toLowerCase(); pageIdx = 0; draw(); };
    draw();
  });
}

function openSignatureRecord(a) {
  if (!a) return;
  openModal({
    title: `Approval record ${a.ref || "#" + a.id}`, size: "",
    html: `
      <div class="kv">
        ${infoRow("Employee", esc(a.employee_name))}
        ${infoRow("Duty date", esc(a.day))}
        ${infoRow("Decision", badge(a.decision))}
        ${infoRow("Additional hours", hoursText(a.ext_minutes) + " h")}
        ${infoRow("Manager / MIC", esc(a.manager_name))}
        ${infoRow("Decided at", stampText(a.created))}
        ${a.remarks ? infoRow(a.decision === "rejected" ? "Rejection reason" : "Remarks", esc(a.remarks)) : ""}
        ${a.signature_sha ? infoRow("Signature fingerprint", `<span class="code-inline">${esc(a.signature_sha.slice(0, 24))}…</span>`) : ""}
      </div>
      ${a.signature ? `<div><div class="eyebrow">Drawn signature</div><img class="sig-full" src="${esc(a.signature)}" alt="Manager's drawn signature"></div>` : `<p class="note">No signature image is stored for this record.</p>`}
      <p class="note">The signature image is stored on the server with the manager's account ID, name, decision and timestamp in the approval record.</p>`
  });
}
