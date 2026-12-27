/* Employee self-service AI schedule scanner and manager/administrator scan review. */
"use strict";

function scanLabel(status) {
  return String(status || "").replace(/_/g, " ");
}
function scanBadge(status, text) {
  return badge(status, text || scanLabel(status));
}
function scanFileToDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("The file could not be read."));
    reader.readAsDataURL(file);
  });
}
function scanConfText(v) {
  return `${Math.round(Number(v || 0) * 100)}%`;
}

/* Shared: read-only personal entries table (employee preview, history and reviewer view). */
function scanEntryRows(entries, showDiff) {
  return (entries || []).map(e => {
    const blocks = Array.isArray(e.blocks) ? e.blocks : [];
    const stationCell = e.off
      ? `<b>OFF / Rest day</b>`
      : `${e.station ? `<b>${esc(e.station)}</b>` : `<span class="muted">—</span>`}`
        + (e.station_name ? `<div class="station-name ${/UNKNOWN STATION/.test(e.station_name) ? "unknown" : ""}">${esc(e.station_name)}</div>` : "")
        + (blocks.length ? `<div class="scan-blk-list">${blocks.map(b => `<div>${esc(b.station || "—")}${b.station_name ? " · " + esc(b.station_name) : ""}: ${b.start ? fmtTime(b.start) : "—"}–${b.end ? fmtTime(b.end) : "—"}${b.duration_hours !== null && b.duration_hours !== undefined ? ` · ${b.duration_hours} h` : ""}</div>`).join("")}</div>` : "");
    const issues = (e.issues || []).map(i => `<div class="scan-issue">${esc(i)}</div>`).join("");
    const diff = showDiff && (e.official_diff || []).length
      ? `<div class="scan-diff">${(e.official_diff || []).map(d => `<div>${esc(d)}</div>`).join("")}</div>` : "";
    const compare = showDiff && e.comparison_status
      ? `<div class="scan-sub">${scanBadge(e.comparison_status)}</div>` : "";
    return `<tr>
      <td class="nowrap"><b>${fmtDate(e.day, { month: "short", day: "numeric", year: "numeric" })}</b><div class="muted tiny">${fmtDate(e.day, { weekday: "short" })}</div></td>
      <td>${stationCell}</td>
      <td class="nowrap">${e.off ? "—" : (e.start ? fmtTime(e.start) : "—")}</td>
      <td class="nowrap">${e.off ? "—" : (e.end ? fmtTime(e.end) : "—")}</td>
      <td class="nowrap">${e.declared_hours !== null && e.declared_hours !== undefined ? e.declared_hours + " h" : "—"}</td>
      <td class="nowrap">${e.calculated_hours !== null && e.calculated_hours !== undefined ? e.calculated_hours + " h" : "—"}</td>
      <td><div class="scan-sub">${scanBadge(e.validation_status)}</div><div class="muted tiny">${esc(e.shift_type || "")} · ${scanConfText(e.confidence)}</div>${issues}${diff}${compare}</td>
    </tr>`;
  });
}
function scanEntriesTableHtml(entries, showDiff) {
  return tableHtml(["Date", "Station", "Time In", "Time Out", "Declared", "Calculated", "Status"],
    scanEntryRows(entries, showDiff), "No duty entries were found.");
}

