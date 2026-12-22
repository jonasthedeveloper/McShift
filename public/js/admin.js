/* Administrator pages: dashboard, upload, OCR review, schedule management and accounts. */
"use strict";

const adminState = { draft: null, schedTab: "publications" };

function admDashboard() {
  page("Administrator Dashboard", "", async host => {
    const d = await call("dashboard");
    host.innerHTML = `
      ${!d.ocr_configured ? `<div class="warn-box">${ic("alert")}<div><b>OCR for photos and PDFs is not configured.</b><p>CSV and XLSX uploads work now. To read PDF, JPG, JPEG and PNG schedules, set <span class="code-inline">ANTHROPIC_API_KEY</span> on the server and restart it. System Settings shows the current status.</p></div></div>` : ""}
      <div class="stat-grid">
        ${statCard({ label: "Registered employees", value: d.employees_total, sub: `${d.employees_active} active · ${d.managers} manager(s)`, icon: "users", tone: "blue" })}
        ${statCard({ label: "Published schedules", value: d.published_schedules, sub: "Publication records", icon: "calendar", tone: "green" })}
        ${statCard({ label: "Pending schedule reviews", value: d.pending_reviews, sub: d.pending_reviews ? "Waiting for OCR review" : "Nothing waiting", icon: "file", tone: d.pending_reviews ? "amber" : "gray" })}
        ${statCard({ label: "Pending overtime requests", value: d.pending_overtime, sub: `${d.approved_overtime} approved · ${d.rejected_overtime} rejected`, icon: "send", tone: d.pending_overtime ? "amber" : "gray" })}
      </div>

      <div class="grid cols-2-1">
        <div class="card">
          <div class="card-head"><div><div class="card-title">Schedules Waiting for Review</div><div class="card-sub">Uploaded documents that are not published yet</div></div><a class="btn primary sm" href="#upload">${ic("upload")} Upload schedule</a></div>
          <div class="card-body">
            ${d.pending_drafts.length ? `<div class="list">${d.pending_drafts.map(p => `<div class="list-item">
              <div class="list-icon amber">${ic("file")}</div>
              <div class="list-body"><b>${esc(p.filename)}</b><p>${p.rows} employee row(s) · uploaded ${stampText(p.created)}</p></div>
              <button type="button" class="btn primary sm" data-review="${p.id}">Review</button>
            </div>`).join("")}</div>` : emptyState("No schedules waiting", "Upload one complete printed schedule to start extraction and review.", "upload", `<a class="btn soft sm" href="#upload">Open Schedule Upload</a>`)}
          </div>
        </div>
        <div class="card">
          <div class="card-head"><div><div class="card-title">Recent System Activity</div></div><a class="btn ghost sm" href="#logs">All logs</a></div>
          <div class="card-body">
            <div class="timeline">${d.recent_logs.map(l => `<div class="timeline-item"><span class="timeline-dot"></span><div class="timeline-body"><b>${esc(l.action)}</b><p>${esc(l.name)}${l.details ? " · " + esc(l.details) : ""}</p></div><span class="timeline-time">${stampText(l.created)}</span></div>`).join("") || `<p class="muted small">No activity yet.</p>`}</div>
          </div>
        </div>
      </div>

      <div class="grid cols-4">
        <a class="card card-pad quick-link" href="#upload"><div class="list-icon">${ic("upload")}</div><div><b>Upload a schedule</b><p class="muted small">PDF, image, Excel or CSV</p></div></a>
        <a class="card card-pad quick-link" href="#employees"><div class="list-icon amber">${ic("users")}</div><div><b>Employee management</b><p class="muted small">Create, edit, reset</p></div></a>
        <a class="card card-pad quick-link" href="#salary"><div class="list-icon green">${ic("wallet")}</div><div><b>Salary monitoring</b><p class="muted small">Cutoff estimates and rates</p></div></a>
        <a class="card card-pad quick-link" href="#reports"><div class="list-icon gray">${ic("chart")}</div><div><b>Reports &amp; analytics</b><p class="muted small">CSV, Excel and PDF</p></div></a>
      </div>`;

    $$("[data-review]", host).forEach(b => {
      b.onclick = async () => {
        try { adminState.draft = await call("draft", { id: Number(b.dataset.review) }); location.hash = "#ocr"; }
        catch (e) { toast(e.message, "error"); }
      };
    });
  });
}

