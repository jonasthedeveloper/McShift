/* Employee pages: dashboard, schedule views, salary, profile and shared settings. */
"use strict";

const empState = {
  view: "month",
  selected: todayISO(),
  week: startOfWeek(todayISO()),
  month: todayISO().slice(0, 7)
};

function initialsOf(name) {
  return String(name || "?").trim().split(/\s+/).map(w => w[0]).slice(0, 2).join("").toUpperCase() || "?";
}

/* Station and break labels from a published shift (never invented when absent). */
function breakNote(s) {
  if (!s) return "";
  if (s.break_minutes !== null && s.break_minutes !== undefined && Number(s.break_minutes) > 0) return `Break ${s.break_minutes} min`;
  if (s.break_text) return `Break ${s.break_text}`;
  return "";
}
function stationBreakNote(s) {
  if (!s) return "";
  return [s.station ? `Station ${s.station}` : "", breakNote(s)].filter(Boolean).join(" · ");
}
/* One line per station assignment when a day has more than one block. */
function blockLines(s) {
  const blocks = Array.isArray(s && s.blocks) ? s.blocks : [];
  if (blocks.length < 2) return [];
  return blocks.map(b => `${fmtTime(b.start)}–${b.end ? fmtTime(b.end) : "?"} ${b.station || ""}${b.station_name ? " · " + b.station_name : ""}`.trim());
}

