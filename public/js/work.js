/* Overtime requests (employee view) and notifications (all roles). */
"use strict";

function noteIcon(type) {
  return ({ schedule_new: "calendar", schedule_update: "refresh", schedule_cancelled: "calendar", reminder: "clock", approval_required: "pen", ot_submitted: "send", ot_approved: "check", ot_rejected: "x", announcement: "bell" }[type] || "bell");
}
function noteTone(type) {
  return ({ ot_approved: "green", ot_rejected: "red", approval_required: "amber", reminder: "amber", announcement: "violet", schedule_update: "amber" }[type] || "blue");
}
function noteItemHtml(n, interactive = false) {
  return `<div class="list-item">
    ${!n.read ? '<span class="unread-dot" aria-label="Unread"></span>' : ""}
    <div class="list-icon ${noteTone(n.type)}">${ic(noteIcon(n.type))}</div>
    <div class="list-body">
      <b>${esc(n.text)}</b>
      <div class="list-meta"><span>${stampText(n.created)}</span>${!n.read && interactive ? `<button type="button" class="btn ghost sm" data-read="${n.id}">Mark read</button>` : ""}</div>
    </div>
  </div>`;
}

function otCard(o, { showEmployee = false, actions = "" } = {}) {
  const status = o.status;
  const extStart = o.ext_start || o.old_end;
  const decidedLabel = status === "approved" ? "Approved" : status === "rejected" ? "Rejected" : status === "cancelled" ? "Cancelled" : "";
  return `<article class="req-card ${esc(status)}">
    <div class="req-head">
      <div><b>${showEmployee ? esc(o.employee_name || o.name) + " · " : ""}${esc(o.day)}</b>${o.ref ? `<div class="muted tiny">Ref ${esc(o.ref)}</div>` : ""}</div>
      <div>${badge(status)}</div>
    </div>
    <div class="req-meta">
      <span>${ic("clock")} Original: ${fmtTime(o.start)} – ${fmtTime(o.old_end)}</span>
      <span>${ic("plus")} Requested extension: ${fmtTime(extStart)} – ${fmtTime(o.new_end)}</span>
      <span><b>${hoursText(o.minutes)} h</b> additional</span>
      <span>Submitted ${stampText(o.created)}</span>
    </div>
    <div class="req-reason"><b>Reason:</b> ${esc(o.reason)}</div>
    ${o.remarks ? `<div class="req-reason"><b>${status === "rejected" ? "Rejection reason" : "Manager remarks"}:</b> ${esc(o.remarks)}</div>` : ""}
    ${decidedLabel && decidedLabel !== "Cancelled" ? `<div class="req-meta"><span>${decidedLabel} by <b>${esc(o.manager_name || o.manager || "Manager")}</b></span><span>${stampText(o.decided)}</span></div>` : ""}
    ${o.signature ? `<div class="req-sign"><img class="sig-img" src="${esc(o.signature)}" alt="Manager's drawn signature"><div class="muted tiny">Digital approval record${o.manager_name ? " · " + esc(o.manager_name) : ""}</div></div>` : ""}
    ${actions}
  </article>`;
}