function admUpload() {
  page("Schedule Upload", "", async host => {
    let settings = appInfo;
    try { settings = await call("settings"); Object.assign(appInfo, settings); } catch (e) { /* keep defaults */ }
    const ocrNote = settings.ocr_configured
      ? `<div class="success-box">${ic("check")}<div><b>OCR is configured.</b><p>PDF, JPG, JPEG and PNG schedules are read by the document reading service (model: ${esc(settings.ocr_model)}). CSV and XLSX are read directly. Always check every extracted row before publishing.</p></div></div>`
      : `<div class="warn-box">${ic("alert")}<div><b>OCR credentials are missing.</b><p>CSV and XLSX uploads work. PDF, JPG, JPEG and PNG need <span class="code-inline">ANTHROPIC_API_KEY</span> on the server. Set it and restart the server. An upload of a photo or PDF stops with a clear error while the key is missing.</p></div></div>`;

    host.innerHTML = `
      ${ocrNote}
      <div class="grid cols-1-2">
        <div class="card">
          <div class="card-head"><div><div class="card-title">Upload One Complete Schedule</div><div class="card-sub">One file for all employees. Maximum 5 MB.</div></div></div>
          <div class="card-body grid">
            <label class="dropzone" id="drop" for="fileInput">
              ${ic("upload")}
              <b>Choose a schedule file or drop it here</b>
              <p>PDF (including multi-page), JPG, JPEG, PNG, XLSX or CSV</p>
              <input id="fileInput" type="file" accept=".pdf,.jpg,.jpeg,.png,.xlsx,.csv">
            </label>
            <div id="uploadMsg"></div>
            <p class="note">Spreadsheets need a header row like <span class="code-inline">Name, 2026-12-21, 2026-12-22</span> and cells like <span class="code-inline">09:00-17:00</span>, <span class="code-inline">09:00</span> (end not listed) or <span class="code-inline">OFF</span>. Rest days can also be written as <span class="code-inline">RD</span>.</p>
          </div>
        </div>
        <div class="card">
          <div class="card-head"><div><div class="card-title">How Schedule Recognition Works</div></div></div>
          <div class="card-body">
            <div class="timeline">
              <div class="timeline-item"><span class="avatar">1</span><div class="timeline-body"><b>Upload</b><p>The file type is checked from its bytes, not its name. The original file is stored for reference.</p></div></div>
              <div class="timeline-item"><span class="avatar">2</span><div class="timeline-body"><b>Read</b><p>CSV and XLSX are read directly. PDF and images go to the OCR service, which returns rows and shift cells.</p></div></div>
              <div class="timeline-item"><span class="avatar">3</span><div class="timeline-body"><b>Match</b><p>Employee names are matched to accounts. Unmatched, duplicate or unclear entries are flagged.</p></div></div>
              <div class="timeline-item"><span class="avatar">4</span><div class="timeline-body"><b>Review</b><p>You correct names, matches and cells. Low-confidence entries are highlighted and cannot be published silently.</p></div></div>
              <div class="timeline-item"><span class="avatar">5</span><div class="timeline-body"><b>Publish</b><p>Only after your confirmation do employees see their own shifts and receive notifications.</p></div></div>
            </div>
          </div>
        </div>
      </div>`;

    const input = $("#fileInput", host), drop = $("#drop", host), msg = $("#uploadMsg", host);

    const handleFile = async file => {
      if (!file) return;
      msg.innerHTML = "";
      if (file.size > 5_000_000) { msg.innerHTML = errorBlock("File is larger than 5 MB. Reduce the image size or split the schedule."); return; }
      if (!/\.(pdf|jpe?g|png|xlsx|csv)$/i.test(file.name)) { msg.innerHTML = errorBlock("Unsupported file. Use PDF, JPG, JPEG, PNG, XLSX or CSV."); return; }
      drop.classList.add("busy");
      msg.innerHTML = loadingBlock(/\.(pdf|jpe?g|png)$/i.test(file.name) ? "Reading the schedule with OCR. This can take a few minutes…" : "Reading the schedule…");
      try {
        const data = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
          reader.onerror = () => reject(new Error("The file could not be read."));
          reader.readAsDataURL(file);
        });
        const draft = await call("upload", { filename: file.name, data });
        adminState.draft = draft;
        toast(`Extracted ${draft.rows.length} employee row(s). Review the data before publishing.`, "success");
        location.hash = "#ocr";
      } catch (e) {
        msg.innerHTML = errorBlock(e.message);
        drop.classList.remove("busy");
      }
    };

    input.onchange = () => handleFile(input.files[0]);
    ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("drag"); }));
    ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("drag"); }));
    drop.addEventListener("drop", e => {
      const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) handleFile(f);
    });
  });
}

