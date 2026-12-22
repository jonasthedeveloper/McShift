"""Overtime and shift extension requests, manager decisions, signatures and approval records."""
import base64
import binascii
import hashlib
import os
import uuid
from datetime import date
from . import db, schedule
from .notices import notify

MAX_SIG = 300_000


def _png_from_data_url(sig):
    if not isinstance(sig, str) or len(sig) > MAX_SIG:
        return None
    head, _, data = sig.partition(",")
    if head != "data:image/png;base64":
        return None
    try:
        raw = base64.b64decode(data, validate=True)
    except (ValueError, binascii.Error):
        return None
    return raw if raw.startswith(b"\x89PNG\r\n\x1a\n") else None


def _select():
    return ("SELECT o.*, u.name AS employee_name, u.name AS name, u.username, "
            "m.name AS manager_name, m.name AS manager FROM overtime o "
            "JOIN users u ON u.id=o.user_id LEFT JOIN users m ON m.id=o.manager_id ")


def _list(c, where="", args=()):
    return [dict(r) for r in c.execute(_select() + where + " ORDER BY o.id DESC", args)]


def route(c, method, path, query, body, user, need):
    uid, role = user["id"], user["role"]

    if path == "/api/overtime" and method == "GET":
        if role == "employee":
            return _list(c, "WHERE o.user_id=?", (uid,))
        need(role in ("manager", "admin"), 403, "Managers only.")
        return _list(c)

    if path == "/api/overtime" and method == "POST":
        need(role == "employee", 403, "Employees only.")
        day = str(body.get("day", "")).strip()
        reason = " ".join(str(body.get("reason", "")).split())[:300]
        try:
            day = date.fromisoformat(day).isoformat()
        except ValueError:
            need(False, 400, "Choose a valid date.")
        s = c.execute('SELECT * FROM shifts WHERE user_id=? AND day=? AND off=0', (uid, day)).fetchone()
        need(s and s["start"] and s["end"], 400, "That date has no published shift with a start and end time.")
        ext_start = schedule.normalize_time(body.get("ext_start") or body.get("start") or s["end"])
        ext_end = schedule.normalize_time(body.get("ext_end") or body.get("end"))
        need(reason, 400, "Enter a reason for the extension.")
        need(ext_start and ext_end, 400, "Enter a valid extension start and extension end time (HH:MM).")
        gap = schedule.span(s["end"], ext_start)
        extra = schedule.span(ext_start, ext_end)
        need(gap <= 480, 400, "The extension must start within 8 hours after your shift ends.")
        need(0 < extra <= 480, 400, "The extension must be from 1 minute up to 8 hours.")
        need(schedule.span(s["start"], s["end"]) + gap + extra < 1440, 400,
             "The shift plus extension cannot be 24 hours or longer.")
        need(not c.execute("SELECT 1 FROM overtime WHERE user_id=? AND day=? AND status IN('pending','approved')",
                           (uid, day)).fetchone(), 409, "You already have a pending or approved request for that date.")
        cur = c.execute(
            "INSERT INTO overtime(user_id, day, start, old_end, ext_start, new_end, minutes, reason) "
            "VALUES(?,?,?,?,?,?,?,?)", (uid, day, s["start"], s["end"], ext_start, ext_end, extra, reason))
        oid = cur.lastrowid
        ref = f"OT-{date.today().year}-{oid:05d}"
        c.execute("UPDATE overtime SET ref=? WHERE id=?", (ref, oid))
        hours = round(extra / 60, 2)
        for m in c.execute("SELECT id FROM users WHERE role='manager' AND active=1").fetchall():
            notify(c, m["id"],
                   f"Overtime approval needed: {user['name']} requested {hours} additional hour(s) on {day} "
                   f"({ext_start}-{ext_end}). Ref {ref}.", "approval_required")
        notify(c, uid, f"Your overtime request {ref} for {day} was submitted and is waiting for manager approval.",
               "ot_submitted")
        db.log(c, uid, "Submitted overtime request",
               f"{ref}: {day}, shift {s['start']}-{s['end']}, extension {ext_start}-{ext_end} ({hours}h). Reason: {reason}")
        return {"ok": True, "id": oid, "ref": ref}

    if path == "/api/cancel" and method == "POST":
        cur = c.execute(
            "UPDATE overtime SET status='cancelled', decided=CURRENT_TIMESTAMP "
            "WHERE id=? AND user_id=? AND status='pending'", (body.get("id"), uid))
        need(cur.rowcount, 404, "Only your own pending request can be cancelled.")
        db.log(c, uid, "Cancelled overtime request", f"request #{body.get('id')}")
        return {"ok": True}

    if path == "/api/decide" and method == "POST":
        need(role == "manager", 403, "Managers only.")
        try:
            oid = int(body.get("id"))
        except (TypeError, ValueError):
            need(False, 400, "Choose a request.")
        o = c.execute("SELECT * FROM overtime WHERE id=? AND status='pending'", (oid,)).fetchone()
        need(o, 404, "That request is no longer pending.")
        ok = body.get("approve") is True
        remarks = " ".join(str(body.get("remarks", "")).split())[:300]
        sig, sig_path, sig_sha = None, None, None
        if ok:
            need(db.check_pw(str(body.get("password", "")), user["pw"]), 400, "Your password is wrong.")
            raw = _png_from_data_url(body.get("signature", ""))
            need(raw is not None, 400, "Draw your signature in the signature pad before approving.")
            s = c.execute('SELECT * FROM shifts WHERE user_id=? AND day=? AND off=0',
                          (o["user_id"], o["day"])).fetchone()
            need(s and (s["start"], s["end"]) == (o["start"], o["old_end"]), 409,
                 "The employee's schedule changed after this request. Reject it and ask for a new request.")
            folder = os.path.join(db.STORAGE, "signatures")
            os.makedirs(folder, exist_ok=True)
            sig_path = uuid.uuid4().hex + ".png"
            with open(os.path.join(folder, sig_path), "wb") as f:
                f.write(raw)
            sig_sha = hashlib.sha256(raw).hexdigest()
            sig = "data:image/png;base64," + base64.b64encode(raw).decode()
        else:
            need(remarks, 400, "Give a reason for rejecting the request.")
        status = "approved" if ok else "rejected"
        cur = c.execute(
            "UPDATE overtime SET status=?, remarks=?, manager_id=?, signature=?, decided=CURRENT_TIMESTAMP "
            "WHERE id=? AND status='pending'", (status, remarks, uid, sig, oid))
        need(cur.rowcount, 409, "That request was already decided.")
        ref = o["ref"] or f"OT-{date.today().year}-{oid:05d}"
        c.execute(
            "INSERT INTO overtime_approvals(overtime_id, manager_id, manager_name, decision, remarks, "
            "signature_path, signature_sha, ref, ext_minutes) VALUES(?,?,?,?,?,?,?,?,?)",
            (oid, uid, user["name"], status, remarks, sig_path, sig_sha, ref, o["minutes"]))
        if ok:
            text = (f"Your overtime request {ref} for {o['day']} was approved. Approved extension: "
                    f"{round((o['minutes'] or 0) / 60, 2)} hour(s).")
        else:
            text = f"Your overtime request {ref} for {o['day']} was rejected. Reason: {remarks}"
        notify(c, o["user_id"], text, "ot_approved" if ok else "ot_rejected")
        db.log(c, uid, "Approved overtime request" if ok else "Rejected overtime request",
               f"{ref} for {o['day']}; manager: {user['name']}" + (f"; remarks: {remarks}" if remarks else ""))
        return {"ok": True, "status": status, "ref": ref}

    if path == "/api/approvals" and method == "GET":
        need(role in ("manager", "admin"), 403, "Managers only.")
        rows = c.execute(
            "SELECT a.id, a.overtime_id, a.manager_name, a.decision, a.remarks, a.ref, a.ext_minutes, a.created, "
            "a.signature_sha, a.signature_path, o.day, o.start AS shift_start, o.old_end, o.ext_start, o.new_end, "
            "o.reason, o.status AS request_status, o.signature, u.name AS employee_name "
            "FROM overtime_approvals a JOIN overtime o ON o.id=a.overtime_id JOIN users u ON u.id=o.user_id "
            "ORDER BY a.id DESC LIMIT 300").fetchall()
        return [dict(r) for r in rows]

    return None