/* Shared: editable personal entries form. */
function scanEditFormHtml(entries) {
  return `<div class="scan-edit">${(entries || []).map(e => {
    const blocks = (Array.isArray(e.blocks) && e.blocks.length)
      ? e.blocks
      : [{ start: e.start, end: e.end, station: e.station }];
    const rows = blocks.map(b => `<div class="block-row scan-blk">
        <input class="blk-station" type="text" maxlength="20" placeholder="Station" value="${esc(b.station || "")}" aria-label="Station code">
        <input class="blk-start" type="time" value="${esc(b.start || "")}" aria-label="Station start time">
        <span class="block-dash">–</span>
        <input class="blk-end" type="time" value="${esc(b.end || "")}" aria-label="Station end time">
        <button type="button" class="blk-del scan-blk-del" aria-label="Remove station block">×</button>
      </div>`).join("");
    return `<div class="card card-pad scan-edit-day" data-day="${esc(e.day)}">
      <div class="scan-edit-head">
        <div><b>${fmtDate(e.day, { weekday: "long", month: "short", day: "numeric", year: "numeric" })}</b>
          <div class="muted tiny">Declared: ${e.declared_hours !== null && e.declared_hours !== undefined ? e.declared_hours + " h" : "—"} · Calculated: ${e.calculated_hours !== null && e.calculated_hours !== undefined ? e.calculated_hours + " h" : "—"}</div></div>
        <label class="skip-check"><input type="checkbox" class="scan-off" ${e.off ? "checked" : ""}> OFF / Rest day</label>
      </div>
      <div class="scan-blocks ${e.off ? "hidden" : ""}">
        ${rows}
        <button type="button" class="btn ghost sm scan-blk-add">${ic("plus")} Add station block</button>
      </div>
    </div>`;
  }).join("")}</div>`;
}
function scanBindEdit(root) {
  const bindBlock = row => {
    const del = $(".scan-blk-del", row);
    if (del) del.onclick = () => {
      const wrap = row.parentElement;
      row.remove();
      if (wrap && !$$(".scan-blk", wrap).length) wrap.appendChild(scanNewBlockRow());
      scanBindEdit(root);
    };
  };
  $$(".scan-blk", root).forEach(bindBlock);
  $$(".scan-blk-add", root).forEach(btn => {
    btn.onclick = () => {
      const wrap = btn.parentElement;
      wrap.insertBefore(scanNewBlockRow(), btn);
      scanBindEdit(root);
    };
  });
  $$(".scan-off", root).forEach(cb => {
    cb.onchange = () => {
      const day = cb.closest(".scan-edit-day");
      const blocks = $(".scan-blocks", day);
      if (blocks) blocks.classList.toggle("hidden", cb.checked);
    };
  });
}
function scanNewBlockRow() {
  const div = document.createElement("div");
  div.className = "block-row scan-blk";
  div.innerHTML = `<input class="blk-station" type="text" maxlength="20" placeholder="Station" aria-label="Station code">
    <input class="blk-start" type="time" aria-label="Station start time">
    <span class="block-dash">–</span>
    <input class="blk-end" type="time" aria-label="Station end time">
    <button type="button" class="blk-del scan-blk-del" aria-label="Remove station block">×</button>`;
  return div;
}
function scanCollectEntries(root) {
  const out = [];
  $$(".scan-edit-day", root).forEach(dayEl => {
    const day = dayEl.dataset.day;
    const off = !!$(".scan-off", dayEl).checked;
    if (off) { out.push({ day, off: true, start: null, end: null, station: null, blocks: [] }); return; }
    const blocks = $$(".scan-blk", dayEl).map(row => ({
      station: $(".blk-station", row).value.trim().toUpperCase(),
      start: $(".blk-start", row).value.trim(),
      end: $(".blk-end", row).value.trim()
    })).filter(b => b.start || b.end || b.station);
    const withStart = blocks.filter(b => b.start);
    const start = withStart.length ? withStart.map(b => b.start).sort()[0] : "";
    let end = "";
    let longest = -1;
    blocks.forEach(b => {
      if (!b.start || !b.end) return;
      const d = spanMin(b.start, b.end);
      if (d > longest || (d === longest && b.end > end)) { longest = d; end = b.end; }
    });
    out.push({ day, off: false, start, end, station: blocks.map(b => b.station).filter(Boolean).join(" / ") || null, blocks });
  });
  return out;
}

/* ---------- Image rotate and crop helpers ---------- */
function scanReplaceImage(file, dataUrl) {
  file.dataUrl = dataUrl;
  file.data = String(dataUrl).split(",")[1] || "";
  file.isImage = true;
  if (/\.(jpe?g|png|webp)$/i.test(file.name)) file.name = file.name.replace(/\.(jpe?g|png|webp)$/i, ".jpg");
  else file.name = `${file.name}.jpg`;
}
function scanRotateImage(file) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = img.naturalHeight;
      canvas.height = img.naturalWidth;
      const ctx = canvas.getContext("2d");
      ctx.translate(canvas.width, 0);
      ctx.rotate(Math.PI / 2);
      ctx.drawImage(img, 0, 0);
      resolve(canvas.toDataURL("image/jpeg", 0.92));
    };
    img.onerror = () => reject(new Error("The photo could not be rotated."));
    img.src = file.dataUrl;
  });
}
function scanCropImage(file) {
  return new Promise(resolve => {
    const modal = openModal({
      title: "Crop photo",
      size: "lg",
      html: `<p class="muted small">Drag over the photo to select the part to keep. Then tap Use crop.</p>
        <div class="crop-stage" id="cropStage"><img id="cropImg" src="${file.dataUrl}" alt="Schedule photo" draggable="false"><div id="cropSel" class="crop-sel" hidden></div></div>
        <div class="modal-actions"><button type="button" class="btn ghost" id="cropCancel">Cancel</button><button type="button" class="btn primary" id="cropOk" disabled>Use crop</button></div>`
    });
    const stage = $("#cropStage", modal.body), img = $("#cropImg", modal.body), sel = $("#cropSel", modal.body);
    const okBtn = $("#cropOk", modal.body), cancelBtn = $("#cropCancel", modal.body);
    let start = null, rect = null;
    const drawSel = () => {
      if (!rect) { sel.hidden = true; return; }
      sel.hidden = false;
      sel.style.left = rect.x + "px"; sel.style.top = rect.y + "px";
      sel.style.width = rect.w + "px"; sel.style.height = rect.h + "px";
    };
    const point = ev => {
      const r = stage.getBoundingClientRect();
      return { x: Math.max(0, Math.min(r.width, ev.clientX - r.left)),
               y: Math.max(0, Math.min(r.height, ev.clientY - r.top)) };
    };
    stage.addEventListener("pointerdown", ev => {
      ev.preventDefault();
      if (stage.setPointerCapture) stage.setPointerCapture(ev.pointerId);
      const p = point(ev);
      start = p; rect = { x: p.x, y: p.y, w: 0, h: 0 };
      okBtn.disabled = true; drawSel();
    });
    stage.addEventListener("pointermove", ev => {
      if (!start) return;
      const p = point(ev);
      rect = { x: Math.min(start.x, p.x), y: Math.min(start.y, p.y), w: Math.abs(p.x - start.x), h: Math.abs(p.y - start.y) };
      drawSel();
    });
    const finish = () => {
      if (!start) return;
      start = null;
      if (rect && rect.w >= 15 && rect.h >= 15) okBtn.disabled = false;
    };
    stage.addEventListener("pointerup", finish);
    stage.addEventListener("pointercancel", finish);
    let done = false;
    const close = value => { if (done) return; done = true; modal.close(); resolve(value); };
    cancelBtn.onclick = () => close(null);
    modal.root.querySelector("#modalClose").onclick = () => close(null);
    okBtn.onclick = () => {
      if (!rect || rect.w < 15 || rect.h < 15) return;
      const sx = img.naturalWidth / img.clientWidth, sy = img.naturalHeight / img.clientHeight;
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(rect.w * sx));
      canvas.height = Math.max(1, Math.round(rect.h * sy));
      canvas.getContext("2d").drawImage(img, rect.x * sx, rect.y * sy, rect.w * sx, rect.h * sy, 0, 0, canvas.width, canvas.height);
      close(canvas.toDataURL("image/jpeg", 0.92));
    };
  });
}