/* ---------- Dashboard ---------- */
function empDashboard() {
  page("Employee Dashboard", "", async host => {
    const d = await call("dashboard");
    const first = String(me.name || "").split(" ")[0] || "there";
    const hour = new Date().getHours();
    const greet = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
    const t = d.today_shift;
    let today;
    if (!t) {
      today = `<div class="hero-empty">${ic("calendar")}<div><b>No shift published for today</b><p>No schedule has been published for this date.</p></div></div>`;
    } else if (t.off) {
      today = `<div class="hero-empty">${ic("coffee")}<div><b>Rest day</b><p>No shift is scheduled for today. Enjoy your day off.</p></div></div>`;
    } else {
      today = `<div class="hero-shift">
        <div><span class="hero-label">Today's shift</span>
          <div class="hero-time">${shiftRange(t)}</div>
          ${t.station ? `<div class="hero-meta"><b>Station: ${esc(t.station)}</b></div>` : ""}
          ${blockLines(t).map(l => `<div class="hero-meta">${esc(l)}</div>`).join("")}
          <div class="hero-meta">${t.end ? hoursText(spanMin(t.start, t.end)) + " scheduled hours" : "End time not listed"}${breakNote(t) ? " · " + esc(breakNote(t)) : ""}${t.revision > 1 ? " · Revised" : ""}</div>
        </div>
        <a class="btn light" href="#schedule">View schedule</a>
      </div>`;
    }

    const upcomingHtml = (d.upcoming || []).slice(0, 6).map(s => {
      const rest = !!s.off;
      return `<div class="list-item">
        <div class="list-icon ${rest ? "gray" : "blue"}">${ic(rest ? "coffee" : "clock")}</div>
        <div class="list-body"><b>${daysLabel(s.day)}</b><p>${rest ? "Rest day" : shiftRange(s)}${s.station ? " · " + esc(s.station) : ""}${s.revision > 1 ? " · Revised" : ""}</p></div>
        ${s.day === d.today ? badge("blue", "Today") : ""}
      </div>`;
    }).join("");

    const notesHtml = (d.notes || []).map(n => noteItemHtml(n, false)).join("");
    const sal = d.salary;
    const nxt = d.next;
    const nextWhen = nxt ? (nxt.day === d.today ? "Today" : nxt.day === addDays(d.today, 1) ? "Tomorrow" : "Scheduled") : "";

    host.innerHTML = `
      ${d.announcement ? `<div class="info-box">${ic("bell")}<div><b>Announcement</b><p>${esc(d.announcement)}</p></div></div>` : ""}
      <section class="hero">
        <div class="hero-top">
          <div><div class="hero-greeting">${esc(greet)}, ${esc(first)}</div><div class="hero-date">${fmtDayLong(d.today)}</div></div>
          <div class="quick-actions">
            <a class="btn light" href="#scan">${ic("camera")} Scan My Schedule</a>
            <a class="btn ghost-side" href="#overtime">${ic("plus")} Request overtime</a>
            <a class="btn ghost-side" href="#salary">${ic("wallet")} Earnings</a>
          </div>
        </div>
        ${today}
      </section>

      <div class="stat-grid">
        ${statCard({ label: "Estimated earnings · " + (d.cutoff.half === 1 ? "1st cutoff" : "2nd cutoff"), value: money(sal.total), sub: `${esc(monthLabel(d.cutoff.month))} · estimate only`, icon: "wallet", tone: "red" })}
        ${statCard({ label: "Working hours", value: sal.scheduled_hours + " h", sub: "Scheduled shifts in this cutoff", icon: "clock", tone: "blue" })}
        ${statCard({ label: "Approved overtime", value: sal.approved_overtime_hours + " h", sub: `${d.approved_requests || 0} approved request(s)`, icon: "check", tone: "violet" })}
        ${statCard({ label: "Pending overtime", value: d.pending_requests, sub: d.pending_requests ? "Waiting for manager approval" : "Nothing waiting", icon: "send", tone: d.pending_requests ? "amber" : "gray" })}
      </div>

      <div class="grid cols-2-1">
        <div class="card">
          <div class="card-head"><div><div class="card-title">Upcoming Schedule</div><div class="card-sub">Next published shifts and rest days</div></div><a class="btn ghost sm" href="#schedule">Open calendar</a></div>
          <div class="card-body"><div class="list">${upcomingHtml || emptyState("No upcoming schedule", "Your schedule will appear here after an administrator publishes it.", "calendar")}</div></div>
        </div>
        <div class="grid">
          <div class="card">
            <div class="card-head"><div><div class="card-title">Next Shift</div></div></div>
            <div class="card-body">
              ${nxt ? `<div class="kv">
                ${infoRow("Date", fmtDate(nxt.day, { weekday: "long", month: "short", day: "numeric" }))}
                ${infoRow("Time in", fmtTime(nxt.start))}
                ${infoRow("Time out", nxt.end ? fmtTime(nxt.end) : "Not listed")}
                ${nxt.station ? infoRow("Station", esc(nxt.station)) : ""}
                ${blockLines(nxt).map(l => infoRow("Assignment", esc(l))).join("")}
                ${breakNote(nxt) ? infoRow("Break", esc(breakNote(nxt))) : ""}
                ${infoRow("Status", nextWhen)}
              </div>` : `<p class="muted small">No upcoming shift is published.</p>`}
            </div>
          </div>
          <div class="card">
            <div class="card-head"><div><div class="card-title">Recent Notifications</div></div><a class="btn ghost sm" href="#notes">View all</a></div>
            <div class="card-body"><div class="list">${notesHtml || `<p class="muted small">No notifications yet.</p>`}</div></div>
          </div>
        </div>
      </div>`;
  });
}

