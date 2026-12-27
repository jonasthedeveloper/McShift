/* Administrator pages: dashboard, upload, OCR review, schedule management and accounts. */
"use strict";

const adminState = { draft: null, schedTab: "publications" };

function admDashboard() {
  page("Administrator Dashboard", "", async host => {
    const d = await call("dashboard");
    host.innerHTML = `
      ${!d.ocr_configured ? `<div class="warn-box">${ic("alert")}<div><b>OCR for photos and PDFs is not configured.</b><p>CSV and XLSX uploads work now. To read PDF, JPG, JPEG, PNG and WebP schedules, set <span class="code-inline">GEMINI_API_KEY</span> on the server and restart it. System Settings shows the current status.</p></div></div>` : ""}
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

const OCR_STEPS = ["Upload schedule", "AI scanning", "Employee matching", "Review & correction", "Publish"];
const SCAN_MESSAGES = [
  "Uploading the file securely…",
  "Preparing the document image for better reading…",
  "AI is reading names, dates, duty times, stations and OFF/RD entries…",
  "Matching recognized names with registered McShift accounts…",
  "Building the verification preview…"
];

function ocrStepsHtml(active) {
  return `<div class="ocr-steps" role="list" aria-label="Schedule workflow">${OCR_STEPS.map((label, i) => {
    const cls = i < active ? "done" : i === active ? "active" : "";
    return `<div class="ocr-step ${cls}" role="listitem"><span class="step-num">${i < active ? "✓" : i + 1}</span><span>Step ${i + 1}<br><b>${esc(label)}</b></span></div>`;
  }).join("")}</div>`;
}

function scanProgressHtml(stage, elapsed) {
  return `<div class="scan-progress" role="status" aria-live="polite">
    ${SCAN_MESSAGES.map((msg, i) => `<div class="scan-row ${i < stage ? "done" : i === stage ? "active" : ""}">
      <span class="scan-dot">${i < stage ? "✓" : i === stage ? ic("refresh", "spin") : "•"}</span><span>${esc(msg)}</span>
    </div>`).join("")}
    <div class="scan-note">Elapsed ${esc(elapsed)} · Large schedules can take a few minutes. Keep this page open.</div>
  </div>`;
}

function admUpload() {
  page("Official Schedule Upload", "", async host => {
    let settings = appInfo;
    try { settings = await call("settings"); Object.assign(appInfo, settings); } catch (e) { /* keep defaults */ }
    const ocrTest = `<div class="form-actions"><button type="button" class="btn soft sm" id="ocrTestBtn">${ic("refresh")} Test AI connection</button></div><div id="ocrTestResult"></div>`;
    const ocrNote = settings.ocr_configured
      ? `<div class="success-box">${ic("check")}<div><b>AI schedule scanning is configured.</b><p>PDF, JPG, JPEG, PNG and WebP schedules are read by the Google Gemini API (model: ${esc(settings.ocr_model)}). It reads the table layout, employee names, dates, military-time duty hours, stations, breaks and OFF/RD cells, then returns structured data. After an AI upload, rows that match a registered employee account and have clear values are published automatically to that account. Names that do not match any account are skipped. Rows with close-name matches, unclear values or unknown stations stay in review. CSV and XLSX are read directly and always go to review first.</p>${settings.ocr_key_state === "unusual" ? `<p><b>Check the key format:</b> the saved key does not look like a Google AI Studio key. Gemini keys usually start with <span class="code-inline">AIza</span> or <span class="code-inline">AQ.</span>. Use Test AI connection to check it.</p>` : ""}${ocrTest}</div></div>`
      : `<div class="warn-box">${ic("alert")}<div><b>AI scanning credentials are missing.</b><p>CSV and XLSX uploads work. PDF, JPG, JPEG, PNG and WebP need <span class="code-inline">GEMINI_API_KEY</span> in the server .env file or host environment. Add it and restart the server. A photo or PDF upload stops with a clear error while the key is missing; nothing is published.</p>${ocrTest}</div></div>`;

    host.innerHTML = `
      ${ocrStepsHtml(0)}
      ${ocrNote}
      <div class="grid cols-1-2">
        <div class="card">
          <div class="card-head"><div><div class="card-title">Upload One Complete Official Schedule</div><div class="card-sub">One file for all employees. PDF (including multi-page), JPG, JPEG, PNG, WebP, XLSX or CSV. Maximum 5 MB.</div></div></div>
          <div class="card-body grid">
            <label class="dropzone" id="drop" for="fileInput">
              ${ic("upload")}
              <b>Choose a schedule photo, PDF or file, or drop it here</b>
              <p>JPG, JPEG, PNG, WebP, PDF, XLSX or CSV</p>
              <input id="fileInput" type="file" accept=".pdf,.jpg,.jpeg,.png,.webp,.xlsx,.csv,image/jpeg,image/png,image/webp,application/pdf">
            </label>
            <div id="uploadMsg"></div>
            <p class="note">Photos of printed schedules are analyzed by AI, not by simple text extraction. The AI reads the actual table: employee rows, date columns or hour columns (0–23), colored station blocks, military-time duty hours, breaks, OFF/RD and empty cells. A 100-row printed schedule is supported. Rows for registered accounts publish automatically when the reading is clear. Always check the result against the original document.</p>
          </div>
        </div>
        <div class="card">
          <div class="card-head"><div><div class="card-title">How AI Schedule Recognition Works</div></div></div>
          <div class="card-body">
            <div class="timeline">
              <div class="timeline-item"><span class="avatar">1</span><div class="timeline-body"><b>Upload schedule</b><p>Admin uploads one printed schedule photo, image or PDF. The file type is checked from its bytes and the original file is stored for reference.</p></div></div>
              <div class="timeline-item"><span class="avatar">2</span><div class="timeline-body"><b>AI scanning</b><p>The AI vision reader analyzes the actual document structure and returns structured JSON: dates, names, start/end times, stations, breaks and OFF/RD/empty cells, with confidence and unclear flags.</p></div></div>
              <div class="timeline-item"><span class="avatar">3</span><div class="timeline-body"><b>Employee matching</b><p>A printed name matches a real active account by full name, first name (when unique), or username. Rows that match no account are skipped. Slight spelling differences are marked NEEDS REVIEW with suggestions and never borrow another account.</p></div></div>
              <div class="timeline-item"><span class="avatar">4</span><div class="timeline-body"><b>Review and correction</b><p>When every matched row is clear, the schedule publishes right away to those accounts. If a row has a close-name suggestion, unclear value, unknown station or hour mismatch, the whole file waits here for correction, confirmation or skipping.</p></div></div>
              <div class="timeline-item"><span class="avatar">5</span><div class="timeline-body"><b>Publish</b><p>Published shifts appear in each employee's own dashboard and trigger the existing notification system. Use Create revision to change a published schedule.</p></div></div>
            </div>
          </div>
        </div>
      </div>`;

    const testBtn = $("#ocrTestBtn", host), testOut = $("#ocrTestResult", host);
    if (testBtn && testOut) testBtn.onclick = async () => {
      testBtn.disabled = true;
      testOut.innerHTML = `<div class="info-box">${ic("refresh", "spin")}<div>Contacting the Gemini API to check the key and model…</div></div>`;
      try {
        const r = await call("ocr/test", {});
        testOut.innerHTML = `<div class="success-box">${ic("check")}<div><b>AI connection works.</b><p>${esc(r.message || "The Gemini API accepted the key.")}</p><p>Model: <span class="code-inline">${esc(r.model || settings.ocr_model)}</span></p></div></div>`;
      } catch (e) {
        testOut.innerHTML = errorBlock(e.message);
      } finally {
        testBtn.disabled = false;
      }
    };

    const input = $("#fileInput", host), drop = $("#drop", host), msg = $("#uploadMsg", host);

    const runUpload = async (file, data, allowDuplicate) => {
      const started = Date.now();
      let stage = 0;
      const draw = () => {
        const secs = Math.floor((Date.now() - started) / 1000);
        const elapsed = `${Math.floor(secs / 60)}:${pad(secs % 60)}`;
        msg.innerHTML = scanProgressHtml(stage, elapsed);
      };
      draw();
      const timer = setInterval(() => {
        if (stage < SCAN_MESSAGES.length - 1 && (Date.now() - started) > (stage + 1) * 7000) stage++;
        draw();
      }, 1000);
      drop.classList.add("busy");
      try {
        const draft = await call("upload", { filename: file.name, data, allow_duplicate: !!allowDuplicate });
        clearInterval(timer);
        adminState.draft = draft;
        if (draft.auto_published) {
          const auto = draft.auto_result || {};
          toast(`Published automatically to ${auto.employees || 0} registered employee account(s). Names without an account were skipped.`, "success");
        } else {
          toast(`Extracted ${draft.rows.length} employee row(s). Review the data before publishing.`, "success");
        }
        location.hash = "#ocr";
      } catch (e) {
        clearInterval(timer);
        drop.classList.remove("busy");
        if (e.data && e.data.duplicate) {
          const dup = e.data.duplicate;
          const again = await confirmDialog({
            title: "Same schedule already uploaded",
            message: `This exact file is already draft #${dup.draft_id} (${dup.filename}), ${dup.published ? "published" : "not published yet"}. Open that draft to review it, or choose Upload anyway to create a new draft and revise the published schedule.`,
            confirmLabel: "Upload anyway"
          });
          if (again) { await runUpload(file, data, true); return; }
          msg.innerHTML = `<div class="info-box">${ic("info")}<div><b>Existing draft #${dup.draft_id} was not changed.</b><p>Open it to review or revise the existing schedule.</p><div class="form-actions"><button type="button" class="btn soft sm" id="openDup">${ic("eye")} Open existing draft</button></div></div></div>`;
          const openBtn = $("#openDup", msg);
          if (openBtn) openBtn.onclick = async () => {
            try { adminState.draft = await call("draft", { id: dup.draft_id }); location.hash = "#ocr"; }
            catch (ex) { toast(ex.message, "error"); }
          };
          return;
        }
        msg.innerHTML = errorBlock(e.message);
      }
    };

    const handleFile = async file => {
      if (!file) return;
      msg.innerHTML = "";
      if (file.size > 5_000_000) { msg.innerHTML = errorBlock("File is larger than 5 MB. Reduce the image size or split the schedule."); return; }
      if (!/\.(pdf|jpe?g|png|webp|xlsx|csv)$/i.test(file.name)) { msg.innerHTML = errorBlock("Unsupported file. Use PDF, JPG, JPEG, PNG, WebP, XLSX or CSV."); return; }
      try {
        const data = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
          reader.onerror = () => reject(new Error("The file could not be read."));
          reader.readAsDataURL(file);
        });
        await runUpload(file, data, false);
      } catch (e) {
        msg.innerHTML = errorBlock(e.message);
      }
    };

    input.onchange = () => { const f = input.files[0]; input.value = ""; handleFile(f); };
    ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("drag"); }));
    ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("drag"); }));
    drop.addEventListener("drop", e => {
      const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) handleFile(f);
    });
  });
}