/* ---------- OCR review ---------- */
function admOcr() {
  page("OCR Recognition", "", async host => {
    host.innerHTML = `<div id="ocrTop"></div><div id="ocrBody" class="grid"></div>`;
    const top = $("#ocrTop", host), body = $("#ocrBody", host);
    let employees = [];
    try { employees = await call("employees"); } catch (e) { body.innerHTML = errorBlock(e.message); return; }
    const empList = employees.filter(e => e.role === "employee");

    const issueClass = text => /missing|No matching|Invalid|Blank|more than once|matched more than once/i.test(text) ? "issue err" : "issue";

    const openDraft = async id => {
      body.innerHTML = loadingBlock("Loading draft…");
      try {
        adminState.draft = await call("draft", { id });
        await renderDraft();
        markChips();
      } catch (e) { body.innerHTML = errorBlock(e.message); }
    };

    const markChips = () => {
      $$("[data-draft]", top).forEach(b => {
        b.classList.toggle("active", !!(adminState.draft && adminState.draft.id === Number(b.dataset.draft)));
      });
    };

    const renderDraft = async () => {
      const d = adminState.draft;
      if (!d) { body.innerHTML = ""; return; }
      const dayList = Object.keys((d.rows[0] || {}).cells || {});
      const model = d.rows;
      if (!model.length || !dayList.length) {
        body.innerHTML = `<div class="card card-pad">${emptyState("No rows were extracted", "The document did not contain a readable header row with dates and employee rows. Check the original and correct the spreadsheet format.", "file")}
          <div class="form-actions"><button type="button" class="btn ghost" id="draftBack">Back to drafts</button></div></div>`;
        const back = $("#draftBack", body);
        if (back) back.onclick = () => { adminState.draft = null; admOcr(); };
        return;
      }

      const rowsHtml = model.map((r, ri) => {
        const sel = `<select data-row="${ri}" aria-label="Match row ${ri + 1} to an employee account" class="${r.user_id ? "" : "bad"}" ${d.published ? "disabled" : ""}>
            <option value="">Not matched</option>
            ${empList.map(e => `<option value="${e.id}" ${e.id === r.user_id ? "selected" : ""}>${esc(e.name)} (${esc(e.username)})${e.active === 0 ? " — inactive" : ""}</option>`).join("")}
          </select>`;
        const cells = dayList.map(day => `<td><input data-row="${ri}" data-day="${day}" value="${esc((r.cells && r.cells[day]) || "")}" aria-label="${esc((r.name || "row") + " " + day)}" class="${cellIsValid((r.cells && r.cells[day]) || "") ? "" : "bad"}" ${d.published ? "disabled" : ""}></td>`).join("");
        return `<tr>
          <td class="cell-name">${esc(r.name || "(missing name)")}<div class="issues" data-issues="${ri}"></div></td>
          <td>${sel}</td>${cells}
        </tr>`;
      }).join("");

      body.innerHTML = `
        <div class="card card-pad grid">
          <div class="review-top">
            <div>
              <div class="eyebrow">Draft #${d.id}${d.ocr ? " · read by OCR" : " · read directly"}</div>
              <h2>${esc(d.filename || "schedule")}</h2>
              <p class="muted small">Uploaded ${stampText(d.created)} · ${model.length} employee row(s) · ${dayList.length} date column(s)${d.published ? ` · published ${stampText(d.published_at)}` : ""}</p>
            </div>
            <div class="form-actions">
              ${d.document_id ? `<a class="btn ghost" href="/api/document?draft_id=${d.id}" target="_blank" rel="noopener">${ic("eye")} Open original</a>` : ""}
              ${d.published ? `<button type="button" class="btn primary" id="reviseBtn">${ic("edit")} Create revision</button>` : `<button type="button" class="btn primary" id="publishBtn">${ic("check")} Publish schedule</button>`}
            </div>
          </div>
          <div class="grid cols-3">
            <div class="kv-box"><b id="ocrSummary">Checking entries…</b><span>entries to check before publishing</span></div>
            <div class="kv-box"><b id="ocrLow">—</b><span>row(s) with unclear, blank or invalid cells</span></div>
            <div class="kv-box"><b>${d.published ? "Published" : "Needs review"}</b><span>${d.published ? "Create a revision to change published shifts" : "Correct highlighted entries, then publish"}</span></div>
          </div>
          ${d.ocr ? `<div class="warn-box">${ic("alert")}<div>This data was read by OCR software. Check every name, match, date and time against the original document. Values with <b>?</b> or a highlight are uncertain and are never published silently.</div></div>` : ""}
        </div>
        <div class="table-wrap"><table class="review-table">
          <thead><tr><th>Name in file</th><th>Employee account</th>${dayList.map(day => `<th>${esc(day)}<br><span class="muted tiny">${esc(fmtDate(day, { weekday: "short" }))}</span></th>`).join("")}</tr></thead>
          <tbody>${rowsHtml}</tbody>
        </table></div>
        <details class="fold"><summary>Extracted ${d.ocr ? "OCR " : ""}text</summary><pre>${esc(d.source || "(no text)")}</pre></details>`;

      const recompute = () => {
        const nameCount = {}, userCount = {};
        model.forEach(r => {
          const key = String(r.name || "").trim().toLowerCase();
          nameCount[key] = (nameCount[key] || 0) + 1;
          if (r.user_id) userCount[r.user_id] = (userCount[r.user_id] || 0) + 1;
        });
        let total = 0, lowCount = 0;
        model.forEach((r, ri) => {
          const issues = [];
          const name = String(r.name || "").trim();
          if (!name) issues.push("Employee name is missing");
          else if (nameCount[name.toLowerCase()] > 1) issues.push("Name appears more than once in this document");
          if (!r.user_id) issues.push("No matching employee account");
          else if (userCount[r.user_id] > 1) issues.push("This account is matched more than once");
          let low = false;
          for (const day of dayList) {
            const v = String((r.cells && r.cells[day]) || "").trim();
            if (!v) { issues.push(`Blank entry on ${day}`); low = true; }
            else if (v.includes("?")) { issues.push(`Unclear value on ${day}`); low = true; }
            else if (!cellIsValid(v)) { issues.push(`Invalid value on ${day}: ${v}`); low = true; }
            const inp = body.querySelector(`input[data-row="${ri}"][data-day="${day}"]`);
            if (inp) inp.classList.toggle("bad", !cellIsValid(inp.value));
          }
          r.issues = issues;
          r.low_confidence = low;
          total += issues.length;
          if (low) lowCount++;
          const box = body.querySelector(`[data-issues="${ri}"]`);
          if (box) box.innerHTML = issues.map(i => `<span class="${issueClass(i)}">${esc(i)}</span>`).join("");
          const sel = body.querySelector(`select[data-row="${ri}"]`);
          if (sel) sel.classList.toggle("bad", !r.user_id);
        });
        const sum = $("#ocrSummary", body);
        if (sum) sum.innerHTML = `${total} issue(s)`;
        const low = $("#ocrLow", body);
        if (low) low.innerHTML = `${lowCount} row(s)`;
        return total;
      };

      $$("select[data-row]", body).forEach(sel => {
        sel.onchange = () => {
          const ri = Number(sel.dataset.row);
          model[ri].user_id = sel.value ? Number(sel.value) : null;
          recompute();
        };
      });
      $$("input[data-row]", body).forEach(inp => {
        inp.oninput = () => {
          const ri = Number(inp.dataset.row);
          if (!model[ri].cells) model[ri].cells = {};
          model[ri].cells[inp.dataset.day] = inp.value;
          recompute();
        };
      });
      recompute();

      const pubBtn = $("#publishBtn", body);
      if (pubBtn) {
        pubBtn.onclick = async () => {
          const total = recompute();
          if (total > 0) { toast("Fix the highlighted entries before publishing.", "error"); return; }
          const matched = model.filter(r => r.user_id).length;
          const entries = model.reduce((n, r) => n + dayList.length, 0);
          const ok = await confirmDialog({
            title: "Publish this schedule?",
            message: `Publish ${entries} entries for ${matched} employee(s)? Each matched employee gets a notification and can see their own shifts. Existing shifts on the same dates are updated and recorded as revisions.`,
            confirmLabel: "Publish schedule"
          });
          if (!ok) return;
          pubBtn.disabled = true;
          try {
            const rows = model.map(r => ({ user_id: r.user_id, cells: Object.fromEntries(dayList.map(day => [day, String((r.cells && r.cells[day]) || "").trim()])) }));
            const res = await call("publish", { id: d.id, rows });
            toast(`Published ${res.published} entries for ${res.employees} employee(s). ${res.added} new, ${res.updated} updated.`, "success");
            adminState.draft = null;
            admOcr();
          } catch (e) { pubBtn.disabled = false; toast(e.message, "error"); }
        };
      }

      const revBtn = $("#reviseBtn", body);
      if (revBtn) {
        revBtn.onclick = async () => {
          revBtn.disabled = true;
          try {
            adminState.draft = await call("revise", { id: d.id });
            toast("Revision draft created. Edit the cells and publish to update employee schedules.", "success");
            await reloadList();
            await renderDraft();
            markChips();
          } catch (e) { revBtn.disabled = false; toast(e.message, "error"); }
        };
      }
    };

    const reloadList = async () => {
      try {
        const drafts = await call("drafts");
        top.innerHTML = drafts.length
          ? `<div class="card card-pad grid"><div class="sched-toolbar"><div><div class="section-title">Uploaded schedules</div><div class="muted small">Select a draft to review. Pending drafts are marked “Awaiting review”.</div></div></div>
              <div class="chips">${drafts.slice(0, 16).map(dd => `<button type="button" class="draft-chip" data-draft="${dd.id}">${ic("file")} #${dd.id} ${esc(dd.filename || "schedule")} ${dd.published ? badge("published") : badge("review", "Awaiting review")}</button>`).join("")}</div></div>`
          : "";
        $$("[data-draft]", top).forEach(b => { b.onclick = () => openDraft(Number(b.dataset.draft)); });
        markChips();
        return drafts;
      } catch (e) { return []; }
    };

    try {
      const drafts = await reloadList();
      if (adminState.draft) {
        const wanted = adminState.draft.id;
        adminState.draft = null;
        await openDraft(wanted);
      } else {
        const firstPending = drafts.find(x => !x.published);
        if (firstPending) await openDraft(firstPending.id);
        else if (drafts.length) await openDraft(drafts[0].id);
        else {
          top.innerHTML = "";
          body.innerHTML = emptyState("No schedules uploaded yet", "Upload one complete printed schedule for all employees. CSV and XLSX work now; PDF and images need OCR credentials.", "upload", `<a class="btn primary sm" href="#upload">${ic("upload")} Upload schedule</a>`);
        }
      }
    } catch (e) { body.innerHTML = errorBlock(e.message); }
  });
}