/* ---------- Schedule (daily / weekly / monthly) ---------- */
function renderScheduler(host, shifts, st) {
  const today = todayISO();
  const pad2 = pad;
  let label = "", body = "";

  if (st.view === "daily") {
    label = fmtDate(st.selected, { weekday: "long", month: "long", day: "numeric", year: "numeric" });
    const s = shifts[st.selected];
    let inner;
    if (!s) {
      inner = emptyState("No schedule published", "No shift or rest day is published for this date.", "calendar");
    } else if (s.off) {
      inner = `<div class="day-big">
        <div class="day-big-date"><b>${parseISO(st.selected).getDate()}</b><span>${fmtDate(st.selected, { weekday: "short" })}</span></div>
        <div class="day-big-info"><span class="eyebrow">Rest day</span><div class="day-big-time">No shift scheduled</div>
          <p class="muted small">This day is marked OFF on the published schedule.${s.revision > 1 ? " This entry was revised." : ""}</p></div>
      </div>`;
    } else {
      inner = `<div class="day-big">
        <div class="day-big-date"><b>${parseISO(st.selected).getDate()}</b><span>${fmtDate(st.selected, { weekday: "short" })}</span></div>
        <div class="day-big-info">
          <span class="eyebrow">${st.selected === today ? "Today's shift" : "Scheduled shift"}</span>
          <div class="day-big-time">${fmtTime(s.start)} – ${s.end ? fmtTime(s.end) : "(end not listed)"}</div>
          <div class="req-meta">
            <span>Date ${fmtDate(s.day, { weekday: "short", month: "short", day: "numeric", year: "numeric" })}</span>
            <span>Time in ${fmtTime(s.start)}</span>
            <span>Time out ${s.end ? fmtTime(s.end) : "not listed"}</span>
            <span>${s.end ? hoursText(spanMin(s.start, s.end)) + " scheduled hours" : "Duration not counted"}</span>
            ${s.station ? `<span>Station <b>${esc(s.station)}</b></span>` : ""}
            ${breakNote(s) ? `<span>${esc(breakNote(s))}</span>` : ""}
            ${s.revision > 1 ? `<span>${badge("amber", "Revised")}</span>` : ""}
          </div>
          ${blockLines(s).length ? `<div class="req-meta block-lines">${blockLines(s).map(l => `<span><b>${esc(l)}</b></span>`).join("")}</div>` : ""}
        </div>
      </div>`;
    }
    body = `<div class="card">${inner}</div>`;
  } else if (st.view === "weekly") {
    const start = st.week, end = addDays(start, 6);
    label = `${fmtDate(start, { month: "short", day: "numeric" })} – ${fmtDate(end, { month: "short", day: "numeric", year: "numeric" })}`;
    let total = 0, duty = 0, rest = 0;
    const cells = [];
    for (let i = 0; i < 7; i++) {
      const day = addDays(start, i);
      const s = shifts[day];
      let pill;
      if (!s) pill = `<span class="pill none">No schedule</span>`;
      else if (s.off) { pill = `<span class="pill rest">${ic("coffee")} Rest day</span>`; rest++; }
      else { pill = `<span class="pill work">${ic("clock")} ${shiftRangeShort(s)}</span>`; duty++; if (s.end) total += spanMin(s.start, s.end); }
      cells.push(`<button type="button" class="day-card ${day === today ? "today" : ""} ${day === st.selected ? "selected" : ""}" data-day="${day}" aria-label="Open ${day}">
        <div class="day-card-head"><b>${fmtDate(day, { weekday: "short" })}</b><span>${fmtDate(day, { month: "short", day: "numeric" })}</span></div>
        ${pill}
        <div class="hrs">${s && !s.off ? (s.end ? hoursText(spanMin(s.start, s.end)) + " h" : "End not listed") + (stationBreakNote(s) ? " · " + esc(stationBreakNote(s)) : "") : ""}${s && s.revision > 1 ? " · Revised" : ""}</div>
      </button>`);
    }
    body = `<div class="week-grid">${cells.join("")}</div>
      <div class="cal-foot card"><span><b>${duty}</b> work day(s) · <b>${rest}</b> rest day(s)</span><span><b>${hoursText(total)}</b> working hours this week</span></div>`;
  } else {
    label = monthLabel(st.month);
    const [y, m] = st.month.split("-").map(Number);
    const firstDow = new Date(y, m - 1, 1).getDay();
    const daysInMonth = new Date(y, m, 0).getDate();
    const dows = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map(d => `<div class="cal-dow">${d}</div>`).join("");
    const cells = [];
    for (let i = 0; i < firstDow; i++) cells.push('<div class="cal-day blank" aria-hidden="true"></div>');
    let duty = 0, rest = 0, total = 0;
    for (let d = 1; d <= daysInMonth; d++) {
      const day = `${st.month}-${pad2(d)}`;
      const s = shifts[day];
      let pill = `<span class="pill none cal-shift">—</span>`;
      if (s) {
        if (s.off) { pill = `<span class="pill rest cal-shift">OFF</span>`; rest++; }
        else { pill = `<span class="pill work cal-shift">${shiftRangeShort(s)}</span>`; duty++; if (s.end) total += spanMin(s.start, s.end); }
      }
      cells.push(`<button type="button" class="cal-day ${day === today ? "today" : ""} ${day === st.selected ? "selected" : ""}" data-day="${day}" aria-label="Open ${day}">
        <span class="cal-num">${d}${s && s.revision > 1 ? "<small>Revised</small>" : ""}</span>${pill}
      </button>`);
    }
    const tail = (7 - ((firstDow + daysInMonth) % 7)) % 7;
    for (let i = 0; i < tail; i++) cells.push('<div class="cal-day blank" aria-hidden="true"></div>');
    body = `<div class="cal"><div class="cal-grid">${dows}${cells.join("")}</div>
      <div class="cal-foot"><span><b>${duty}</b> work day(s) · <b>${rest}</b> rest day(s)</span><span><b>${hoursText(total)}</b> working hours</span></div></div>`;
  }

  host.innerHTML = `
    <div class="sched-toolbar">
      <div class="seg" role="tablist" aria-label="Schedule view">
        ${["daily", "weekly", "monthly"].map(v => `<button type="button" role="tab" aria-selected="${st.view === v}" data-view="${v}" class="${st.view === v ? "active" : ""}">${v[0].toUpperCase() + v.slice(1)}</button>`).join("")}
      </div>
      <div class="period-nav">
        <button type="button" class="icon-btn" data-move="-1" aria-label="Previous period">${ic("left")}</button>
        <span class="period-label">${esc(label)}</span>
        <button type="button" class="icon-btn" data-move="1" aria-label="Next period">${ic("right")}</button>
        <button type="button" class="btn ghost sm" data-today>Today</button>
      </div>
    </div>
    ${body}`;

  $$("[data-view]", host).forEach(b => { b.onclick = () => { st.view = b.dataset.view; renderScheduler(host, shifts, st); }; });
  $$("[data-move]", host).forEach(b => {
    b.onclick = () => {
      const n = Number(b.dataset.move);
      if (st.view === "daily") st.selected = addDays(st.selected, n);
      else if (st.view === "weekly") st.week = addDays(st.week, n * 7);
      else st.month = addMonths(st.month, n);
      renderScheduler(host, shifts, st);
    };
  });
  $$("[data-today]", host).forEach(b => {
    b.onclick = () => { st.selected = today; st.week = startOfWeek(today); st.month = today.slice(0, 7); renderScheduler(host, shifts, st); };
  });
  $$("button[data-day]", host).forEach(b => {
    b.onclick = () => { st.selected = b.dataset.day; st.view = "daily"; renderScheduler(host, shifts, st); };
  });
}