/* ---------- Employee: Scan My Schedule ---------- */
function scanProgressHtml(stage, elapsed) {
  const steps = ["Uploading your schedule", "AI is reading the schedule", "Finding your name", "Extracting your own duty"];
  return `<div class="scan-progress" role="status" aria-live="polite">
    ${steps.map((msg, i) => `<div class="scan-row ${i < stage ? "done" : i === stage ? "active" : ""}">
      <span class="scan-dot">${i < stage ? "✓" : i === stage ? ic("refresh", "spin") : "•"}</span><span>${esc(msg)}</span>
    </div>`).join("")}
    <div class="scan-note">Elapsed ${esc(elapsed)} · Keep this page open.</div>
  </div>`;
}

function empScan() {
  page("Scan My Schedule", "", async host => {
    const state = { files: [], result: null, editing: false, busy: false };
    host.innerHTML = `<div id="scanMain" class="grid"></div><div id="scanHistory" class="grid"></div>`;
    const main = () => $("#scanMain", host);
    const historyBox = () => $("#scanHistory", host);

    const reset = () => {
      state.files = []; state.result = null; state.editing = false; state.busy = false;
      drawMain(); loadHistory();
    };

    const drawPreview = () => {
      const box = $("#scanPreview", host);
      if (!box) return;
      if (!state.files.length) { box.innerHTML = ""; return; }
      box.innerHTML = `<div class="scan-thumbs">${state.files.map((f, i) => `<div class="scan-thumb">
          ${f.isImage ? `<img src="${f.dataUrl}" alt="${esc(f.name)}">` : `<div class="scan-pdf">${ic("file")}<span>${esc(f.name)}</span></div>`}
          <div class="scan-thumb-actions">
            ${f.isImage ? `<button type="button" class="btn ghost sm" data-rotate="${i}">${ic("refresh")} Rotate</button>
              <button type="button" class="btn ghost sm" data-crop="${i}">Crop</button>` : ""}
            <button type="button" class="btn ghost sm" data-remove="${i}">${ic("x")} Remove</button>
          </div>
          <div class="muted tiny scan-file-name">${esc(f.name)}</div>
        </div>`).join("")}</div>
        <div class="form-actions">
          <button type="button" class="btn primary lg" id="scanSubmit">${ic("camera")} Submit for Scanning</button>
          <button type="button" class="btn ghost" id="scanClear">Clear all</button>
        </div>`;
      $$("[data-remove]", box).forEach(b => {
        b.onclick = () => { state.files.splice(Number(b.dataset.remove), 1); drawPreview(); };
      });
      $$("[data-rotate]", box).forEach(b => {
        b.onclick = async () => {
          const f = state.files[Number(b.dataset.rotate)];
          if (!f) return;
          try { scanReplaceImage(f, await scanRotateImage(f)); drawPreview(); }
          catch (e) { toast(e.message, "error"); }
        };
      });
      $$("[data-crop]", box).forEach(b => {
        b.onclick = async () => {
          const f = state.files[Number(b.dataset.crop)];
          if (!f) return;
          const dataUrl = await scanCropImage(f);
          if (dataUrl) { scanReplaceImage(f, dataUrl); drawPreview(); }
        };
      });
      const clear = $("#scanClear", box);
      if (clear) clear.onclick = () => { state.files = []; drawPreview(); const msg = $("#scanMsg", host); if (msg) msg.innerHTML = ""; };
      const submit = $("#scanSubmit", box);
      if (submit) submit.onclick = () => submitScan(false);
    };

    const addFiles = async (fileList, replace) => {
      const msg = $("#scanMsg", host);
      const list = Array.from(fileList || []);
      if (!list.length) return;
      if (replace) state.files = [];
      for (const f of list) {
        if (state.files.length >= 6) { msg.innerHTML = errorBlock("You can add up to 6 photos or PDF pages."); break; }
        const okType = /\.(jpe?g|png|pdf)$/i.test(f.name) || /^image\/(jpeg|png|webp)$/.test(f.type) || f.type === "application/pdf";
        if (!okType) { msg.innerHTML = errorBlock(`Unsupported file ${f.name}. Use JPG, JPEG, PNG or PDF.`); continue; }
        try {
          const dataUrl = await scanFileToDataUrl(f);
          const isImage = f.type.startsWith("image/") || /\.(jpe?g|png|webp)$/i.test(f.name);
          state.files.push({ name: f.name || "schedule.jpg", isImage, dataUrl, data: dataUrl.split(",")[1] || "" });
        } catch (e) { msg.innerHTML = errorBlock(e.message); }
      }
      const total = state.files.reduce((sum, f) => sum + Math.ceil(f.data.length * 3 / 4), 0);
      if (total > 5_000_000) {
        state.files = [];
        msg.innerHTML = errorBlock("The files are larger than 5 MB in total. Remove a page or use a smaller photo.");
      }
      drawPreview();
    };

    const submitScan = async allowDuplicate => {
      if (state.busy || !state.files.length) return;
      const msg = $("#scanMsg", host);
      state.busy = true;
      const started = Date.now();
      let stage = 0;
      const draw = () => {
        const secs = Math.floor((Date.now() - started) / 1000);
        msg.innerHTML = scanProgressHtml(stage, `${Math.floor(secs / 60)}:${pad(secs % 60)}`);
      };
      draw();
      const timer = setInterval(() => {
        if (stage < 3 && Date.now() - started > (stage + 1) * 9000) stage++;
        draw();
      }, 1000);
      try {
        const r = await call("scan", {
          files: state.files.map(f => ({ filename: f.name, data: f.data })),
          allow_duplicate: !!allowDuplicate
        });
        clearInterval(timer);
        state.busy = false; state.result = r; state.editing = false;
        drawMain(); loadHistory();
      } catch (e) {
        clearInterval(timer); state.busy = false;
        if (e.status === 409 && e.data && e.data.duplicate) {
          const dup = e.data.duplicate;
          msg.innerHTML = `<div class="info-box">${ic("info")}<div><b>This schedule was already scanned.</b>
            <p>Scan #${dup.scan_id} (${esc(dup.filename)}) is already in your history.</p>
            <div class="form-actions"><button type="button" class="btn soft sm" id="scanDupOpen">Open existing scan</button>
            <button type="button" class="btn ghost sm" id="scanDupAgain">Scan anyway</button></div></div></div>`;
          const openBtn = $("#scanDupOpen", msg), againBtn = $("#scanDupAgain", msg);
          if (openBtn) openBtn.onclick = async () => {
            try { state.result = await call(`scan/preview?id=${dup.scan_id}`); state.editing = false; drawMain(); }
            catch (ex) { toast(ex.message, "error"); }
          };
          if (againBtn) againBtn.onclick = () => submitScan(true);
        } else {
          msg.innerHTML = errorBlock(e.message);
        }
      }
    };

    const drawUpload = () => {
      main().innerHTML = `
        <div class="info-box">${ic("info")}<div><b>Scan your own duty from the official printed schedule.</b>
          <p>Take a clear photo of the whole Daily Crew Schedule or upload the photo/PDF. The AI reads the full schedule, but it only shows and saves <b>your own</b> row. Your scan does not change your official schedule or salary until a manager verifies it.</p></div></div>
        <div class="grid cols-1-2">
          <div class="card">
            <div class="card-head"><div><div class="card-title">Take a Photo or Upload a Schedule</div><div class="card-sub">JPG, JPEG, PNG or PDF · up to 6 photos or pages · 5 MB in total</div></div></div>
            <div class="card-body grid">
              <div class="quick-actions scan-pick">
                <label class="btn primary lg" for="scanCamera">${ic("camera")} Take a Photo</label>
                <input id="scanCamera" class="scan-file-input" type="file" accept="image/*" capture="environment">
                <label class="btn ghost lg" for="scanUpload">${ic("upload")} Upload a Schedule</label>
                <input id="scanUpload" class="scan-file-input" type="file" accept=".jpg,.jpeg,.png,.pdf,image/jpeg,image/png,application/pdf" multiple>
              </div>
              <p class="note">On a phone, Take a Photo opens the camera. Upload a Schedule lets you pick saved photos or a PDF. Add more photos when the schedule has more than one page.</p>
              <div id="scanPreview"></div>
              <div id="scanMsg"></div>
            </div>
          </div>
          <div class="card">
            <div class="card-head"><div><div class="card-title">How to Take a Clear Photo</div></div></div>
            <div class="card-body">
              <div class="timeline">
                <div class="timeline-item"><span class="avatar">1</span><div class="timeline-body"><b>Show the whole schedule</b><p>Include the title, the date, the employee names and all hour columns from 0 to 23.</p></div></div>
                <div class="timeline-item"><span class="avatar">2</span><div class="timeline-body"><b>Keep it flat and bright</b><p>Hold the phone above the paper. Avoid shadows, glare and fingers covering rows.</p></div></div>
                <div class="timeline-item"><span class="avatar">3</span><div class="timeline-body"><b>Check the preview</b><p>Rotate or crop the photo if needed before you submit it.</p></div></div>
                <div class="timeline-item"><span class="avatar">4</span><div class="timeline-body"><b>Review your duty</b><p>Only your row is extracted. Check each date, station and time. Entries marked NEEDS REVIEW must be checked or corrected.</p></div></div>
              </div>
            </div>
          </div>
        </div>`;
      const cam = $("#scanCamera", host), up = $("#scanUpload", host);
      cam.onchange = () => { const f = cam.files[0]; cam.value = ""; addFiles(f ? [f] : [], true); };
      up.onchange = () => { const f = up.files; const list = Array.from(f || []); up.value = ""; addFiles(list, false); };
    };

    const drawResult = () => {
      const r = state.result;
      const entries = r.entries || [];
      const isPreview = r.status === "PREVIEW";
      const notices = [];
      if (r.needs_review) notices.push(`<div class="warn-box">${ic("alert")}<div><b>${r.needs_review} entr${r.needs_review === 1 ? "y is" : "ies are"} marked NEEDS REVIEW.</b><p>Check the time, station and hours against the printed schedule. Use Edit Incorrect Information before you submit.</p></div></div>`);
      if (r.comparison_status === "CONFLICT") notices.push(`<div class="warn-box">${ic("alert")}<div><b>This scan differs from your official published schedule.</b><p>Your official schedule and salary are not changed. A manager will review the difference.</p></div></div>`);
      if (r.matching_status === "PARTIAL_NAME") notices.push(`<div class="warn-box">${ic("alert")}<div><b>Check that this row is you.</b><p>The printed name is a short or different form of your account name.</p></div></div>`);
      if (!isPreview && r.verification_status === "MATCHED") notices.push(`<div class="success-box">${ic("check")}<div><b>This scan matches your official published schedule.</b><p>No differences were found.</p></div></div>`);
      if (!isPreview && r.verification_status === "PENDING_VERIFICATION") notices.push(`<div class="info-box">${ic("info")}<div><b>Submitted. Waiting for manager verification.</b><p>Your official schedule and salary are not changed by this scan.</p></div></div>`);
      if (!isPreview && r.verification_status === "VERIFIED_EMPLOYEE_SCAN") notices.push(`<div class="success-box">${ic("check")}<div><b>Approved by a manager.</b><p>Your scanned duty was added to your official schedule.</p></div></div>`);
      if (!isPreview && r.verification_status === "REJECTED") notices.push(`<div class="warn-box">${ic("alert")}<div><b>This scan was rejected${r.review_note ? ": " + esc(r.review_note) : "."}</b><p>Check the printed schedule and scan again.</p></div></div>`);
      if (r.review_note && !isPreview) notices.push(`<div class="info-box">${ic("info")}<div><b>Manager note:</b> ${esc(r.review_note)}</div></div>`);
      const actions = [];
      if (isPreview && !state.editing) {
        actions.push(`<button type="button" class="btn primary lg" id="scanConfirm">${ic("check")} Confirm and Submit</button>`);
        actions.push(`<button type="button" class="btn ghost" id="scanEdit">${ic("edit")} Edit Incorrect Information</button>`);
      }
      if (isPreview && state.editing) {
        actions.push(`<button type="button" class="btn primary lg" id="scanSaveEdit">${ic("check")} Save Changes and Submit</button>`);
        actions.push(`<button type="button" class="btn ghost" id="scanCancelEdit">Cancel edit</button>`);
      }
      actions.push(`<button type="button" class="btn ghost" id="scanRescan">${ic("refresh")} Rescan Schedule</button>`);
      if (isPreview) actions.push(`<button type="button" class="btn ghost" id="scanCancel">Cancel</button>`);
      main().innerHTML = `
        <div class="card">
          <div class="card-head">
            <div><div class="eyebrow">MY PERSONAL DUTY SCHEDULE</div>
              <div class="card-title">${esc(r.employee && r.employee.name ? r.employee.name : me.name)}</div>
              <div class="card-sub">Printed name: ${esc(r.matched_name || "—")} · ${r.entries_count} entr${r.entries_count === 1 ? "y" : "ies"} · Scan #${r.id}</div></div>
            <div class="scan-badges">${scanBadge(r.verification_status)} ${r.comparison_status && r.comparison_status !== "NO_OFFICIAL_SCHEDULE" ? scanBadge(r.comparison_status) : ""} <span class="badge ${r.confidence_level === "HIGH" ? "green" : r.confidence_level === "LOW" ? "red" : "amber"}">OCR ${esc(r.confidence_level)} · ${scanConfText(r.ocr_confidence)}</span></div>
          </div>
          <div class="card-body grid">
            ${notices.join("")}
            ${r.warnings && r.warnings.length ? `<div class="info-box">${ic("info")}<div><b>Scan notes</b><p>${(r.warnings || []).map(esc).join("<br>")}</p></div></div>` : ""}
            ${state.editing ? scanEditFormHtml(entries) : scanEntriesTableHtml(entries, true)}
            <div class="form-actions scan-actions">${actions.join("")}</div>
          </div>
        </div>`;
      if (state.editing) scanBindEdit(main());
      const confirmBtn = $("#scanConfirm", main()), editBtn = $("#scanEdit", main()), cancelEdit = $("#scanCancelEdit", main()),
        saveEdit = $("#scanSaveEdit", main()), rescan = $("#scanRescan", main()), cancel = $("#scanCancel", main());
      const confirmSubmit = async entries => {
        try {
          const out = await call("scan/confirm", { id: r.id, ...(entries ? { entries } : {}) });
          state.result = out; state.editing = false;
          toast("Your scanned schedule was submitted.", "success");
          drawMain(); loadHistory();
        } catch (e) { toast(e.message, "error"); }
      };
      if (confirmBtn) confirmBtn.onclick = () => confirmSubmit(null);
      if (editBtn) editBtn.onclick = () => { state.editing = true; drawMain(); };
      if (cancelEdit) cancelEdit.onclick = () => { state.editing = false; drawMain(); };
      if (saveEdit) saveEdit.onclick = () => confirmSubmit(scanCollectEntries(main()));
      if (rescan) rescan.onclick = reset;
      if (cancel) cancel.onclick = async () => {
        try { await call("scan/cancel", { id: r.id }); reset(); toast("Scan cancelled.", "success"); }
        catch (e) { toast(e.message, "error"); }
      };
    };

    const drawMain = () => {
      if (state.result) drawResult(); else drawUpload();
    };

    const loadHistory = async () => {
      const box = historyBox();
      if (!box) return;
      try {
        const list = await call("scan/history");
        box.innerHTML = `<div class="card">
          <div class="card-head"><div><div class="card-title">My Scan History</div><div class="card-sub">Only your own scans are shown here</div></div></div>
          <div class="card-body">${list.length ? `<div class="grid">${list.map(s => `<div class="card card-pad scan-hist-item">
            <div class="scan-hist-head">
              <div><b>${esc(s.filename || "Schedule")}</b>
                <div class="muted tiny">Scanned ${stampText(s.created)} · ${s.entries_count} entr${s.entries_count === 1 ? "y" : "ies"}${s.dates && s.dates.length ? " · " + s.dates.map(d => fmtDate(d, { month: "short", day: "numeric" })).join(", ") : ""}</div></div>
              <div class="scan-badges">${scanBadge(s.status)} ${scanBadge(s.verification_status)}${s.comparison_status && s.comparison_status !== "NO_OFFICIAL_SCHEDULE" ? " " + scanBadge(s.comparison_status) : ""}</div>
            </div>
            <div class="form-actions"><button type="button" class="btn ghost sm" data-view-scan="${s.id}">${ic("eye")} View my duty</button>
              <button type="button" class="btn soft sm" data-rescan="${s.id}">${ic("refresh")} Rescan</button></div>
          </div>`).join("")}</div>` : emptyState("No scans yet", "Take a photo or upload the printed schedule to read your own duty.", "camera")}</div>
        </div>`;
        $$("[data-view-scan]", box).forEach(b => b.onclick = async () => {
          try { state.result = await call(`scan/preview?id=${b.dataset.viewScan}`); state.editing = false; drawMain(); window.scrollTo({ top: 0, behavior: "smooth" }); }
          catch (e) { toast(e.message, "error"); }
        });
        $$("[data-rescan]", box).forEach(b => b.onclick = reset);
      } catch (e) { box.innerHTML = ""; }
    };

    drawMain();
    loadHistory();
  });
}