/* ---------- Schedule management ---------- */
function entryText(start, end, off) {
  if (off) return "Rest day (OFF)";
  if (!start) return "—";
  return `${fmtTime(start)} – ${end ? fmtTime(end) : "(end not listed)"}`;
}

function admSchedules() {
  page("Schedule Management", "", async host => {
    let tab = adminState.schedTab || "publications";
    host.innerHTML = `<div class="tabs" role="tablist">
        <button type="button" role="tab" data-tab="publications">Publications</button>
        <button type="button" role="tab" data-tab="uploads">All uploads</button>
        <button type="button" role="tab" data-tab="revisions">Change history</button>
      </div><div id="schedTabBody"></div>`;
    const body = $("#schedTabBody", host);
    const draw = async () => {
      $$("[data-tab]", host).forEach(b => { b.classList.toggle("active", b.dataset.tab === tab); b.setAttribute("aria-selected", String(b.dataset.tab === tab)); });
      body.innerHTML = loadingBlock();
      try {
        if (tab === "publications") {
          const list = await call("publications");
          body.innerHTML = `<div class="card">${tableHtml(["#", "Document", "Published by", "Employees", "Entries", "Updated", "Published at"], list.map(p => `<tr>
            <td>${p.id}</td><td><b>${esc(p.filename || "—")}</b></td><td>${esc(p.published_by_name)}</td><td>${p.employees}</td><td>${p.entries}</td><td>${p.updates}</td><td class="nowrap">${stampText(p.created)}</td>
          </tr>`), "No schedules have been published yet.")}</div>
          <p class="note">Every publication is recorded. Publishing a schedule again for the same dates updates changed shifts and records each change under Change history.</p>`;
        } else if (tab === "uploads") {
          const list = await call("drafts");
          body.innerHTML = `<div class="card">${tableHtml(["#", "Document", "Status", "Rows × dates", "Uploaded", "Published", "Actions"], list.map(d => `<tr>
            <td>${d.id}</td>
            <td><b>${esc(d.filename || "—")}</b><div class="muted tiny">by ${esc(d.uploaded_by)}</div></td>
            <td>${d.published ? badge("published") : badge("review", "Awaiting review")}</td>
            <td>${d.employees} × ${d.days}</td>
            <td class="nowrap">${stampText(d.created)}</td>
            <td class="nowrap">${d.published ? stampText(d.published_at) + "<br><span class='muted tiny'>by " + esc(d.published_by) + "</span>" : "—"}</td>
            <td><div class="actions">
              <button type="button" class="btn ghost sm" data-open="${d.id}">${ic("eye")} ${d.published ? "Open" : "Review"}</button>
              ${d.published ? `<button type="button" class="btn soft sm" data-revise="${d.id}">${ic("refresh")} Revise</button>` : ""}
              ${d.document_id ? `<a class="btn ghost sm" href="/api/document?draft_id=${d.id}" target="_blank" rel="noopener">${ic("file")} Original</a>` : ""}
            </div></td>
          </tr>`), "No uploaded schedules yet.")}</div>`;
          $$("[data-open]", body).forEach(b => {
            b.onclick = async () => {
              try { adminState.draft = await call("draft", { id: Number(b.dataset.open) }); location.hash = "#ocr"; }
              catch (e) { toast(e.message, "error"); }
            };
          });
          $$("[data-revise]", body).forEach(b => {
            b.onclick = async () => {
              try {
                adminState.draft = await call("revise", { id: Number(b.dataset.revise) });
                toast("Revision draft created. Edit the cells and publish to update employee schedules.", "success");
                location.hash = "#ocr";
              } catch (e) { toast(e.message, "error"); }
            };
          });
        } else {
          const list = await call("revisions");
          body.innerHTML = `<div class="card">${tableHtml(["When", "Employee", "Date", "Old entry", "New entry", "Changed by"], list.map(r => `<tr>
            <td class="nowrap">${stampText(r.changed_at)}</td><td>${esc(r.employee_name)}</td><td class="nowrap">${esc(r.day)}</td>
            <td>${entryText(r.old_start, r.old_end, r.old_off)}</td><td><b>${entryText(r.new_start, r.new_end, r.new_off)}</b></td><td>${esc(r.changed_by_name)}</td>
          </tr>`), "No published shift has been revised yet.")}</div>
          <p class="note">To revise a published schedule, open it under All uploads and choose Revise. Publish the new draft to apply the changes. Employees are notified and each changed shift is recorded here.</p>`;
        }
      } catch (e) { body.innerHTML = errorBlock(e.message); }
    };
    $$("[data-tab]", host).forEach(b => { b.onclick = () => { tab = b.dataset.tab; adminState.schedTab = tab; draw(); }; });
    draw();
  });
}