function empSchedule() {
  page("My Work Schedule", "", async host => {
    const list = await call("shifts");
    const shifts = Object.fromEntries(list.map(s => [s.day, s]));
    host.innerHTML = `<div class="info-box">${ic("info")}<div>This is your published crew schedule. Work days, rest days and revised entries come from the schedule your administrator published. Use the time button in the top bar to switch between 12-hour and 24-hour time.</div></div>
      <div id="schedHost"></div>
      <div id="myScans" class="grid"></div>`;
    renderScheduler($("#schedHost", host), shifts, empState);
    loadMyScans(host);
  });
}

/* ---------- Salary ---------- */
function empSalary() {
  page("Earnings Overview", "", async host => {
    const now = todayISO();
    let month = now.slice(0, 7);
    let half = Number(now.slice(8, 10)) <= 15 ? 1 : 2;

    host.innerHTML = `
      <div class="toolbar">
        <label class="inline">Month <input type="month" id="salMonth" value="${month}" aria-label="Month"></label>
        <label class="inline">Cutoff
          <select id="salHalf" aria-label="Cutoff">
            <option value="1" ${half === 1 ? "selected" : ""}>1st – 15th</option>
            <option value="2" ${half === 2 ? "selected" : ""}>16th – end of month</option>
          </select>
        </label>
      </div>
      <div id="salOut" class="grid"></div>
      <div id="prevOut"></div>`;

    const previousCutoffs = (m, h) => {
      const out = [];
      let pm = m, ph = h;
      for (let i = 0; i < 2; i++) {
        if (ph === 1) { ph = 2; pm = addMonths(pm, -1); } else { ph = 1; }
        out.push({ month: pm, half: ph });
      }
      return out;
    };

    const render = async () => {
      const out = $("#salOut");
      out.innerHTML = loadingBlock();
      try {
        const s = await call("salary", { month, half });
        const label = half === 1 ? "1st cutoff (1st–15th)" : "2nd cutoff (16th–end of month)";
        const lineRows = s.lines.map(l => `<tr>
          <td class="nowrap">${fmtDate(l.day, { weekday: "short", month: "short", day: "numeric" })}</td>
          <td>${badge(l.type === "Overtime" ? "violet" : "blue", l.type)}${l.ref ? `<div class="muted tiny">${esc(l.ref)}</div>` : ""}</td>
          <td class="nowrap">${fmtTime(l.start)} – ${l.end ? fmtTime(l.end) : "(end not listed)"}</td>
          <td class="nowrap">${l.hours} h</td>
          <td class="nowrap">${l.rate ? rateMoney(l.rate) : "—"}</td>
          <td class="right nowrap">${l.amount === null ? `<span class="muted">Not priced</span>` : `<b>${money(l.amount)}</b>`}</td>
        </tr>`).join("");
        const warnings = [
          s.missing.length ? `<div class="warn-box">${ic("alert")}<div><b>${s.missing.length} shift(s) are not counted because the end time is missing.</b><p>${esc(s.missing.map(d => fmtDate(d)).join(", "))}. Ask your administrator to correct the schedule. Missing end times are never guessed.</p></div></div>` : "",
          s.unpriced ? `<div class="warn-box">${ic("alert")}<div><b>${s.unpriced} approved overtime hour(s) are not priced.</b><p>No overtime rate is set, so the hours are listed separately and no premium is added.</p></div></div>` : "",
          s.pending_overtime_hours ? `<div class="info-box">${ic("info")}<div><b>${s.pending_overtime_hours} pending overtime hour(s) are not counted.</b><p>Only approved overtime appears in the estimate.</p></div></div>` : ""
        ].join("");

        out.innerHTML = `
          <div class="grid cols-1-2">
            <div class="card card-pad salary-hero">
              <div class="salary-top">
                <div><span class="eyebrow">Estimated gross earnings · ${esc(label)}</span>
                  <div class="salary-amount">${money(s.total)}</div>
                  <div class="salary-caption">${fmtDate(s.from, { month: "long", day: "numeric" })} – ${fmtDate(s.to, { month: "long", day: "numeric", year: "numeric" })}</div>
                </div>
                ${badge("amber", "Estimate only")}
              </div>
              <div class="breakdown">
                <div class="brow"><span>Regular working hours (${s.scheduled_hours} h)</span><b>${money(s.scheduled_pay)}</b></div>
                <div class="brow"><span>Approved overtime (${s.approved_overtime_hours} h)</span><b>${s.has_overtime_rate ? money(s.overtime_pay) : (s.approved_overtime_hours ? "Not priced" : money(0))}</b></div>
                ${s.unpriced ? `<div class="brow"><span>Unpriced approved overtime</span><b>${s.unpriced} h</b></div>` : ""}
                <div class="brow"><span>Pending overtime (not counted)</span><b>${s.pending_overtime_hours} h</b></div>
                <div class="brow total"><span>Total estimated gross earnings</span><b>${money(s.total)}</b></div>
              </div>
              <p class="note">${esc(s.note)}<br>Configured rate: ${rateMoney(s.rate.hourly)} per hour · Overtime rate: ${s.rate.overtime ? rateMoney(s.rate.overtime) + " per hour" : "not set"}. Holiday pay, night differential, deductions and attendance are not included.</p>
            </div>
            <div class="grid">
              <div class="card">
                <div class="card-head"><div><div class="card-title">Earnings Breakdown</div><div class="card-sub">Based on published working hours and approved overtime</div></div></div>
                <div class="card-body grid">
                  ${warnings}
                  ${tableHtml(["Date", "Type", "Time", "Hours", "Rate", "Amount"], lineRows ? [lineRows] : [], "No scheduled hours or approved overtime in this cutoff.")}
                </div>
              </div>
            </div>
          </div>`;

        const prev = [];
        for (const c of previousCutoffs(month, half)) {
          try { prev.push({ ...c, data: await call("salary", { month: c.month, half: c.half }) }); } catch (e) { /* skip unavailable cutoff */ }
        }
        const prevOut = $("#prevOut");
        prevOut.innerHTML = prev.length ? `<div class="card card-pad grid">
          <div><div class="section-title">Cutoff History</div><p class="muted small">Estimated totals from earlier cutoffs. Select one to open its breakdown.</p></div>
          <div class="cutoff-cards">${prev.map(p => `<button type="button" class="cutoff-card" data-month="${p.month}" data-half="${p.half}">
            <small>${p.half === 1 ? "1st cutoff · 1st–15th" : "2nd cutoff · 16th–end"} · ${esc(monthLabel(p.month))}</small>
            <b>${money(p.data.total)}</b>
            <small>${p.data.scheduled_hours} h scheduled · ${p.data.approved_overtime_hours} h approved OT</small>
          </button>`).join("")}</div>
        </div>` : "";
        $$("#prevOut [data-month]", host).forEach(b => {
          b.onclick = () => {
            month = b.dataset.month; half = Number(b.dataset.half);
            $("#salMonth", host).value = month; $("#salHalf", host).value = String(half);
            render();
            window.scrollTo({ top: 0, behavior: "smooth" });
          };
        });
      } catch (e) {
        out.innerHTML = errorBlock(e.message);
      }
    };

    $("#salMonth", host).onchange = e => { month = e.target.value || month; render(); };
    $("#salHalf", host).onchange = e => { half = Number(e.target.value); render(); };
    render();
  });
}