/* ---------- AI scanning review and publishing ---------- */
function reviewNorm(v) { return String(v || "").trim().toLowerCase().replace(/\s+/g, " "); }

function parseCellValue(text) {
  const t = String(text || "").trim();
  if (!t) return null;
  if (/^(OFF\.?|RD|REST(?:\s+DAY)?|DAY\s+OFF)$/i.test(t)) return { start: null, end: null, off: 1 };
  const parts = t.split(/\s*(?:-|–|—|\bto\b)\s*/i).filter(Boolean);
  if (!parts.length || parts.length > 2) return null;
  const normT = p => {
    const m = /^([01]?\d|2[0-3]):?([0-5]\d)$/.exec(String(p).trim());
    return m ? `${pad(Number(m[1]))}:${m[2]}` : null;
  };
  const out = parts.map(normT);
  if (out.some(x => !x)) return null;
  return { start: out[0], end: out[1] || null, off: 0 };
}

function admOcr() {
  page("OCR Recognition", "", async host => {
    host.innerHTML = `<div id="ocrTop"></div><div id="ocrBody" class="grid"></div>`;
    const top = $("#ocrTop", host), body = $("#ocrBody", host);
    let employees = [];
    try { employees = await call("employees"); } catch (e) { body.innerHTML = errorBlock(e.message); return; }
    const empList = employees.filter(e => e.role === "employee");
    const issueClass = text => /missing|No matching|Invalid|Blank|Unclear|Unreadable|longer|more than once|matched more than once|not found|needs review|low confidence|Confirm|Unknown station|Declared hours/i.test(text) ? "issue err" : "issue";
    const pct = v => `${Math.round(Number(v || 0) * 100)}%`;

    const openDraft = async id => {
      body.innerHTML = loadingBlock("Loading schedule draft…");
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
      const model = d.rows;
      const isAi = !!d.ocr || (d.meta && d.meta.kind === "ai") || model.some(r => r.source === "ai" || r.details);
      const daySet = new Set((d.meta && d.meta.dates) || []);
      model.forEach(r => Object.keys(r.cells || {}).forEach(day => daySet.add(day)));
      const dayList = Array.from(daySet).sort();
      const disabled = d.published ? "disabled" : "";

      if (!model.length || !dayList.length) {
        body.innerHTML = `<div class="card card-pad">${emptyState("No rows were extracted", "The document did not contain readable employee rows and schedule dates. Check the original file and try a clearer photo or another file.", "file")}
          <div class="form-actions"><button type="button" class="btn ghost" id="draftBack">Back to drafts</button></div></div>`;
        const back = $("#draftBack", body);
        if (back) back.onclick = () => { adminState.draft = null; admOcr(); };
        return;
      }

      // Make sure every AI row has an editable detail object for every date column.
      model.forEach(r => {
        if (r.source === undefined) r.source = isAi ? "ai" : "table";
        if (r.name_confidence === undefined) r.name_confidence = 1;
        if (r.skip === undefined) r.skip = false;
        if (r.match_confirmed === undefined) r.match_confirmed = (r.match_method === "exact") || !isAi;
        if (r.name_reviewed === undefined) r.name_reviewed = !isAi;
        r.cells = r.cells || {};
        dayList.forEach(day => { if (r.cells[day] === undefined) r.cells[day] = ""; });
        if (isAi || r.details) {
          r.details = r.details || {};
          dayList.forEach(day => {
            if (!r.details[day]) r.details[day] = { raw: "", start: null, end: null, off: 0, empty: !r.cells[day], station: null, break_minutes: null, break_text: null, confidence: 1, unclear: false, station_unclear: false, reviewed: true };
            if (!Array.isArray(r.details[day].blocks)) r.details[day].blocks = [];
          });
        }
        if (r.printed_hours === undefined) r.printed_hours = null;
      });

      const stationMap = d.stations || {};
      const stationLookup = code => {
        const key = String(code || "").trim().toUpperCase();
        if (!key) return { known: true, name: "" };
        return Object.prototype.hasOwnProperty.call(stationMap, key)
          ? { known: true, name: stationMap[key] || "" }
          : { known: false, name: "UNKNOWN STATION" };
      };
      const layoutLabel = { date_columns: "Date columns", hour_timeline: "Hour timeline (0–23)", mixed: "Mixed layout", unknown: "Detected layout" };
      const meta = d.meta || {};
      const rowsHtml = model.map((r, ri) => {
        const detail = day => (r.details && r.details[day]) || {};
        const sel = `<select data-row="${ri}" aria-label="Match row ${ri + 1} to an employee account" class="${r.user_id ? "" : "bad"}" ${disabled}>
            <option value="">Not matched</option>
            ${empList.map(e => `<option value="${e.id}" ${String(e.id) === String(r.user_id) ? "selected" : ""}>${esc(e.name)} (${esc(e.username)})${e.active === 0 ? " — inactive" : ""}</option>`).join("")}
          </select>`;
        const cells = dayList.map(day => {
          const val = (r.cells && r.cells[day]) || "";
          const det = detail(day);
          const bm = det.break_minutes === null || det.break_minutes === undefined ? "" : String(det.break_minutes);
          const conf = det.confidence === undefined ? 1 : Number(det.confidence);
          const aiCell = isAi || r.details;
          const blocks = aiCell && !det.off && Array.isArray(det.blocks) ? det.blocks : [];
          if (blocks.length) {
            const blockRows = blocks.map((b, bi) => {
              const look = stationLookup(b.station);
              return `<div class="block-row" data-block-row="${ri}:${day}:${bi}">
                <input class="blk-start" data-row="${ri}" data-day="${day}" data-bi="${bi}" value="${esc(b.start || "")}" placeholder="HH:MM" aria-label="Time in block ${bi + 1} for ${esc(r.name || "row")} on ${day}" maxlength="5" ${disabled}>
                <span class="block-dash">–</span>
                <input class="blk-end" data-row="${ri}" data-day="${day}" data-bi="${bi}" value="${esc(b.end || "")}" placeholder="HH:MM" aria-label="Time out block ${bi + 1} for ${esc(r.name || "row")} on ${day}" maxlength="5" ${disabled}>
                <input class="blk-station" data-row="${ri}" data-day="${day}" data-bi="${bi}" value="${esc(b.station || "")}" placeholder="Station code" aria-label="Station block ${bi + 1} for ${esc(r.name || "row")} on ${day}" maxlength="30" ${disabled}>
                <span class="station-name ${look.known ? "" : "unknown"}" data-sname="${ri}:${day}:${bi}">${esc(look.known ? (look.name || b.station || "") : "UNKNOWN STATION")}</span>
                ${!d.published && blocks.length > 1 ? `<button type="button" class="blk-del" data-delblock="${ri}:${day}:${bi}" title="Remove this station block" aria-label="Remove block ${bi + 1}">×</button>` : ""}
              </div>`;
            }).join("");
            return `<td class="cell-edit" data-cell="${ri}:${day}">
              <div class="block-list">${blockRows}</div>
              ${!d.published ? `<button type="button" class="btn ghost sm blk-add" data-addblock="${ri}:${day}">+ Station block</button>` : ""}
              <div class="cell-foot">
                <span class="cell-hours" data-hours="${ri}:${day}"></span>
                <span class="cell-conf ${conf < 0.75 ? "low" : ""}" data-conf="${ri}:${day}">${pct(conf)}</span>
              </div>
              ${det.raw ? `<div class="cell-raw muted tiny" title="Text read from the document">“${esc(String(det.raw).slice(0, 60))}”</div>` : ""}
            </td>`;
          }
          return `<td class="cell-edit" data-cell="${ri}:${day}">
            <input class="cell-time" data-row="${ri}" data-day="${day}" value="${esc(val)}" placeholder="07:00-15:00 / OFF" aria-label="${esc((r.name || "row") + " duty on " + day)}" ${disabled}>
            ${aiCell ? `<div class="cell-extra">
              <input class="cell-station" data-row="${ri}" data-day="${day}" value="${esc(det.station || "")}" placeholder="Station" maxlength="40" aria-label="Station for ${esc(r.name || "row")} on ${day}" ${disabled}>
              <input class="cell-break" type="number" min="0" max="480" step="5" data-row="${ri}" data-day="${day}" value="${esc(bm)}" placeholder="Break min" aria-label="Break minutes for ${esc(r.name || "row")} on ${day}" ${disabled}>
            </div>` : ""}
            <div class="cell-foot">
              <span class="cell-hours" data-hours="${ri}:${day}"></span>
              ${aiCell ? `<span class="cell-conf ${conf < 0.75 ? "low" : ""}" data-conf="${ri}:${day}">${pct(conf)}</span>` : ""}
            </div>
            ${det.break_text && det.break_minutes == null ? `<div class="muted tiny">${esc(det.break_text)}</div>` : ""}
            ${det.raw ? `<div class="cell-raw muted tiny" title="Text read from the document">“${esc(String(det.raw).slice(0, 60))}”</div>` : ""}
          </td>`;
        }).join("");
        return `<tr data-tr="${ri}">
          <td class="cell-name">
            <input class="name-input" data-name="${ri}" value="${esc(r.name || "")}" aria-label="Recognized name row ${ri + 1}" maxlength="120" ${disabled}>
            <div class="name-meta">
              ${isAi ? `<span class="cell-conf ${Number(r.name_confidence || 0) < 0.75 ? "low" : ""}">Name ${pct(r.name_confidence)}</span>` : ""}
              ${isAi ? `<label class="decl-wrap">Declared hrs <input class="decl-hours" type="number" min="0" max="24" step="0.5" data-printed="${ri}" value="${r.printed_hours === null || r.printed_hours === undefined ? "" : esc(r.printed_hours)}" ${disabled}></label>` : ""}
            </div>
            <div class="issues" data-issues="${ri}"></div>
          </td>
          <td class="cell-status">
            <span class="row-status" data-status="${ri}"></span>
            <label class="skip-check"><input type="checkbox" data-skip="${ri}" ${r.skip ? "checked" : ""} ${disabled}> Skip row</label>
            ${!d.published ? `<button type="button" class="btn ghost sm confirm-row" data-confirm="${ri}" hidden>${ic("check")} Confirm row</button>` : ""}
          </td>
          <td>
            ${sel}
            <div class="cand-hint" data-cand="${ri}"></div>
          </td>${cells}
        </tr>`;
      }).join("");

      const warnings = (meta.warnings || []).map(w => `<li>${esc(w)}</li>`).join("");
      body.innerHTML = `
        ${ocrStepsHtml(d.published ? 5 : 3)}
        <div class="card card-pad grid">
          <div class="review-top">
            <div>
              <div class="eyebrow">Draft #${d.id}${d.published ? " · Published" : " · Awaiting confirmation"}${isAi ? " · AI scan" : " · Direct read"}</div>
              <h2>${esc(d.filename || "schedule")}</h2>
              <p class="muted small">Uploaded ${stampText(d.created)} · ${model.length} employee row(s) · ${dayList.length} date column(s)${d.uploaded_by ? ` · uploaded by ${esc(d.uploaded_by)}` : ""}${d.published ? ` · published ${stampText(d.published_at)}` : ""}</p>
              <p class="muted small">${meta.layout ? `Layout: ${esc(layoutLabel[meta.layout] || meta.layout)}` : ""}${meta.model ? ` · Model: ${esc(meta.model)}` : ""}${d.reviewed_by && d.reviewed_by !== "-" ? ` · Reviewed by ${esc(d.reviewed_by)}` : ""}${d.edited_by && d.edited_by !== "-" ? ` · Edited by ${esc(d.edited_by)}` : ""}</p>
            </div>
            <div class="form-actions">
              ${d.document_id ? `<a class="btn ghost" href="/api/document?draft_id=${d.id}" target="_blank" rel="noopener">${ic("eye")} Open original</a>` : ""}
              ${!d.published ? `<button type="button" class="btn soft" id="saveDraftBtn">${ic("check")} Save review progress</button>` : ""}
              ${!d.published ? `<button type="button" class="btn ghost" id="cancelDraftBtn">Cancel upload</button>` : ""}
              ${d.published ? `<button type="button" class="btn primary" id="reviseBtn">${ic("edit")} Create revision</button>` : `<button type="button" class="btn primary" id="publishBtn">${ic("check")} Publish Schedule</button>`}
            </div>
          </div>
          <div class="ocr-status-grid" id="ocrCounts"></div>
          <div class="ocr-summary-line" id="ocrSummary"></div>
          ${warnings ? `<div class="warn-box">${ic("alert")}<div><b>AI reader notes</b><ul class="scan-warnings">${warnings}</ul><p>Check these areas against the original document before publishing.</p></div></div>` : ""}
          ${isAi ? `<div class="warn-box">${ic("alert")}<div><b>This schedule was read by AI.</b> The AI analyzed the actual table layout. Check every name, match, date, station, start/end time and break against the original photo or PDF. Entries marked <b>NEEDS REVIEW</b>, <b>UNMATCHED</b> or <b>INVALID</b>, low-confidence cells and <b>?</b> values are never published silently. Rows you mark <b>Skip row</b> are not published. No employee account is created automatically.</div></div>` : ""}
        </div>
        <div class="table-wrap"><table class="review-table">
          <thead><tr><th>Name in document</th><th>Status</th><th>Employee account</th>${dayList.map(day => `<th>${esc(day)}<br><span class="muted tiny">${esc(fmtDate(day, { weekday: "short" }))}</span></th>`).join("")}</tr></thead>
          <tbody>${rowsHtml}</tbody>
        </table></div>
        <details class="fold"><summary>Extracted ${isAi ? "AI structured data" : "file text"}</summary><pre>${esc(d.source || "(no text)")}</pre></details>`;

      const issueSet = {
        invalid: ["Invalid value", "Unreadable date", "Break is longer", "Blank entry", "Unclear value", "End time is missing", "Employee name is missing", "Date ", "appears more than once for this employee"],
        unmatched: ["No matching employee account"]
      };
      const rowStatusTone = { "VERIFIED": "green", "NEEDS REVIEW": "amber", "UNMATCHED": "red", "INVALID": "red" };

      const ensureDetail = (r, day) => {
        if (!r.details) r.details = {};
        if (!r.details[day]) r.details[day] = { raw: "", start: null, end: null, off: 0, empty: !r.cells[day], station: null, break_minutes: null, break_text: null, confidence: 1, unclear: false, station_unclear: false, reviewed: true, blocks: [] };
        if (!Array.isArray(r.details[day].blocks)) r.details[day].blocks = [];
        return r.details[day];
      };
      const normBlockTime = v => {
        const m = /^([01]?\d|2[0-3]):?([0-5]\d)$/.exec(String(v || "").trim());
        return m ? `${pad(Number(m[1]))}:${m[2]}` : null;
      };
      const toMin = t => minsOf(t);
      const syncFromBlocks = (r, day) => {
        const det = ensureDetail(r, day);
        const blocks = det.blocks || [];
        const withStart = blocks.filter(b => normBlockTime(b.start));
        if (!withStart.length) { r.cells[day] = ""; det.start = null; det.end = null; det.empty = true; return; }
        let first = withStart[0], best = withStart[0], bestLen = -1;
        withStart.forEach(b => {
          if (spanMin(normBlockTime(b.start), normBlockTime(b.start)) < 0) return;
          if (toMin(normBlockTime(b.start)) < toMin(normBlockTime(first.start))) first = b;
          const endT = normBlockTime(b.end);
          if (endT) {
            const len = spanMin(normBlockTime(b.start), endT);
            if (len > bestLen) { bestLen = len; best = b; }
          }
        });
        const start = normBlockTime(first.start);
        const end = best && normBlockTime(best.end) ? normBlockTime(best.end) : null;
        det.start = start;
        det.end = end;
        det.empty = false;
        const names = blocks.map(b => String(b.station || "").trim()).filter(Boolean);
        det.station = names.length ? names.filter((v, i) => names.indexOf(v) === i).join(" / ") : null;
        r.cells[day] = end ? `${start}-${end}` : start;
      };

      const recompute = () => {
        const nameCount = {}, userCount = {};
        model.forEach(r => {
          if (r.skip) return;
          const key = reviewNorm(r.name);
          nameCount[key] = (nameCount[key] || 0) + 1;
          if (r.user_id) userCount[r.user_id] = (userCount[r.user_id] || 0) + 1;
        });
        const counts = { VERIFIED: 0, "NEEDS REVIEW": 0, UNMATCHED: 0, INVALID: 0, skipped: 0 };
        let blockIssues = 0, publishEntries = 0, matchedRows = 0;
        model.forEach((r, ri) => {
          const issues = Array.isArray(r.scan_issues) ? [...r.scan_issues] : [];
          let low = false;
          const name = String(r.name || "").trim();
          const ai = isAi || r.source === "ai" || !!r.details;
          const candidates = Array.isArray(r.match_candidates) ? r.match_candidates : [];
          if (!name) issues.push("Employee name is missing");
          else if (!r.skip && nameCount[reviewNorm(name)] > 1) issues.push("Name appears more than once in this document");
          if (!r.user_id) {
            if (candidates.length) {
              const names = candidates.slice(0, 3).map(c => `${c.name} (${Math.round(Number(c.score || 0) * 100)}%)`).join(", ");
              issues.push(`Close name match needs review. Possible: ${names}`);
            } else {
              issues.push("No matching employee account");
            }
          } else if (!r.skip && userCount[r.user_id] > 1) {
            issues.push("This account is matched more than once");
          }
          if (ai) {
            if (r.user_id && r.match_method !== "exact" && !r.match_confirmed) issues.push("Confirm the employee match");
            if (Number(r.name_confidence === undefined ? 1 : r.name_confidence) < 0.75 && !r.name_reviewed) {
              issues.push(`Employee name is low confidence (${pct(r.name_confidence)})`);
            }
          }
          for (const day of dayList) {
            const value = String((r.cells && r.cells[day]) || "").trim();
            const det = (r.details && r.details[day]) || {};
            const td = body.querySelector(`td[data-cell="${ri}:${day}"]`);
            const timeInput = body.querySelector(`input.cell-time[data-row="${ri}"][data-day="${day}"]`);
            const stationInput = body.querySelector(`input.cell-station[data-row="${ri}"][data-day="${day}"]`);
            const hoursEl = body.querySelector(`[data-hours="${ri}:${day}"]`);
            let cellIssues = false;
            const blocks = Array.isArray(det.blocks) ? det.blocks : [];
            if (ai) {
              if (!value) {
                if (!(det.empty && !det.unclear)) { issues.push(`Blank entry on ${day}`); low = true; cellIssues = true; }
              } else if (value.includes("?")) {
                issues.push(`Unclear value on ${day}`); low = true; cellIssues = true;
              } else {
                const parsed = parseCellValue(value);
                if (!parsed) { issues.push(`Invalid value on ${day}: ${value}`); low = true; cellIssues = true; }
                else {
                  if (det.unclear && !det.reviewed) { issues.push(`Unclear value on ${day}`); low = true; cellIssues = true; }
                  if (Number(det.confidence === undefined ? 1 : det.confidence) < 0.75 && !det.reviewed) {
                    issues.push(`Low confidence on ${day} (${pct(det.confidence)})`); low = true; cellIssues = true;
                  }
                  if (!parsed.off) {
                    if (blocks.length) {
                      let calcMin = 0, hasCalc = false;
                      blocks.forEach(b => {
                        const bs = normBlockTime(b.start), be = normBlockTime(b.end);
                        if (!bs) { issues.push(`Missing time-in on ${day}`); low = true; cellIssues = true; }
                        if (bs && !be) { issues.push(`End time is missing on ${day}`); low = true; cellIssues = true; }
                        if (bs && be) { calcMin += spanMin(bs, be) - (Number(b.break_minutes) || 0); hasCalc = true; }
                        const code = String(b.station || "").trim();
                        if (code) {
                          const look = stationLookup(code);
                          b.station_name = look.known ? (look.name || null) : "UNKNOWN STATION";
                          if (!look.known && !det.reviewed && !b.reviewed) {
                            issues.push(`Unknown station on ${day}: ${code} is not in the station guide (UNKNOWN STATION)`);
                            cellIssues = true;
                          }
                        }
                        if (b.unclear && !det.reviewed && !b.reviewed) { issues.push(`Unclear value on ${day}`); low = true; cellIssues = true; }
                        if (b.station_unclear && !det.reviewed && !b.reviewed) { issues.push(`Station unclear on ${day}`); low = true; cellIssues = true; }
                        const bbm = b.break_minutes === null || b.break_minutes === undefined || b.break_minutes === "" ? null : Number(b.break_minutes);
                        if (bbm !== null && bs && be && spanMin(bs, be) && bbm >= spanMin(bs, be)) { issues.push(`Break is longer than the shift on ${day}`); low = true; cellIssues = true; }
                      });
                      det.calculated_hours = hasCalc ? Math.round(calcMin / 60 * 100) / 100 : null;
                      const ph = r.printed_hours === null || r.printed_hours === undefined || r.printed_hours === "" ? null : Number(r.printed_hours);
                      if (ph !== null && !isNaN(ph) && ph > 0 && hasCalc && !det.reviewed && Math.abs(calcMin / 60 - ph) > 0.51) {
                        issues.push(`Declared hours (${ph}) do not match calculated hours (${(calcMin / 60).toFixed(1)}) on ${day}`);
                        cellIssues = true;
                      }
                    } else {
                      if (parsed.start && !parsed.end) { issues.push(`End time is missing on ${day}`); low = true; cellIssues = true; }
                      if (det.station_unclear && !det.reviewed) { issues.push(`Station unclear on ${day}`); low = true; cellIssues = true; }
                      const code = String(det.station || "").trim();
                      if (code) {
                        const look = stationLookup(code);
                        det.station_name = look.known ? (look.name || null) : "UNKNOWN STATION";
                        if (!look.known && !det.reviewed) {
                          issues.push(`Unknown station on ${day}: ${code} is not in the station guide (UNKNOWN STATION)`);
                          cellIssues = true;
                        }
                      }
                      const bm = det.break_minutes === null || det.break_minutes === undefined || det.break_minutes === "" ? null : Number(det.break_minutes);
                      if (bm !== null && parsed.end && spanMin(parsed.start, parsed.end) && bm >= spanMin(parsed.start, parsed.end)) {
                        issues.push(`Break is longer than the shift on ${day}`); low = true; cellIssues = true;
                      }
                      const ph = r.printed_hours === null || r.printed_hours === undefined || r.printed_hours === "" ? null : Number(r.printed_hours);
                      if (ph !== null && !isNaN(ph) && ph > 0 && !det.reviewed && parsed.end && !parsed.off) {
                        const eff = spanMin(parsed.start, parsed.end) - (bm !== null && !isNaN(bm) ? bm : 0);
                        det.calculated_hours = Math.round(eff / 60 * 100) / 100;
                        if (eff > 0 && Math.abs(eff / 60 - ph) > 0.51) {
                          issues.push(`Declared hours (${ph}) do not match calculated hours (${(eff / 60).toFixed(1)}) on ${day}`);
                          cellIssues = true;
                        }
                      }
                    }
                  }
                }
              }
            } else if (!value) {
              issues.push(`Blank entry on ${day}`); low = true; cellIssues = true;
            } else if (value.includes("?")) {
              issues.push(`Unclear value on ${day}`); low = true; cellIssues = true;
            } else if (!cellIsValid(value)) {
              issues.push(`Invalid value on ${day}: ${value}`); low = true; cellIssues = true;
            }
            if (timeInput) {
              timeInput.classList.toggle("bad", cellIssues);
              timeInput.classList.toggle("warn", !cellIssues && ai && (Number(det.confidence === undefined ? 1 : det.confidence) < 0.75 || det.unclear || det.station_unclear));
            }
            if (stationInput) stationInput.classList.toggle("warn", !!det.station_unclear);
            if (td) td.classList.toggle("has-issue", cellIssues);
            if (hoursEl) {
              if (!value) { hoursEl.textContent = (ai && det.empty) ? "No shift" : "—"; }
              else if (/^(OFF\.?|RD|REST(?:\s+DAY)?|DAY\s+OFF)$/i.test(value)) { hoursEl.textContent = "Rest day"; }
              else {
                const parsed = parseCellValue(value);
                if (parsed && parsed.start && parsed.end) hoursEl.textContent = `${hoursText(spanMin(parsed.start, parsed.end))} h`;
                else if (parsed && parsed.start) hoursEl.textContent = "End not listed";
                else hoursEl.textContent = "Invalid";
              }
            }
            const confEl = body.querySelector(`[data-conf="${ri}:${day}"]`);
            if (confEl && ai) {
              const conf = Number(det.confidence === undefined ? 1 : det.confidence);
              confEl.textContent = det.reviewed ? "Reviewed" : pct(conf);
              confEl.classList.toggle("low", !det.reviewed && (conf < 0.75 || det.unclear || det.station_unclear));
            }
          }
          let status = "VERIFIED";
          if (issues.some(i => issueSet.invalid.some(p => i.startsWith(p) || i.includes(p)))) status = "INVALID";
          else if (!r.user_id && !candidates.length) status = "UNMATCHED";
          else if (issues.length || !r.user_id || (ai && !r.match_confirmed)) status = "NEEDS REVIEW";
          r.issues = issues;
          r.low_confidence = low;
          r.status = status;
          if (r.skip) counts.skipped++;
          else {
            counts[status] = (counts[status] || 0) + 1;
            if (status === "VERIFIED") {
              matchedRows++;
              publishEntries += dayList.filter(day => String((r.cells && r.cells[day]) || "").trim() !== "" && parseCellValue(r.cells[day]) && !parseCellValue(r.cells[day]).off).length;
            }
            if (issues.length) blockIssues++;
          }
          const box = body.querySelector(`[data-issues="${ri}"]`);
          if (box) box.innerHTML = issues.map(i => `<span class="${issueClass(i)}">${esc(i)}</span>`).join("");
          const badgeEl = body.querySelector(`[data-status="${ri}"]`);
          if (badgeEl) badgeEl.innerHTML = r.skip ? badge("skipped", "SKIPPED") : badge(status, status);
          const sel = body.querySelector(`select[data-row="${ri}"]`);
          if (sel) sel.classList.toggle("bad", !r.user_id);
          const candBox = body.querySelector(`[data-cand="${ri}"]`);
          if (candBox) {
            candBox.innerHTML = candidates.length && !d.published ? candidates.map(c => `<button type="button" class="cand-btn" data-ri="${ri}" data-uid="${c.user_id}" data-score="${c.score}">${esc(c.name)} · ${Math.round(Number(c.score || 0) * 100)}%</button>`).join("") : "";
          }
          const cbtn = body.querySelector(`[data-confirm="${ri}"]`);
          if (cbtn) cbtn.hidden = !(!d.published && r.user_id && status === "NEEDS REVIEW");
          const tr = body.querySelector(`tr[data-tr="${ri}"]`);
          if (tr) tr.classList.toggle("row-skipped", !!r.skip);
        });

        const countsEl = $("#ocrCounts", body);
        if (countsEl) countsEl.innerHTML = `
          <div class="status-card verified"><b>${counts.VERIFIED}</b><span>VERIFIED · ready</span></div>
          <div class="status-card review"><b>${counts["NEEDS REVIEW"]}</b><span>NEEDS REVIEW</span></div>
          <div class="status-card unmatched"><b>${counts.UNMATCHED}</b><span>UNMATCHED</span></div>
          <div class="status-card invalid"><b>${counts.INVALID}</b><span>INVALID</span></div>
          <div class="status-card skipped"><b>${counts.skipped}</b><span>Skipped rows</span></div>`;
        const sumEl = $("#ocrSummary", body);
        if (sumEl) {
          sumEl.innerHTML = d.published
            ? `Published schedule · ${model.length} detected employee row(s) · create a revision to change published shifts.`
            : `Detected ${model.length} employee row(s) · ${counts.VERIFIED} validated · ${counts["NEEDS REVIEW"] + counts.UNMATCHED + counts.INVALID} need review · ${counts.skipped} skipped. ${publishEntries} duty entry(ies) in validated rows for ${matchedRows} employee(s) ready to publish · ${blockIssues} row(s) need attention.`;
        }
        return blockIssues;
      };

      const syncSelect = ri => {
        const sel = body.querySelector(`select[data-row="${ri}"]`);
        if (sel) sel.value = model[ri].user_id ? String(model[ri].user_id) : "";
      };

      $$("input.name-input", body).forEach(inp => {
        inp.oninput = () => {
          const ri = Number(inp.dataset.name);
          const r = model[ri];
          r.name = inp.value;
          r.name_reviewed = true;
          if (!r.user_id) {
            const exact = empList.filter(e => reviewNorm(e.name) === reviewNorm(r.name));
            if (exact.length === 1) {
              r.user_id = exact[0].id;
              r.match_method = "exact";
              r.match_confirmed = true;
              syncSelect(ri);
            }
          }
          recompute();
        };
      });
      $$("input.cell-time", body).forEach(inp => {
        inp.oninput = () => {
          const ri = Number(inp.dataset.row), day = inp.dataset.day, r = model[ri];
          r.cells[day] = inp.value;
          const det = ensureDetail(r, day);
          det.reviewed = true;
          det.unclear = false;
          det.empty = inp.value.trim() === "" && !!det.empty;
          if (inp.value.trim() !== "") det.confidence = 1;
          recompute();
        };
      });
      $$("input.cell-station", body).forEach(inp => {
        inp.oninput = () => {
          const ri = Number(inp.dataset.row), day = inp.dataset.day, r = model[ri];
          const det = ensureDetail(r, day);
          det.station = inp.value.trim() || null;
          det.station_unclear = false;
          det.reviewed = true;
          recompute();
        };
      });
      $$("input.cell-break", body).forEach(inp => {
        inp.oninput = () => {
          const ri = Number(inp.dataset.row), day = inp.dataset.day, r = model[ri];
          const det = ensureDetail(r, day);
          det.break_minutes = inp.value === "" ? null : Number(inp.value);
          if (inp.value !== "") {
            det.break_text = null;
            det.reviewed = true;
          }
          recompute();
        };
      });
      $$("input[data-skip]", body).forEach(cb => {
        cb.onchange = () => {
          const ri = Number(cb.dataset.skip);
          model[ri].skip = cb.checked;
          recompute();
        };
      });
      $$("input.decl-hours", body).forEach(inp => {
        inp.oninput = () => {
          const ri = Number(inp.dataset.printed);
          model[ri].printed_hours = inp.value === "" ? null : Number(inp.value);
          recompute();
        };
      });
      const onBlockEdit = (inp, field) => {
        const ri = Number(inp.dataset.row), day = inp.dataset.day, bi = Number(inp.dataset.bi);
        const r = model[ri];
        const det = ensureDetail(r, day);
        const block = det.blocks[bi];
        if (!block) return;
        block[field] = inp.value.trim();
        if (field === "station") {
          block.station_unclear = false;
          const look = stationLookup(inp.value);
          block.station_name = look.known ? (look.name || null) : "UNKNOWN STATION";
          const label = body.querySelector(`[data-sname="${ri}:${day}:${bi}"]`);
          if (label) { label.textContent = look.known ? (look.name || inp.value.trim() || "") : "UNKNOWN STATION"; label.classList.toggle("unknown", !look.known); }
        }
        block.reviewed = true;
        det.reviewed = true;
        det.unclear = false;
        det.station_unclear = false;
        det.confidence = 1;
        syncFromBlocks(r, day);
        recompute();
      };
      $$("input.blk-start", body).forEach(inp => { inp.oninput = () => onBlockEdit(inp, "start"); });
      $$("input.blk-end", body).forEach(inp => { inp.oninput = () => onBlockEdit(inp, "end"); });
      $$("input.blk-station", body).forEach(inp => { inp.oninput = () => onBlockEdit(inp, "station"); });
      $$("select[data-row]", body).forEach(sel => {
        sel.onchange = () => {
          const ri = Number(sel.dataset.row), r = model[ri];
          r.user_id = sel.value ? Number(sel.value) : null;
          r.match_confirmed = !!r.user_id;
          r.match_method = r.user_id ? "manual" : "none";
          recompute();
        };
      });
      $$("[data-confirm]", body).forEach(btn => {
        btn.onclick = () => {
          const ri = Number(btn.dataset.confirm), r = model[ri];
          r.name_reviewed = true;
          r.match_confirmed = !!r.user_id;
          if (r.user_id && r.match_method !== "exact") r.match_method = "manual";
          dayList.forEach(day => {
            const value = String((r.cells && r.cells[day]) || "").trim();
            if (!value || value.includes("?") || !parseCellValue(value)) return;
            const det = ensureDetail(r, day);
            det.reviewed = true;
            det.confidence = 1;
            det.unclear = false;
            det.station_unclear = false;
            (det.blocks || []).forEach(b => { b.reviewed = true; });
          });
          recompute();
          toast("Row confirmed. Uncertain entries and station mappings are accepted as reviewed.", "success");
        };
      });
      body.onclick = async e => {
        const cbtn = e.target.closest && e.target.closest(".cand-btn");
        if (cbtn) {
          const ri = Number(cbtn.dataset.ri), uid = Number(cbtn.dataset.uid), r = model[ri];
          r.user_id = uid;
          r.match_method = "manual";
          r.match_confirmed = true;
          r.name_reviewed = true;
          syncSelect(ri);
          recompute();
          return;
        }
        const addBtn = e.target.closest && e.target.closest(".blk-add");
        if (addBtn) {
          const [ri, day] = addBtn.dataset.addblock.split(":");
          const det = ensureDetail(model[Number(ri)], day);
          det.blocks = det.blocks || [];
          det.blocks.push({ start: null, end: null, station: null, raw: "", break_minutes: null, break_text: null, confidence: 1, unclear: false, station_unclear: false, reviewed: true, station_name: null });
          det.reviewed = true;
          await renderDraft();
          return;
        }
        const delBtn = e.target.closest && e.target.closest(".blk-del");
        if (delBtn) {
          const [ri, day, bi] = delBtn.dataset.delblock.split(":");
          const r = model[Number(ri)];
          const det = ensureDetail(r, day);
          det.blocks.splice(Number(bi), 1);
          det.reviewed = true;
          syncFromBlocks(r, day);
          await renderDraft();
          return;
        }
      };
      recompute();

      const buildRows = () => model.map(r => {
        const row = {
          name: String(r.name || "").trim(),
          user_id: r.user_id || null,
          skip: !!r.skip,
          cells: Object.fromEntries(dayList.map(day => [day, String((r.cells && r.cells[day]) || "").trim()])),
          match_confirmed: !!r.match_confirmed,
          match_method: r.match_method || "none",
          name_reviewed: !!r.name_reviewed,
          name_confidence: r.name_confidence
        };
        if (isAi && r.printed_hours !== null && r.printed_hours !== undefined && r.printed_hours !== "") row.printed_hours = Number(r.printed_hours);
        if (isAi || r.details) {
          row.details = Object.fromEntries(dayList.map(day => {
            const det = ensureDetail(r, day);
            return [day, {
              raw: det.raw || "", start: det.start || null, end: det.end || null,
              off: det.off ? 1 : 0, empty: !!det.empty,
              station: det.station || null,
              break_minutes: det.break_minutes === "" || det.break_minutes === undefined ? null : det.break_minutes,
              break_text: det.break_text || null,
              confidence: det.confidence === undefined ? 1 : det.confidence,
              unclear: !!det.unclear, station_unclear: !!det.station_unclear,
              reviewed: !!det.reviewed,
              station_name: det.station_name || null,
              calculated_hours: det.calculated_hours === undefined ? null : det.calculated_hours,
              blocks: (det.blocks || []).map(b => ({
                start: b.start || null, end: b.end || null, station: b.station || null,
                station_name: b.station_name || null, raw: b.raw || "",
                break_minutes: b.break_minutes === "" || b.break_minutes === undefined ? null : b.break_minutes,
                break_text: b.break_text || null,
                confidence: b.confidence === undefined ? 1 : b.confidence,
                unclear: !!b.unclear, station_unclear: !!b.station_unclear,
                reviewed: !!b.reviewed
              }))
            }];
          }));
        }
        return row;
      });

      const pubBtn = $("#publishBtn", body);
      if (pubBtn) {
        pubBtn.onclick = async () => {
          const issues = recompute();
          if (issues > 0) { toast("Fix the highlighted entries, confirm uncertain rows, or skip rows that must not be published.", "error"); return; }
          const active = model.filter(r => !r.skip);
          if (!active.length) { toast("Nothing to publish. Keep at least one row and match it to an employee account.", "error"); return; }
          const matched = active.filter(r => r.user_id).length;
          const entries = active.reduce((n, r) => n + dayList.filter(day => String((r.cells && r.cells[day]) || "").trim() !== "").length, 0);
          const skipped = model.length - active.length;
          const ok = await confirmDialog({
            title: "Publish this schedule?",
            message: `Publish ${entries} extracted entry(ies) for ${matched} matched employee(s)?${skipped ? ` ${skipped} skipped row(s) will not be published.` : ""} Each employee sees only their own shifts and receives a notification. Existing shifts on the same dates are updated, recorded as revisions and the affected employees are notified.`,
            confirmLabel: "Publish Schedule"
          });
          if (!ok) return;
          pubBtn.disabled = true;
          try {
            const res = await call("publish", { id: d.id, rows: buildRows() });
            toast(`Published ${res.published} entries for ${res.employees} employee(s). ${res.added} new, ${res.updated} updated.`, "success");
            adminState.draft = null;
            admOcr();
          } catch (e) { pubBtn.disabled = false; toast(e.message, "error"); }
        };
      }

      const saveBtn = $("#saveDraftBtn", body);
      if (saveBtn) {
        saveBtn.onclick = async () => {
          saveBtn.disabled = true;
          try {
            const saved = await call("draft/save", { id: d.id, rows: buildRows() });
            adminState.draft = saved;
            toast("Review progress saved. The editor and reviewer are recorded.", "success");
            await reloadList();
            await renderDraft();
            markChips();
          } catch (e) { saveBtn.disabled = false; toast(e.message, "error"); }
        };
      }

      const cancelBtn = $("#cancelDraftBtn", body);
      if (cancelBtn) {
        cancelBtn.onclick = async () => {
          const ok = await confirmDialog({
            title: "Cancel this upload?",
            message: "The extracted draft and its unsaved review changes will be removed. The uploaded file stays in the audit storage. You can upload the schedule again later.",
            confirmLabel: "Cancel upload"
          });
          if (!ok) return;
          cancelBtn.disabled = true;
          try {
            await call("draft/cancel", { id: d.id });
            toast("Upload cancelled. Nothing was published.", "success");
            adminState.draft = null;
            admOcr();
          } catch (e) { cancelBtn.disabled = false; toast(e.message, "error"); }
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
        const fresh = drafts.find(x => x.id === wanted);
        adminState.draft = fresh ? await call("draft", { id: wanted }) : adminState.draft;
        await renderDraft();
      } else {
        const firstPending = drafts.find(x => !x.published);
        if (firstPending) await openDraft(firstPending.id);
        else if (drafts.length) await openDraft(drafts[0].id);
        else {
          top.innerHTML = "";
          body.innerHTML = ocrStepsHtml(0) + emptyState("No schedules uploaded yet", "Upload one complete printed schedule for all employees. CSV and XLSX work now; PDF and images use AI scanning when GEMINI_API_KEY is set.", "upload", `<a class="btn primary sm" href="#upload">${ic("upload")} Upload schedule</a>`);
        }
      }
    } catch (e) { body.innerHTML = errorBlock(e.message); }
  });
}

/* ---------- Schedule management ---------- */
function entryText(start, end, off, station, breakMinutes) {
  let text = off ? "Rest day (OFF)" : (!start ? "—" : `${fmtTime(start)} – ${end ? fmtTime(end) : "(end not listed)"}`);
  if (!off) {
    if (station) text += ` · ${station}`;
    if (breakMinutes) text += ` · break ${breakMinutes} min`;
  }
  return text;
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
            <td><b>${esc(d.filename || "—")}</b><div class="muted tiny">Uploaded by ${esc(d.uploaded_by)}${d.edited_by && d.edited_by !== "-" ? ` · edited by ${esc(d.edited_by)}` : ""}${d.reviewed_by && d.reviewed_by !== "-" ? ` · reviewed by ${esc(d.reviewed_by)}` : ""}</div></td>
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
            <td>${entryText(r.old_start, r.old_end, r.old_off, r.old_station, r.old_break)}</td><td><b>${entryText(r.new_start, r.new_end, r.new_off, r.new_station, r.new_break)}</b></td><td>${esc(r.changed_by_name)}</td>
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