/* ---------- Employee and account management ---------- */
function admEmployees() {
  page("Employee Management", "", async host => {
    let list = [];
    let q = "", roleF = "all", activeF = "all", pageIdx = 0;
    const per = 8;

    host.innerHTML = `
      <div class="toolbar">
        <div class="search">${ic("search")}<input type="search" id="empQ" placeholder="Search name, username or email" aria-label="Search accounts"></div>
        <select id="empRole" aria-label="Filter by role">
          <option value="all">All roles</option><option value="employee">Employees</option><option value="manager">Managers / MIC</option><option value="admin">Administrators</option>
        </select>
        <select id="empActive" aria-label="Filter by status">
          <option value="all">All statuses</option><option value="1">Active</option><option value="0">Inactive</option>
        </select>
        <button type="button" class="btn primary" id="addEmp">${ic("plus")} Add account</button>
      </div>
      <div id="empList"></div>`;

    const draw = () => {
      const filtered = list.filter(u =>
        (roleF === "all" || u.role === roleF) &&
        (activeF === "all" || String(u.active) === activeF) &&
        (!q || `${u.name} ${u.username} ${u.email || ""} ${u.employment || ""}`.toLowerCase().includes(q)));
      const pages = Math.max(1, Math.ceil(filtered.length / per));
      if (pageIdx >= pages) pageIdx = pages - 1;
      const rows = filtered.slice(pageIdx * per, pageIdx * per + per).map(u => `<tr>
        <td><b>${esc(u.name)}</b>${u.id === me.id ? ` <span class="muted tiny">(you)</span>` : ""}</td>
        <td>@${esc(u.username)}</td>
        <td>${u.email ? esc(u.email) : `<span class="muted">—</span>`}</td>
        <td>${badge(u.role, roleLabel(u.role))}</td>
        <td>${badge("blue", u.employment || "Full-Time")}</td>
        <td>${u.active ? badge("active") : badge("inactive")}</td>
        <td>${u.must_change ? `<span class="muted">Must change</span>` : `<span class="muted">Set</span>`}</td>
        <td class="nowrap">${u.created ? stampText(u.created).replace(" UTC", "") : "—"}</td>
        <td><div class="actions">
          <button type="button" class="btn ghost sm" data-edit="${u.id}">${ic("edit")} Edit</button>
          <button type="button" class="btn ghost sm" data-reset="${u.id}">${ic("key")} Reset</button>
          ${u.id !== me.id ? `<button type="button" class="btn ${u.active ? "danger-soft" : "soft"} sm" data-toggle="${u.id}">${u.active ? "Deactivate" : "Activate"}</button>` : ""}
        </div></td>
      </tr>`).join("");
      const box = $("#empList", host);
      box.innerHTML = `<div class="card">${tableHtml(["Name", "Username", "Email", "Role", "Employment", "Status", "Password", "Created", "Actions"], rows ? [rows] : [], "No accounts match these filters.")}<div class="pager-wrap">${pagerHtml(pageIdx, pages)}</div></div>`;
      bindPager(box, pageIdx, pages, n => { pageIdx = n; draw(); });
      $$("[data-edit]", box).forEach(b => { b.onclick = () => openAccountModal(list.find(u => u.id === Number(b.dataset.edit))); });
      $$("[data-reset]", box).forEach(b => { b.onclick = () => openResetModal(list.find(u => u.id === Number(b.dataset.reset))); });
      $$("[data-toggle]", box).forEach(b => {
        b.onclick = async () => {
          const u = list.find(x => x.id === Number(b.dataset.toggle));
          const next = !u.active;
          const ok = await confirmDialog({
            title: next ? "Activate this account?" : "Deactivate this account?",
            message: next ? `${u.name} will be able to sign in again.` : `${u.name} will be signed out and cannot sign in. Published schedules and records are kept.`,
            confirmLabel: next ? "Activate account" : "Deactivate account", danger: !next
          });
          if (!ok) return;
          try { await call("employees/update", { id: u.id, active: next }); toast(next ? "Account activated." : "Account deactivated.", "success"); await reload(); }
          catch (e) { toast(e.message, "error"); }
        };
      });
    };

    const reload = async () => { list = await call("employees"); draw(); };

    const openAccountModal = (u = null) => {
      const editing = !!u;
      const modal = openModal({
        title: editing ? `Edit ${u.name}` : "Add account", size: "",
        html: `<form id="accForm" class="form-stack">
          <div class="field"><label for="accName">Full name (as printed on schedules) <span class="req">*</span></label><input id="accName" required maxlength="80" value="${editing ? esc(u.name) : ""}" placeholder="Example: Ana Demo"></div>
          <div class="field"><label for="accEmail">Email address <span class="hint">optional, used for password recovery</span></label><input id="accEmail" type="email" maxlength="254" autocomplete="email" value="${editing ? esc(u.email || "") : ""}" placeholder="name@example.com" autocapitalize="none" spellcheck="false"></div>
          ${editing ? "" : `<div class="field"><label for="accUser">Username <span class="req">*</span></label><input id="accUser" required minlength="3" maxlength="32" pattern="[A-Za-z0-9._-]{3,32}" placeholder="Example: ana.demo" autocapitalize="none" spellcheck="false"><span class="hint">3–32 letters, digits, dot, dash or underscore.</span></div>
          <div class="field"><label for="accPw">Temporary password <span class="req">*</span></label><input id="accPw" type="password" required minlength="10" autocomplete="new-password"><span class="hint">At least 10 characters. The user must change it at first sign-in.</span></div>`}
          <div class="form-grid">
            <div class="field"><label for="accRole">System role</label>
              <select id="accRole" ${editing && u.id === me.id ? "disabled" : ""}>
                <option value="employee" ${editing && u.role === "employee" ? "selected" : ""}>Employee</option>
                <option value="manager" ${editing && u.role === "manager" ? "selected" : ""}>MIC (Manager in Charge)</option>
                <option value="admin" ${editing && u.role === "admin" ? "selected" : ""}>Administrator</option>
              </select>
              ${editing && u.id === me.id ? `<span class="hint">You cannot change your own role.</span>` : `<span class="hint">Controls account permissions.</span>`}
            </div>
            <div class="field"><label for="accEmployment">Employment type</label>
              <select id="accEmployment">
                <option value="Full-Time" ${editing && (u.employment || "Full-Time") === "Full-Time" ? "selected" : ""}>Full-Time</option>
                <option value="Part-Time" ${editing && u.employment === "Part-Time" ? "selected" : ""}>Part-Time</option>
              </select>
              <span class="hint">Employment classification, not a system role.</span>
            </div>
          </div>
          <div class="form-error" id="accErr" hidden></div>
          <div class="modal-actions"><button type="button" class="btn ghost" id="accCancel">Cancel</button><button type="submit" class="btn primary">${editing ? "Save changes" : "Add account"}</button></div>
        </form>`
      });
      $("#accCancel", modal.body).onclick = () => modal.close();
      $("#accForm", modal.body).onsubmit = async e => {
        e.preventDefault();
        const err = $("#accErr", modal.body);
        err.hidden = true;
        try {
          if (editing) {
            const payload = { id: u.id, name: $("#accName", modal.body).value.trim(), email: $("#accEmail", modal.body).value.trim(), employment: $("#accEmployment", modal.body).value };
            if (u.id !== me.id) payload.role = $("#accRole", modal.body).value;
            await call("employees/update", payload);
            if (u.id === me.id) me.name = payload.name;
            toast("Account updated.", "success");
          } else {
            await call("employees", {
              name: $("#accName", modal.body).value.trim(),
              email: $("#accEmail", modal.body).value.trim(),
              username: $("#accUser", modal.body).value.trim(),
              password: $("#accPw", modal.body).value,
              role: $("#accRole", modal.body).value,
              employment: $("#accEmployment", modal.body).value
            });
            toast("Account added. Share the temporary password safely.", "success");
          }
          modal.close();
          await reload();
          refreshShellUser();
        } catch (ex) { err.textContent = ex.message; err.hidden = false; }
      };
    };

    const openResetModal = u => {
      const modal = openModal({
        title: `Reset password for ${u.name}`, size: "",
        html: `<form id="rstForm" class="form-stack">
          <p class="modal-text">Create a temporary password. ${esc(u.name)} will be signed out of every device and must choose a new password at the next sign-in.</p>
          <div class="field"><label for="rstPw">Temporary password <span class="req">*</span></label><input id="rstPw" type="password" minlength="10" required autocomplete="new-password"><span class="hint">At least 10 characters. Share it with the user safely.</span></div>
          <div class="field"><label for="rstPw2">Repeat temporary password <span class="req">*</span></label><input id="rstPw2" type="password" minlength="10" required autocomplete="new-password"></div>
          <div class="form-error" id="rstErr" hidden></div>
          <div class="modal-actions"><button type="button" class="btn ghost" id="rstCancel">Cancel</button><button type="submit" class="btn danger">Reset password</button></div>
        </form>`
      });
      $("#rstCancel", modal.body).onclick = () => modal.close();
      $("#rstForm", modal.body).onsubmit = async e => {
        e.preventDefault();
        const err = $("#rstErr", modal.body);
        err.hidden = true;
        const p1 = $("#rstPw", modal.body).value, p2 = $("#rstPw2", modal.body).value;
        if (p1.length < 10) { err.textContent = "Temporary password needs 10+ characters."; err.hidden = false; return; }
        if (p1 !== p2) { err.textContent = "The two passwords do not match."; err.hidden = false; return; }
        try {
          await call("employees/reset", { id: u.id, password: p1 });
          toast("Password reset. Active sessions were signed out.", "success");
          modal.close();
          await reload();
        } catch (ex) { err.textContent = ex.message; err.hidden = false; }
      };
    };

    $("#addEmp", host).onclick = () => openAccountModal(null);
    $("#empQ", host).oninput = e => { q = e.target.value.trim().toLowerCase(); pageIdx = 0; draw(); };
    $("#empRole", host).onchange = e => { roleF = e.target.value; pageIdx = 0; draw(); };
    $("#empActive", host).onchange = e => { activeF = e.target.value; pageIdx = 0; draw(); };
    await reload();
  });
}