/* ---------- Profile ---------- */
function empProfile() {
  page("Profile", "", async host => {
    host.innerHTML = `
      <div class="card card-pad">
        <div class="profile-head"><span class="avatar lg">${esc(initialsOf(me.name))}</span>
          <div><h2>${esc(me.name)}</h2><p class="muted">@${esc(me.username)} · ${badge(me.role, roleLabel(me.role))}</p></div></div>
      </div>
      <div class="grid cols-2">
        <div class="card">
          <div class="card-head"><div><div class="card-title">Display name</div><div class="card-sub">Shown on requests, notifications and approval records.</div></div></div>
          <div class="card-body">
            <form id="profForm" class="form-stack">
              <div class="field"><label for="profName">Full name</label><input id="profName" name="name" value="${esc(me.name)}" required minlength="2" maxlength="80"></div>
              <div class="form-actions"><button class="btn primary" type="submit">Save name</button></div>
              <p class="note">Schedules are matched to your account by an administrator. If your name on the printed schedule is different, tell your administrator.</p>
            </form>
          </div>
        </div>
        <div class="card">
          <div class="card-head"><div><div class="card-title">Account</div></div></div>
          <div class="card-body grid">
            <div class="kv">
              ${infoRow("Username", esc(me.username))}
              ${infoRow("Email", me.email ? esc(me.email) : `<span class="muted">Not set</span>`)}
              ${infoRow("Role", badge(me.role, roleLabel(me.role)))}
              ${infoRow("Employment Type", badge("blue", me.employment || "Full-Time"))}
              ${infoRow("Workspace", esc(brandOrg(appInfo.org_name)))}
              ${infoRow("Password", "Change it in Settings")}
            </div>
            <div class="form-actions"><a class="btn soft sm" href="#settings">${ic("settings")} Open settings</a></div>
          </div>
        </div>
      </div>`;
    $("#profForm", host).onsubmit = async e => {
      e.preventDefault();
      const name = $("#profName", host).value.trim();
      if (name.length < 2) return toast("Enter your full name.", "error");
      try {
        const r = await call("profile", { name });
        me.name = r.name;
        toast("Profile updated.", "success");
        empProfile();
      } catch (err) { toast(err.message, "error"); }
    };
  });
}