/* ---------- Manager / Administrator: scan review ---------- */
function scanReviewPage() {
  page("Scan Reviews", "", async host => {
    let scope = "pending";
    let current = null;
    let editing = false;
    host.innerHTML = `<div id="srTop"></div><div id="srList"></div><div id="srDetail"></div></div>`;
    const top = $("#srTop", host), listBox = $("#srList", host), detailBox = $("#srDetail", host);

    const drawTop = () => {
      top.innerHTML = `<div class="sched-toolbar">
        <div class="seg" role="tablist" aria-label="Scan status filter">
          ${[["pending", "Waiting for review"], ["all", "All submitted"], ["approved", "Approved"], ["rejected", "Rejected"]].map(([k, label]) => `<button type="button" role="tab" data-scope="${k}" class="${scope === k ? "active" : ""}" aria-selected="${scope === k}">${label}</button>`).join("")}
        </div>
        <button type="button" class="btn ghost sm" id="srRefresh">${ic("refresh")} Refresh</button>
      </div>`;
      $$("[data-scope]", top).forEach(b => b.onclick = () => { scope = b.dataset.scope; current = null; editing = false; detailBox.innerHTML = ""; drawTop(); loadList(); });
      $("#srRefresh", top).onclick = loadList;
    };

    const loadList = async () => {
      listBox.innerHTML = loadingBlock("Loading employee scans…");
      try {
        const rows = await call("scan/reviews?status=" + encodeURIComponent(scope));
        const body = rows.map(s => `<tr>
          <td><b>${esc(s.employee.name)}</b><div class="muted tiny">@${esc(s.employee.username)}</div></td>
          <td>${esc(s.matched_name || "—")}<div class="muted tiny">${esc(s.matching_status || "")}</div></td>
          <td class="nowrap">${(s.dates || []).map(d => fmtDate(d, { month: "short", day: "numeric" })).join(", ") || "—"}</td>
          <td class="nowrap">${s.entries_count} entr${s.entries_count === 1 ? "y" : "ies"}</td>
          <td class="nowrap">${s.needs_review ? `<span class="badge amber">${s.needs_review}</span>` : "0"}</td>
          <td class="nowrap">${s.conflicts ? `<span class="badge red">${s.conflicts}</span>` : "0"}</td>
          <td>${scanBadge(s.verification_status)}</td>
          <td class="nowrap">${s.created ? stampText(s.created) : "—"}</td>
          <td><button type="button" class="btn ghost sm" data-review="${s.id}">${ic("eye")} Review</button></td>
        </tr>`).join("");
        listBox.innerHTML = `<div class="card">${tableHtml(["Employee", "Printed name", "Dates", "Entries", "Needs review", "Conflicts", "Status", "Submitted", ""], body ? [body] : [], "No employee scans in this list.")}</div>`;
        $$("[data-review]", listBox).forEach(b => b.onclick = () => openDetail(b.dataset.review));
      } catch (e) { listBox.innerHTML = errorBlock(e.message); }
    };

    const openDetail = async id => {
      detailBox.innerHTML = loadingBlock("Loading scan…");
      try {
        current = await call("scan/review?id=" + encodeURIComponent(id));
        editing = false;
        drawDetail();
        if (detailBox.scrollIntoView) detailBox.scrollIntoView({ behavior: "smooth", block: "start" });
      } catch (e) { detailBox.innerHTML = errorBlock(e.message); }
    };

    const drawDetail = () => {
      const r = current;
      if (!r) { detailBox.innerHTML = ""; return; }
      const canDecide = r.status !== "PREVIEW";
      const notices = [];
      if (r.comparison_status === "CONFLICT") notices.push(`<div class="warn-box">${ic("alert")}<div><b>Conflicts with the official schedule.</b><p>Check the differences below. Approving will update the official schedule and record each change as a revision.</p></div></div>`);
      if (r.needs_review) notices.push(`<div class="warn-box">${ic("alert")}<div><b>${r.needs_review} entry/entries marked NEEDS REVIEW.</b><p>You can correct entries before approving.</p></div></div>`);
      if (r.verification_status === "VERIFIED_EMPLOYEE_SCAN") notices.push(`<div class="success-box">${ic("check")}<div><b>Approved by ${esc(r.reviewed_by || "a manager")}.</b><p>Review note: ${esc(r.review_note || "—")}</p></div></div>`);
      if (r.verification_status === "REJECTED") notices.push(`<div class="warn-box">${ic("alert")}<div><b>Rejected by ${esc(r.reviewed_by || "a manager")}.</b><p>Review note: ${esc(r.review_note || "—")}</p></div></div>`);
      detailBox.innerHTML = `<div class="card">
        <div class="card-head">
          <div><div class="eyebrow">EMPLOYEE-SCANNED SCHEDULE · SCAN #${r.id}</div>
            <div class="card-title">${esc(r.employee.name)} <span class="muted small">@${esc(r.employee.username)}</span></div>
            <div class="card-sub">Printed name: ${esc(r.matched_name || "—")} · ${esc(r.source_type)} · ${esc(r.filename || "")} · scanned ${stampText(r.created)}</div></div>
          <div class="scan-badges">${scanBadge(r.status)} ${scanBadge(r.verification_status)} ${scanBadge(r.comparison_status)}</div>
        </div>
        <div class="card-body grid">
          ${notices.join("")}
          ${editing ? scanEditFormHtml(r.entries || []) : scanEntriesTableHtml(r.entries || [], true)}
          ${canDecide ? `<div class="field"><label for="srNote">Review note (optional)</label><textarea id="srNote" rows="2" maxlength="300" placeholder="Reason or note for the employee">${esc(r.review_note || "")}</textarea></div>` : ""}
          ${canDecide ? `<div class="form-actions scan-actions">
            ${r.status !== "APPROVED" ? `<button type="button" class="btn primary" id="srApprove">${ic("check")} ${editing ? "Approve with Corrections" : "Approve and Publish to Official"}</button>` : ""}
            ${r.status !== "APPROVED" && r.status !== "REJECTED" ? `<button type="button" class="btn danger-soft" id="srReject">${ic("x")} Reject</button>` : ""}
            ${!editing ? `<button type="button" class="btn ghost" id="srEdit">${ic("edit")} Edit Entries</button>` : `<button type="button" class="btn ghost" id="srCancelEdit">Cancel edit</button><button type="button" class="btn soft" id="srSave">${ic("check")} Save Corrections</button>`}
            <button type="button" class="btn ghost" id="srClose">Back to list</button>
          </div>` : `<div class="form-actions"><button type="button" class="btn ghost" id="srClose">Back to list</button></div>`}
          ${(r.audit || []).length ? `<div class="card card-pad"><b>Audit trail</b><div class="scan-audit">${r.audit.map(a => `<div><span class="muted tiny">${stampText(a.created)}</span> · <b>${esc(a.action)}</b> by ${esc(a.actor)} ${a.details ? "— " + esc(a.details) : ""}</div>`).join("")}</div></div>` : ""}
        </div>
      </div>`;
      if (editing) scanBindEdit(detailBox);
      const closeBtn = $("#srClose", detailBox);
      if (closeBtn) closeBtn.onclick = () => { current = null; editing = false; detailBox.innerHTML = ""; };
      const editBtn = $("#srEdit", detailBox), cancelEdit = $("#srCancelEdit", detailBox), saveBtn = $("#srSave", detailBox),
        approveBtn = $("#srApprove", detailBox), rejectBtn = $("#srReject", detailBox);
      if (editBtn) editBtn.onclick = () => { editing = true; drawDetail(); };
      if (cancelEdit) cancelEdit.onclick = () => { editing = false; drawDetail(); };
      const act = async (action, entries) => {
        const note = ($("#srNote", detailBox) || {}).value || "";
        try {
          current = await call("scan/review", { id: r.id, action, note, ...(entries ? { entries } : {}) });
          editing = false;
          toast(action === "approve" ? "Scan approved and applied to the official schedule." : action === "reject" ? "Scan rejected." : "Corrections saved.", "success");
          drawDetail(); loadList();
        } catch (e) { toast(e.message, "error"); }
      };
      if (saveBtn) saveBtn.onclick = () => act("save", scanCollectEntries(detailBox));
      if (approveBtn) approveBtn.onclick = async () => {
        const entries = editing ? scanCollectEntries(detailBox) : null;
        const ok = await confirmDialog({
          title: "Approve this scanned schedule?",
          message: "The employee's scanned duty will be written into the official schedule. New or changed shifts are recorded as revisions, the employee is notified, and salary and cutoff estimates will use the official schedule.",
          confirmLabel: "Approve and publish"
        });
        if (ok) await act("approve", entries);
      };
      if (rejectBtn) rejectBtn.onclick = async () => {
        const ok = await confirmDialog({
          title: "Reject this scan?",
          message: "The employee will see that the scan was rejected. The official schedule is not changed.",
          confirmLabel: "Reject scan", danger: true
        });
        if (ok) await act("reject", null);
      };
    };

    drawTop();
    await loadList();
  });
}

