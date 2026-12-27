/* Administrator pages: overtime monitoring, salary monitoring, reports, activity logs and system settings. */
"use strict";

function admOvertime() {
  page("Overtime Management", "", async host => {
    const all = await call("overtime");
    let q = "", status = "all", pageIdx = 0;
    const per = 8;
    host.innerHTML = `
      <div class="toolbar">
        <div class="search">${ic("search")}<input type="search" id="aotQ" placeholder="Search ref, employee, date or reason" aria-label="Search overtime requests"></div>
        <select id="aotStatus" aria-label="Filter by status">${["all", "pending", "approved", "rejected", "cancelled"].map(s => `<option value="${s}">${s[0].toUpperCase() + s.slice(1)}</option>`).join("")}</select>
        <span class="muted small">Only MIC (Manager in Charge) and manager accounts can approve or reject requests.</span>
      </div>
      <div id="aotList"></div>`;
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
        <td class="nowrap">${esc(o.manager_name || "—")}</td>
        <td><div class="actions"><button type="button" class="btn ghost sm" data-view="${o.id}">${ic("eye")} Details</button></div></td>
      </tr>`).join("");
      const box = $("#aotList", host);
      box.innerHTML = `<div class="card">${tableHtml(["Ref", "Employee", "Date", "Original shift", "Requested extension", "Hours", "Status", "Decided by", ""], rows ? [rows] : [], "No overtime requests match these filters.")}<div class="pager-wrap">${pagerHtml(pageIdx, pages)}</div></div>`;
      bindPager(box, pageIdx, pages, n => { pageIdx = n; draw(); });
      $$("[data-view]", box).forEach(b => { b.onclick = () => viewOvertimeModal(all.find(o => o.id === Number(b.dataset.view))); });
    };
    $("#aotQ", host).oninput = e => { q = e.target.value.trim().toLowerCase(); pageIdx = 0; draw(); };
    $("#aotStatus", host).onchange = e => { status = e.target.value; pageIdx = 0; draw(); };
    draw();
  });
}

function admSalary() {
  page("Salary Monitoring", "", async host => {
    const now = todayISO();
    let month = now.slice(0, 7);
    let half = Number(now.slice(8, 10)) <= 15 ? 1 : 2;

    host.innerHTML = `
      <div class="toolbar">
        <label class="inline">Month <input type="month" id="monMonth" value="${month}" aria-label="Month"></label>
        <label class="inline">Cutoff
          <select id="monHalf" aria-label="Cutoff">
            <option value="1" ${half === 1 ? "selected" : ""}>1st – 15th</option>
            <option value="2" ${half === 2 ? "selected" : ""}>16th – end of month</option>
          </select>
        </label>
        <button type="button" class="btn ghost sm" id="monCsv">${ic("download")} Export CSV</button>
        <span class="muted small">Estimates only. Not official payroll.</span>
      </div>
      <div id="monOut" class="grid"></div>
      <div class="grid cols-1-2">
        <div class="card">
          <div class="card-head"><div><div class="card-title">Hourly Rate Settings</div><div class="card-sub">Initial rate is ₱94.375 per hour. Set an overtime rate only when it is confirmed.</div></div></div>
          <div class="card-body">
            <form id="rateForm" class="form-stack">
              <div class="form-grid">
                <div class="field"><label for="rtEff">Effective from <span class="req">*</span></label><input id="rtEff" type="date" value="${now}" required></div>
                <div class="field"><label for="rtHourly">Hourly rate (₱) <span class="req">*</span></label><input id="rtHourly" type="number" step="0.001" min="0.001" max="9999" required value="94.375"></div>
                <div class="field span-2"><label for="rtOt">Overtime hourly rate (₱) <span class="hint">Optional. Leave empty if no overtime rate is confirmed.</span></label><input id="rtOt" type="number" step="0.001" min="0.001" max="9999" placeholder="Not set"></div>
              </div>
              <div class="form-error" id="rtErr" hidden></div>
              <div class="form-actions"><button class="btn primary" type="submit">Save rate</button></div>
              <p class="note">Rates apply from their effective date and are kept in history. When no overtime rate is set, approved overtime hours are shown but not priced. Holiday pay, night differential, deductions and attendance are never invented or calculated.</p>
            </form>
          </div>
        </div>
        <div class="card">
          <div class="card-head"><div><div class="card-title">Rate History</div><div class="card-sub">Every change is recorded in the activity log.</div></div></div>
          <div class="card-body" id="rateHist"></div>
        </div>
      </div>`;

    const load = async () => {
      const out = $("#monOut", host);
      out.innerHTML = loadingBlock();
      try {
        const d = await call(`salary/monitor?month=${encodeURIComponent(month)}&half=${half}`);
        const rows = d.employees.map(e => {
          const s = e.salary;
          return `<tr>
            <td><b>${esc(e.name)}</b><div class="muted tiny">@${esc(e.username)}</div></td>
            <td class="nowrap">${s.scheduled_hours} h</td>
            <td class="nowrap">${money(s.scheduled_pay)}</td>
            <td class="nowrap">${s.approved_overtime_hours} h</td>
            <td class="nowrap">${s.has_overtime_rate ? money(s.overtime_pay) : (s.approved_overtime_hours ? `<span class="muted">Not priced</span>` : money(0))}</td>
            <td class="nowrap">${s.unpriced ? s.unpriced + " h" : "—"}</td>
            <td class="nowrap">${s.pending_overtime_hours ? s.pending_overtime_hours + " h" : "—"}</td>
            <td class="right nowrap"><b>${money(s.total)}</b></td>
          </tr>`;
        }).join("");
        out.innerHTML = `<div class="card">
          <div class="card-head"><div>
            <div class="card-title">Cutoff Salary Estimates · ${esc(monthLabel(d.month))} · ${d.half === 1 ? "1st cutoff (1st–15th)" : "2nd cutoff (16th–end of month)"}</div>
            <div class="card-sub">${d.from} to ${d.to} · active employees · estimates only, not official payroll</div>
          </div></div>
          <div class="card-body">
            ${tableHtml(["Employee", "Scheduled hours", "Scheduled pay", "Approved OT", "OT pay", "Unpriced OT", "Pending OT (not counted)", "Total estimate"], rows ? [rows] : [], "No active employees.")}
            <div class="breakdown"><div class="brow total"><span>All employees (${d.employees.length})</span><b>${d.totals.scheduled_hours} h scheduled · ${d.totals.approved_overtime_hours} h approved OT · ${money(d.totals.total)}</b></div></div>
          </div>
        </div>`;
        const hist = $("#rateHist", host);
        hist.innerHTML = tableHtml(["Effective", "Hourly", "Overtime", "Set by"], d.rates.map(r => `<tr>
          <td class="nowrap">${esc(r.effective)}</td><td>${rateMoney(r.hourly)}</td>
          <td>${r.overtime ? rateMoney(r.overtime) : `<span class="muted">Not set</span>`}</td><td>${esc(r.set_by_name || "—")}</td>
        </tr>`), "No rates configured.");
        if (d.rates[0]) {
          $("#rtHourly", host).value = d.rates[0].hourly;
          $("#rtOt", host).value = d.rates[0].overtime || "";
        }
      } catch (e) { out.innerHTML = errorBlock(e.message); }
    };

    $("#monMonth", host).onchange = e => { month = e.target.value || month; load(); };
    $("#monHalf", host).onchange = e => { half = Number(e.target.value); load(); };
    $("#monCsv", host).onclick = () => downloadUrl(`/api/report?type=salary&format=csv&month=${encodeURIComponent(month)}&half=${encodeURIComponent(half)}`, "mcshift-salary.csv");
    $("#rateForm", host).onsubmit = async e => {
      e.preventDefault();
      const err = $("#rtErr", host);
      err.hidden = true;
      try {
        await call("rate", { effective: $("#rtEff", host).value, hourly: $("#rtHourly", host).value, overtime: $("#rtOt", host).value.trim() });
        toast("Pay rates saved.", "success");
        load();
      } catch (ex) { err.textContent = ex.message; err.hidden = false; }
    };
    load();
  });
}

function admReports() {
  page("Reports & Analytics", "", async host => {
    const now = todayISO();
    const month = now.slice(0, 7);
    const half = Number(now.slice(8, 10)) <= 15 ? 1 : 2;
    const reports = [
      ["schedules", "Crew schedules", "Every published shift and rest day with employee name, date, times, status and revision.", "calendar"],
      ["overtime", "Overtime requests", "All requests with original shift, requested extension, hours, reason and status.", "send"],
      ["approved_overtime", "Approved overtime records", "Approved requests only, with the deciding manager, remarks and approval record.", "check"],
      ["salary", "Cutoff salary estimates", "Per-employee estimates for one cutoff: scheduled hours, approved overtime and total. Estimates only, not payroll.", "wallet"],
      ["publications", "Schedule publication history", "Every published upload with the publisher, employee count and updated entries.", "file"],
      ["activity", "Activity log", "System audit trail: uploads, corrections, publishing, approvals, rates and account changes.", "list"]
    ];
    host.innerHTML = `
      <div class="info-box">${ic("download")}<div>Reports are built from live database records. CSV and Excel files open in spreadsheet apps. PDF files are ready to print. Every export contains real data.</div></div>
      <div class="toolbar">
        <label class="inline">Cutoff month for salary estimates <input type="month" id="repMonth" value="${month}"></label>
        <label class="inline">Cutoff
          <select id="repHalf">
            <option value="1" ${half === 1 ? "selected" : ""}>1st – 15th</option>
            <option value="2" ${half === 2 ? "selected" : ""}>16th – end of month</option>
          </select>
        </label>
      </div>
      <div class="report-grid">${reports.map(([type, title, desc, icon]) => `<div class="card report-card">
        <div class="list-icon">${ic(icon)}</div>
        <div><b>${title}</b><p>${desc}</p></div>
        <div class="report-actions">
          <button type="button" class="btn ghost sm" data-rep="${type}" data-fmt="csv">${ic("download")} CSV</button>
          <button type="button" class="btn ghost sm" data-rep="${type}" data-fmt="xlsx">${ic("download")} Excel</button>
          <button type="button" class="btn ghost sm" data-rep="${type}" data-fmt="pdf">${ic("download")} PDF</button>
        </div>
      </div>`).join("")}</div>`;
    $$("[data-rep]", host).forEach(b => {
      b.onclick = () => {
        const type = b.dataset.rep, fmt = b.dataset.fmt;
        let url = `/api/report?type=${encodeURIComponent(type)}&format=${encodeURIComponent(fmt)}`;
        if (type === "salary") url += `&month=${encodeURIComponent($("#repMonth", host).value)}&half=${encodeURIComponent($("#repHalf", host).value)}`;
        downloadUrl(url, `mcshift-${type}.${fmt}`);
      };
    });
  });
}

function admLogs() {
  page("Activity Logs", "", async host => {
    const all = await call("logs?limit=500");
    let q = "", pageIdx = 0;
    const per = 15;
    host.innerHTML = `
      <div class="toolbar">
        <div class="search">${ic("search")}<input type="search" id="logQ" placeholder="Search user, action or details" aria-label="Search activity log"></div>
        <span class="muted small">${all.length} recent record(s) · employees cannot view or change this log</span>
      </div>
      <div id="logList"></div>`;
    const draw = () => {
      const f = all.filter(l => !q || `${l.username} ${l.name} ${l.action} ${l.details || ""}`.toLowerCase().includes(q));
      const pages = Math.max(1, Math.ceil(f.length / per));
      if (pageIdx >= pages) pageIdx = pages - 1;
      const rows = f.slice(pageIdx * per, pageIdx * per + per).map(l => `<tr>
        <td class="nowrap">${stampText(l.created)}</td>
        <td><b>${esc(l.name)}</b><div class="muted tiny">@${esc(l.username)}</div></td>
        <td class="nowrap">${esc(l.action)}</td>
        <td class="wrap">${esc(l.details || "—")}</td>
      </tr>`).join("");
      const box = $("#logList", host);
      box.innerHTML = `<div class="card">${tableHtml(["Time", "User", "Action", "Details"], rows ? [rows] : [], "No activity matches this search.")}<div class="pager-wrap">${pagerHtml(pageIdx, pages)}</div></div>`;
      bindPager(box, pageIdx, pages, n => { pageIdx = n; draw(); });
    };
    $("#logQ", host).oninput = e => { q = e.target.value.trim().toLowerCase(); pageIdx = 0; draw(); };
    draw();
  });
}

function admSettings() {
  page("System Settings", "", async host => {
    const s = await call("settings");
    Object.assign(appInfo, s);
    let stationData = { source: "", stations: [] };
    try { stationData = await call("stations"); } catch (e) { /* dictionary list stays empty */ }
    const stationRows = (stationData.stations || []).map(st => `<tr>
      <td class="nowrap"><span class="code-inline">${esc(st.code)}</span></td>
      <td>${esc(st.name || "—")}</td>
      <td class="muted small">${esc(st.area || "")}</td>
    </tr>`).join("");
    const extra = `
      <div class="grid cols-2">
        <div class="card">
          <div class="card-head"><div><div class="card-title">Workspace</div><div class="card-sub">Shown in the app and in exported reports.</div></div></div>
          <div class="card-body">
            <form id="orgForm" class="form-stack">
              <div class="field"><label for="orgName">Workspace name</label><input id="orgName" maxlength="60" value="${esc(brandOrg(s.org_name))}" required></div>
              <div class="field"><label for="orgRem">Upcoming duty reminder lead time (hours)</label><input id="orgRem" type="number" min="1" max="168" value="${esc(s.reminder_hours)}" required><span class="hint">Employees get an in-app reminder before a published duty. Checked when they open their dashboard. One reminder per duty.</span></div>
              <div class="form-actions"><button class="btn primary" type="submit">Save organization settings</button></div>
            </form>
          </div>
        </div>
        <div class="card">
          <div class="card-head"><div><div class="card-title">Announcement</div><div class="card-sub">Shown to every employee and manager. A new announcement sends an in-app notification once.</div></div></div>
          <div class="card-body">
            <form id="annForm" class="form-stack">
              <div class="field"><label for="annText">Announcement text <span class="hint">${s.announcement_at ? "Last sent " + esc(s.announcement_at) : "None sent yet"}</span></label><textarea id="annText" maxlength="500" placeholder="Example: The second cutoff schedule will follow the new template.">${esc(s.announcement)}</textarea></div>
              <div class="form-actions"><button class="btn primary" type="submit">Save announcement</button><button class="btn ghost" type="button" id="annClear">Clear announcement</button></div>
              <p class="note">This sends an in-app notification only. Email and SMS are optional server integrations and stay off unless configured.</p>
            </form>
          </div>
        </div>
      </div>
      <div class="card card-pad grid">
        <div class="sched-toolbar">
          <div><div class="card-title">OCR Configuration</div><div class="card-sub">Server-side environment. Keys are never stored in the browser or in source code.</div></div>
          ${s.ocr_configured ? badge("green", "Configured") : badge("amber", "Not configured")}
        </div>
        <div class="kv">
          ${infoRow("Photo and PDF reading", s.ocr_configured ? "Key is set · model " + esc(s.ocr_model) : "Set GEMINI_API_KEY in the server .env file or host environment and restart")}
          ${infoRow("CSV and XLSX", "Always available — no key needed")}
          ${infoRow("Optional integrations", "Pillow (image shrinking), SMTP (email) and Twilio (SMS) are optional and off unless configured")}
        </div>
        ${!s.ocr_configured ? `<div class="warn-box">${ic("alert")}<div>Uploads of PDF, JPG, JPEG, PNG and WebP stop with a clear error until the key is set. The server must be restarted after changing environment variables.</div></div>` : (s.ocr_key_state === "unusual" ? `<div class="warn-box">${ic("alert")}<div>The saved key does not look like a Google AI Studio key. Gemini keys usually start with <span class="code-inline">AIza</span> or <span class="code-inline">AQ.</span>. Use Test AI connection to check it.</div></div>` : "")}
        <div class="form-actions"><button type="button" class="btn soft sm" id="ocrTestBtn">${ic("refresh")} Test AI connection</button></div><div id="ocrTestResult"></div>
      </div>
      <div class="card card-pad grid">
        <div><div class="card-title">Station Dictionary</div><div class="card-sub">Source: ${esc(stationData.source || "People Scheduler Stations Guide - Combined")}. Used to translate station codes on AI schedule scans. Printed codes are never corrected automatically; a code not in this list is shown as UNKNOWN STATION and flagged for review.</div></div>
        <div class="table-wrap" style="max-height:280px;overflow:auto"><table class="review-table" style="min-width:0">
          <thead><tr><th>Code</th><th>Station name</th><th>Area</th></tr></thead>
          <tbody>${stationRows || `<tr><td colspan="3" class="muted">No stations in the dictionary.</td></tr>`}</tbody>
        </table></div>
        <form id="stationForm" class="form-stack">
          <div class="field"><label for="stCode">Station code</label><input id="stCode" maxlength="20" placeholder="Example: GRINI" required></div>
          <div class="field"><label for="stName">Station name</label><input id="stName" maxlength="80" placeholder="Example: Grill Initiator" required></div>
          <div class="field"><label for="stArea">Area <span class="hint">Optional</span></label><input id="stArea" maxlength="80" placeholder="Example: Production Area / Grill Breakfast"></div>
          <div class="form-actions"><button class="btn primary" type="submit">Add or update station</button></div>
        </form>
      </div>`;

    settingsPage("System Settings", extra, h => {
      const ocrBtn = $("#ocrTestBtn", h), ocrOut = $("#ocrTestResult", h);
      if (ocrBtn && ocrOut) ocrBtn.onclick = async () => {
        ocrBtn.disabled = true;
        ocrOut.innerHTML = `<div class="info-box">${ic("refresh", "spin")}<div>Contacting the Gemini API to check the key and model…</div></div>`;
        try {
          const r = await call("ocr/test", {});
          ocrOut.innerHTML = `<div class="success-box">${ic("check")}<div><b>AI connection works.</b><p>${esc(r.message || "The Gemini API accepted the key.")}</p><p>Model: <span class="code-inline">${esc(r.model || s.ocr_model)}</span></p></div></div>`;
        } catch (ex) {
          ocrOut.innerHTML = errorBlock(ex.message);
        } finally {
          ocrBtn.disabled = false;
        }
      };
      const stForm = $("#stationForm", h);
      if (stForm) stForm.onsubmit = async e => {
        e.preventDefault();
        try {
          await call("stations", { code: $("#stCode", h).value.trim(), name: $("#stName", h).value.trim(), area: $("#stArea", h).value.trim() });
          toast("Station dictionary updated.", "success");
          admSettings();
        } catch (ex) { toast(ex.message, "error"); }
      };
      const orgForm = $("#orgForm", h);
      if (orgForm) orgForm.onsubmit = async e => {
        e.preventDefault();
        try {
          const r = await call("settings", { org_name: $("#orgName", h).value.trim(), reminder_hours: Number($("#orgRem", h).value) });
          Object.assign(appInfo, r.settings);
          toast("Workspace settings saved.", "success");
          refreshShellUser();
        } catch (ex) { toast(ex.message, "error"); }
      };
      const annForm = $("#annForm", h);
      if (annForm) annForm.onsubmit = async e => {
        e.preventDefault();
        try {
          const r = await call("settings", { announcement: $("#annText", h).value.trim() });
          Object.assign(appInfo, r.settings);
          toast(r.settings.announcement ? "Announcement saved and sent to employees and managers." : "Announcement cleared.", "success");
          if (r.settings.announcement) admSettings();
        } catch (ex) { toast(ex.message, "error"); }
      };
      const annClear = $("#annClear", h);
      if (annClear) annClear.onclick = async () => {
        const ok = await confirmDialog({ title: "Clear the announcement?", message: "The announcement will be removed from dashboards. Notifications already sent stay in notification history.", confirmLabel: "Clear announcement" });
        if (!ok) return;
        try {
          const r = await call("settings", { announcement: "" });
          Object.assign(appInfo, r.settings);
          toast("Announcement cleared.", "success");
          admSettings();
        } catch (ex) { toast(ex.message, "error"); }
      };
    });
  });
}