/* ---------- Settings (shared by employee, manager and admin) ---------- */
function settingsPreferenceHtml() {
  return `<div class="card">
    <div class="card-head"><div><div class="card-title">Time Display</div><div class="card-sub">Choose how shift times appear across McShift. Stored on this device.</div></div></div>
    <div class="card-body">
      <div class="settings-toggle" role="group" aria-label="Time format">
        <button type="button" data-fmt="12" class="${pref.h12 ? "active" : ""}">12-hour (6:00 AM)</button>
        <button type="button" data-fmt="24" class="${pref.h12 ? "" : "active"}">24-hour (06:00)</button>
      </div>
      <p class="note" style="margin-top:10px">Stored times stay in 24-hour form (HH:MM). Only the display changes.</p>
    </div>
  </div>`;
}

function passwordCardHtml() {
  return `<div class="card">
    <div class="card-head"><div><div class="card-title">Change Password</div><div class="card-sub">Use at least 10 characters. Other devices are signed out.</div></div></div>
    <div class="card-body">
      <form id="pwForm" class="form-stack">
        <div class="form-grid">
          <div class="field"><label for="pwOld">Current password</label><input id="pwOld" type="password" autocomplete="current-password" required></div>
          <div class="field"><label for="pwNew">New password (10+ characters)</label><input id="pwNew" type="password" autocomplete="new-password" minlength="10" required></div>
          <div class="field"><label for="pwNew2">Repeat new password</label><input id="pwNew2" type="password" autocomplete="new-password" minlength="10" required></div>
        </div>
        <div class="form-error" id="pwErr" hidden></div>
        <div class="form-actions"><button class="btn primary" type="submit">Update password</button><button class="btn ghost" type="button" id="pwOut">${ic("logout")} Sign out</button></div>
      </form>
    </div>
  </div>`;
}