/* My Work Schedule: show the employee's own submitted scans without touching official shifts. */
async function loadMyScans(host) {
  const box = host ? host.querySelector("#myScans") : null;
  if (!box || !me || me.role !== "employee") return;
  try {
    const list = (await call("scan/history")).filter(s => s.status !== "PREVIEW").slice(0, 5);
    if (!list.length) { box.innerHTML = ""; return; }
    box.innerHTML = `<div class="card">
      <div class="card-head"><div><div class="card-title">My Scanned Schedules</div><div class="card-sub">Personal scans from Scan My Schedule. Only manager-approved scans change the official schedule or salary.</div></div><a class="btn soft sm" href="#scan">${ic("camera")} Scan My Schedule</a></div>
      <div class="card-body grid">${list.map(s => `<div class="scan-hist-item">
        <div class="scan-hist-head">
          <div><b>${esc(s.filename || "Schedule")}</b>
            <div class="muted tiny">Scanned ${stampText(s.created)} · ${s.entries_count} entr${s.entries_count === 1 ? "y" : "ies"}</div></div>
          <div class="scan-badges">${scanBadge(s.verification_status)}${s.comparison_status && s.comparison_status !== "NO_OFFICIAL_SCHEDULE" ? " " + scanBadge(s.comparison_status) : ""}</div>
        </div>
        ${scanEntriesTableHtml(s.entries || [], true)}
      </div>`).join("")}</div>
    </div>`;
  } catch (e) { box.innerHTML = ""; }
}
