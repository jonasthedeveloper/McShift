"""Notifications, system settings and the activity log."""
import os
from datetime import datetime, timezone
from . import db, reader
from .http_util import Fail


def notify(c, uid, text, kind="general"):
    c.execute("INSERT INTO notes(user_id, text, type) VALUES(?,?,?)", (uid, text, kind))


def _notes(c, uid, limit=100):
    return [dict(r) for r in c.execute(
        "SELECT id, text, type, read, created FROM notes WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, limit))]


def _unread(c, uid):
    return c.execute("SELECT COUNT(*) FROM notes WHERE user_id=? AND read=0", (uid,)).fetchone()[0]


def _settings(c):
    row = c.execute("SELECT value FROM settings WHERE key='ocr_configured'").fetchone()
    return {
        "org_name": db.setting(c, "org_name", "McShift"),
        "announcement": db.setting(c, "announcement", ""),
        "announcement_at": db.setting(c, "announcement_at", ""),
        "reminder_hours": db.setting(c, "reminder_hours", "24"),
        "ocr_configured": reader.key_status()["configured"],
        "ocr_key_state": reader.key_status()["state"],
        "ocr_model": os.environ.get("OCR_MODEL", "").strip() or reader.DEFAULT_MODEL,
        "demo": db.setting(c, "demo", "0") == "1",
    }


def route(c, method, path, query, body, user, need):
    if path == "/api/notes":
        if method == "GET":
            return _notes(c, user["id"])
        need(method == "POST", 405, "Method not allowed.")
        if body.get("id") is not None:
            c.execute("UPDATE notes SET read=1 WHERE id=? AND user_id=?", (body.get("id"), user["id"]))
        else:
            c.execute("UPDATE notes SET read=1 WHERE user_id=? AND read=0", (user["id"],))
        return {"ok": True, "unread": _unread(c, user["id"])}

    if path == "/api/settings":
        if method == "GET":
            return _settings(c)
        need(method == "POST", 405, "Method not allowed.")
        need(user["role"] == "admin", 403, "Administrators only.")
        org = " ".join(str(body.get("org_name", db.setting(c, "org_name", "McShift"))).split())[:60] or "McShift"
        try:
            hours = int(body.get("reminder_hours", db.setting(c, "reminder_hours", "24")))
        except (TypeError, ValueError):
            hours = 0
        need(1 <= hours <= 168, 400, "Reminder lead time must be 1 to 168 hours.")
        changes = []
        if org != db.setting(c, "org_name", "McShift"):
            db.set_setting(c, "org_name", org)
            changes.append(f"organization name -> {org}")
        if hours != int(db.setting(c, "reminder_hours", "24") or 24):
            db.set_setting(c, "reminder_hours", str(hours))
            changes.append(f"reminder lead time -> {hours}h")
        announcement = " ".join(str(body.get("announcement", "")).split())[:500] if "announcement" in body else db.setting(c, "announcement", "")
        if "announcement" in body and announcement != db.setting(c, "announcement", ""):
            db.set_setting(c, "announcement", announcement)
            if announcement:
                db.set_setting(c, "announcement_at", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
                sent = 0
                for row in c.execute("SELECT id FROM users WHERE active=1 AND role IN ('employee','manager')").fetchall():
                    notify(c, row["id"], f"Announcement from the administrator: {announcement}", "announcement")
                    sent += 1
                changes.append(f"announcement sent to {sent} account(s)")
                db.log(c, user["id"], "Posted announcement", announcement)
            else:
                db.set_setting(c, "announcement_at", "")
                changes.append("announcement cleared")
                db.log(c, user["id"], "Cleared announcement")
        if changes:
            db.log(c, user["id"], "Updated system settings", "; ".join(changes))
        return {"ok": True, "settings": _settings(c)}

    if path == "/api/ocr/test" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        try:
            result = reader.check_connection()
        except ValueError as e:
            db.log(c, user["id"], "AI connection check failed", str(e)[:180])
            raise Fail(400, str(e))
        db.log(c, user["id"], "AI connection check passed", f"model {result.get('model')}")
        return result

    if path == "/api/logs" and method == "GET":
        need(user["role"] == "admin", 403, "Administrators only.")
        try:
            limit = max(1, min(500, int(query.get("limit", 300))))
        except (TypeError, ValueError):
            limit = 300
        rows = c.execute(
            "SELECT l.id, l.created, l.action, l.details, COALESCE(u.username,'system') AS username, "
            "COALESCE(u.name,'System') AS name FROM logs l LEFT JOIN users u ON u.id=l.user_id "
            "ORDER BY l.id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    return None