function bindSettings(host) {
  $$("[data-fmt]", host).forEach(b => { b.onclick = () => setTimeFormat(b.dataset.fmt === "12"); });
  const form = $("#pwForm", host);
  if (form) {
    form.onsubmit = async e => {
      e.preventDefault();
      const err = $("#pwErr", host);
      err.hidden = true;
      const oldPw = $("#pwOld", host).value, newPw = $("#pwNew", host).value, again = $("#pwNew2", host).value;
      const fail = msg => { err.textContent = msg; err.hidden = false; };
      if (newPw.length < 10) return fail("The new password needs at least 10 characters.");
      if (newPw !== again) return fail("The two new passwords do not match.");
      if (newPw === oldPw) return fail("Use a different password from the current one.");
      try {
        await call("password", { old: oldPw, new: newPw });
        toast("Password updated.", "success");
        form.reset();
      } catch (ex) { fail(ex.message); }
    };
  }
  const out = $("#pwOut", host);
  if (out) out.onclick = () => doLogout();
}

function settingsPage(title = "Settings", extraHtml = "", wireExtra = null) {
  page(title, "", async host => {
    host.innerHTML = `${extraHtml}
      <div class="grid cols-2">${settingsPreferenceHtml()}${passwordCardHtml()}</div>
      <div class="info-box">${ic("info")}<div>Need to change your username, role or employment type? Ask an administrator. If you forgot your password, use <b>Forgot Password?</b> on the sign-in page, or ask an administrator to reset it.</div></div>`;
    bindSettings(host);
    if (wireExtra) wireExtra(host);
  });
}

function empSettings() { settingsPage("Settings"); }
function mgrSettings() {
  settingsPage("Settings", `<div class="card card-pad"><div class="profile-head"><span class="avatar lg">${esc(initialsOf(me.name))}</span><div><h2>${esc(me.name)}</h2><p class="muted">@${esc(me.username)} · MIC (Manager in Charge)</p></div></div></div>`);
}