function overtimePage() {
  page("Overtime Requests", "", async host => {
    const [shifts, list] = await Promise.all([call("shifts"), call("overtime")]);
    const today = todayISO();
    const duties = shifts.filter(s => !s.off && s.start && s.end);
    const upcoming = duties.filter(s => s.day >= today).sort((a, b) => a.day.localeCompare(b.day));
    const past = duties.filter(s => s.day < today).sort((a, b) => b.day.localeCompare(a.day));
    const options = [...upcoming, ...past.slice(0, 30)];
    const byDay = Object.fromEntries(duties.map(s => [s.day, s]));
    const defaultDay = (upcoming[0] || options[0] || {}).day || "";

    const formHtml = options.length
      ? `<form id="otForm" class="form-stack">
          <div class="field"><label for="otDay">Scheduled date <span class="req">*</span></label>
            <select id="otDay" required>${options.map(s => `<option value="${s.day}" ${s.day === defaultDay ? "selected" : ""}>${daysLabel(s.day)} · ${shiftRange(s)}${s.revision > 1 ? " (revised)" : ""}</option>`).join("")}</select>
          </div>
          <div class="kv-box" id="otOrig"></div>
          <div class="form-grid">
            <div class="field"><label for="otStart">Extension start <span class="req">*</span></label><input id="otStart" type="time" required><span class="hint">Defaults to your shift end time.</span></div>
            <div class="field"><label for="otEnd">Extension end <span class="req">*</span></label><input id="otEnd" type="time" required></div>
          </div>
          <div class="kv-box" id="otCalc" aria-live="polite"></div>
          <div class="field"><label for="otReason">Reason for extension <span class="req">*</span></label>
            <textarea id="otReason" maxlength="300" required placeholder="Example: Cover the dinner rush because a teammate is absent."></textarea>
          </div>
          <div class="form-error" id="otErr" hidden></div>
          <div class="form-actions"><button class="btn primary" type="submit" id="otSubmit">${ic("send")} Submit request</button></div>
          <p class="note">Your request goes to a manager or MIC. It is not overtime until a manager approves it with a signature. Pending and rejected requests are never counted in salary estimates.</p>
        </form>`
      : emptyState("No published shift to extend", "An overtime request needs a published shift with a start and end time. Ask your administrator to publish or correct your schedule.", "calendar");

    host.innerHTML = `
      <div class="request-grid">
        <div class="card">
          <div class="card-head"><div><div class="card-title">Request Overtime or a Shift Extension</div><div class="card-sub">Ask to work longer after a published shift</div></div></div>
          <div class="card-body">${formHtml}</div>
        </div>
        <div class="grid">
          <div class="sched-toolbar"><div><div class="section-title">My Overtime Requests</div><div class="muted small">${list.length} request(s) in total</div></div></div>
          <div class="req-list" id="otList">${list.map(o => otCard(o, o.status === "pending" ? { actions: `<div class="form-actions"><button type="button" class="btn ghost sm" data-cancel="${o.id}">${ic("x")} Cancel request</button></div>` } : {})).join("") || emptyState("No requests yet", "Submit your first overtime request with the form on the left.", "send")}</div>
        </div>
      </div>`;

    $$("[data-cancel]", host).forEach(btn => {
      btn.onclick = async () => {
        const ok = await confirmDialog({ title: "Cancel this request?", message: "The request will be marked cancelled. You can submit a new request for the same date afterwards.", confirmLabel: "Cancel request", danger: true });
        if (!ok) return;
        try { await call("cancel", { id: Number(btn.dataset.cancel) }); toast("Request cancelled.", "success"); overtimePage(); }
        catch (e) { toast(e.message, "error"); }
      };
    });

    const form = $("#otForm", host);
    if (!form) return;
    const dayEl = $("#otDay", host), startEl = $("#otStart", host), endEl = $("#otEnd", host);
    const origEl = $("#otOrig", host), calcEl = $("#otCalc", host), submitEl = $("#otSubmit", host), errEl = $("#otErr", host);

    const describeShift = () => {
      const s = byDay[dayEl.value];
      if (!s) return;
      origEl.innerHTML = `<b>Original shift: ${fmtTime(s.start)} – ${fmtTime(s.end)}</b><span>${daysLabel(s.day)} · ${hoursText(spanMin(s.start, s.end))} scheduled hours${s.revision > 1 ? " · revised schedule" : ""}</span>`;
    };
    const recalc = () => {
      const s = byDay[dayEl.value];
      if (!s) return;
      const start = startEl.value, end = endEl.value;
      if (!start || !end) {
        calcEl.innerHTML = `<b>0 additional hours</b><span>Enter the extension start and end time to calculate the extra hours.</span>`;
        submitEl.disabled = true;
        return;
      }
      const extra = spanMin(start, end);
      const gap = spanMin(s.end, start);
      const total = spanMin(s.start, s.end) + gap + extra;
      let problem = "";
      if (gap > 480) problem = "The extension must start within 8 hours after your shift ends.";
      else if (extra <= 0 || extra > 480) problem = "The extension must be from 1 minute up to 8 hours.";
      else if (total >= 1440) problem = "The shift plus extension cannot be 24 hours or longer.";
      submitEl.disabled = !!problem;
      calcEl.innerHTML = `<b>${hoursText(extra)} additional hour${extra === 60 ? "" : "s"}</b><span>${problem ? esc(problem) : `New shift end: ${fmtTime(end)} · total shift ${hoursText(total)} h from ${fmtTime(s.start)}`}</span>`;
    };
    const resetForm = () => {
      const s = byDay[dayEl.value];
      if (!s) return;
      startEl.value = s.end;
      endEl.value = "";
      describeShift();
      recalc();
    };
    dayEl.onchange = resetForm;
    startEl.oninput = recalc;
    endEl.oninput = recalc;
    resetForm();

    form.onsubmit = async e => {
      e.preventDefault();
      errEl.hidden = true;
      const payload = { day: dayEl.value, ext_start: startEl.value, ext_end: endEl.value, reason: $("#otReason", host).value.trim() };
      if (!payload.reason) { errEl.textContent = "Enter a reason for the extension."; errEl.hidden = false; return; }
      submitEl.disabled = true;
      try {
        const r = await call("overtime", payload);
        toast(`Request ${r.ref} submitted. A manager will review it.`, "success");
        overtimePage();
      } catch (err) {
        errEl.textContent = err.message;
        errEl.hidden = false;
        submitEl.disabled = false;
      }
    };
  });
}

function notesPage() {
  page("Notifications", "", async host => {
    let filter = "all";
    const list = await call("notes");
    const draw = () => {
      const unread = list.filter(n => !n.read).length;
      const shown = filter === "unread" ? list.filter(n => !n.read) : list;
      host.innerHTML = `
        <div class="sched-toolbar">
          <div class="seg" role="group" aria-label="Filter notifications">
            <button type="button" data-filter="all" class="${filter === "all" ? "active" : ""}">All (${list.length})</button>
            <button type="button" data-filter="unread" class="${filter === "unread" ? "active" : ""}">Unread (${unread})</button>
          </div>
          <button type="button" class="btn ghost sm" id="readAll" ${unread ? "" : "disabled"}>${ic("check")} Mark all as read</button>
        </div>
        <div class="card card-pad">
          <div class="list">${shown.map(n => noteItemHtml(n, true)).join("") || emptyState(filter === "unread" ? "No unread notifications" : "No notifications yet", "Schedule updates, overtime decisions and announcements will appear here.", "bell")}</div>
        </div>`;
      $$("[data-filter]", host).forEach(b => { b.onclick = () => { filter = b.dataset.filter; draw(); }; });
      const allBtn = $("#readAll", host);
      if (allBtn) allBtn.onclick = async () => {
        try {
          await call("notes", {});
          list.forEach(n => { n.read = 1; });
          toast("All notifications marked as read.", "success");
          refreshUnread();
          draw();
        } catch (e) { toast(e.message, "error"); }
      };
      $$("[data-read]", host).forEach(b => {
        b.onclick = async () => {
          const id = Number(b.dataset.read);
          try {
            await call("notes", { id });
            const item = list.find(n => n.id === id);
            if (item) item.read = 1;
            refreshUnread();
            draw();
          } catch (e) { toast(e.message, "error"); }
        };
      });
    };
    draw();
  });
}
