"""Role-specific dashboard summaries."""
from datetime import date, timedelta
from . import db, reader, salary
from .notices import notify

SHIFT_COLS = 'day, start, "end", off, station, break_minutes, break_text, revision, published_at'


def _recent_notes(c, uid, limit=5):
    return [dict(r) for r in c.execute(
        "SELECT id, text, type, read, created FROM notes WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, limit))]


def _unread(c, uid):
    return c.execute("SELECT COUNT(*) FROM notes WHERE user_id=? AND read=0", (uid,)).fetchone()[0]


def _remind(c, uid):
    """Create an upcoming-duty reminder when a published shift is close. One reminder per shift."""
    try:
        hours = max(1, int(db.setting(c, "reminder_hours", "24")))
    except ValueError:
        hours = 24
    today = date.today()
    limit = (today + timedelta(days=max(1, (hours + 23) // 24))).isoformat()
    nxt = c.execute(
        f'SELECT {SHIFT_COLS} FROM shifts WHERE user_id=? AND day>=? AND day<=? AND off=0 ORDER BY day',
        (uid, today.isoformat(), limit)).fetchone()
    if not nxt:
        return
    marker = f"Upcoming duty on {nxt['day']}"
    if c.execute("SELECT 1 FROM notes WHERE user_id=? AND type='reminder' AND text LIKE ?",
                 (uid, marker + "%")).fetchone():
        return
    times = f"{nxt['start']}-{nxt['end']}" if nxt["start"] and nxt["end"] else "time not listed"
    notify(c, uid, f"{marker}: {times}.", "reminder")


def _employee(c, user, need):
    uid = user["id"]
    _remind(c, uid)
    today = date.today().isoformat()
    month = today[:7]
    half = 1 if date.today().day <= 15 else 2
    upcoming = [dict(r) for r in c.execute(
        f'SELECT {SHIFT_COLS} FROM shifts WHERE user_id=? AND day>=? ORDER BY day LIMIT 14', (uid, today))]
    by_day = {s["day"]: s for s in upcoming}
    next_shift = next((s for s in upcoming if not s["off"]), None)
    pending = c.execute("SELECT COUNT(*) FROM overtime WHERE user_id=? AND status='pending'", (uid,)).fetchone()[0]
    approved = c.execute("SELECT COUNT(*) FROM overtime WHERE user_id=? AND status='approved'", (uid,)).fetchone()[0]
    est = salary.salary(c, uid, month, half, need)
    return {
        "role": "employee", "today": today, "today_shift": by_day.get(today),
        "next": next_shift, "upcoming": upcoming,
        "cutoff": {"month": month, "half": half, "label": "1st to 15th" if half == 1 else "16th to end of month"},
        "salary": est, "pending_requests": pending, "approved_requests": approved,
        "unread": _unread(c, uid), "notes": _recent_notes(c, uid),
        "announcement": db.setting(c, "announcement", ""),
    }


def _manager(c, user):
    counts = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) AS n FROM overtime GROUP BY status")}
    pending = [dict(r) for r in c.execute(
        "SELECT o.*, u.name AS employee_name, u.username FROM overtime o JOIN users u ON u.id=o.user_id "
        "WHERE o.status='pending' ORDER BY o.id DESC LIMIT 20")]
    approvals = [dict(r) for r in c.execute(
        "SELECT a.id, a.overtime_id, a.manager_name, a.decision, a.ref, a.created, u.name AS employee_name, o.day "
        "FROM overtime_approvals a JOIN overtime o ON o.id=a.overtime_id JOIN users u ON u.id=o.user_id "
        "ORDER BY a.id DESC LIMIT 6")]
    employees = c.execute("SELECT COUNT(*) FROM users WHERE role='employee' AND active=1").fetchone()[0]
    return {
        "role": "manager", "pending_count": counts.get("pending", 0), "pending": pending,
        "approved_count": counts.get("approved", 0), "rejected_count": counts.get("rejected", 0),
        "employees": employees, "recent_approvals": approvals,
        "unread": _unread(c, user["id"]), "notes": _recent_notes(c, user["id"]),
        "announcement": db.setting(c, "announcement", ""),
    }


def _admin(c, user):
    counts = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) AS n FROM overtime GROUP BY status")}
    pending_drafts = []
    for r in c.execute("SELECT id, filename, uploaded_by, created, rows FROM drafts WHERE published=0 ORDER BY id DESC LIMIT 6"):
        try:
            n = len(__import__("json").loads(r["rows"]))
        except ValueError:
            n = 0
        pending_drafts.append({"id": r["id"], "filename": r["filename"], "created": r["created"], "rows": n})
    logs = [dict(r) for r in c.execute(
        "SELECT l.id, l.created, l.action, l.details, COALESCE(u.name,'System') AS name "
        "FROM logs l LEFT JOIN users u ON u.id=l.user_id ORDER BY l.id DESC LIMIT 8")]
    return {
        "role": "admin",
        "employees_total": c.execute("SELECT COUNT(*) FROM users WHERE role='employee'").fetchone()[0],
        "employees_active": c.execute("SELECT COUNT(*) FROM users WHERE role='employee' AND active=1").fetchone()[0],
        "managers": c.execute("SELECT COUNT(*) FROM users WHERE role='manager' AND active=1").fetchone()[0],
        "published_schedules": c.execute("SELECT COUNT(*) FROM publications").fetchone()[0],
        "pending_reviews": c.execute("SELECT COUNT(*) FROM drafts WHERE published=0").fetchone()[0],
        "pending_overtime": counts.get("pending", 0),
        "approved_overtime": counts.get("approved", 0),
        "rejected_overtime": counts.get("rejected", 0),
        "ocr_configured": reader.key_status()["configured"],
        "pending_drafts": pending_drafts, "recent_logs": logs,
        "unread": _unread(c, user["id"]), "notes": _recent_notes(c, user["id"]),
    }


def route(c, method, path, query, body, user, need):
    if path != "/api/dashboard" or method != "GET":
        return None
    if user["role"] == "employee":
        return _employee(c, user, need)
    if user["role"] == "manager":
        return _manager(c, user)
    return _admin(c, user)
