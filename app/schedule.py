"""Schedule parsing, drafts, OCR review, publishing and revisions."""
import base64
import binascii
import csv
import io
import json
import mimetypes
import os
import re
import uuid
from datetime import date, datetime
from . import db, reader
from .notices import notify
from .http_util import Fail, Reply

CLOCK = re.compile(r"^([01]?\d|2[0-3]):?([0-5]\d)$")
SPLIT = re.compile(r"\s*(?:-|–|—|\bto\b)\s*", re.I)
REST_WORDS = ("OFF", "RD", "REST", "REST DAY", "DAY OFF")
MAX_UPLOAD = 5_000_000
MIME = {".csv": "text/csv", ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg", ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def norm(s):
    return " ".join(str(s or "").lower().split())


def mins(t):
    return int(t[:2]) * 60 + int(t[3:])


def span(start, end):
    """Minutes from start to end, wrapping past midnight when needed."""
    return (mins(end) - mins(start)) % 1440


def normalize_time(value):
    m = CLOCK.match(str(value or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def parse_cell(text):
    """Return (start, end, off), or None when the cell is not readable.

    A missing end time stays missing (None); it is never invented.
    """
    t = str(text or "").strip()
    if not t:
        return None
    if t.upper().replace(".", "").strip() in REST_WORDS:
        return None, None, 1
    parts = [p for p in SPLIT.split(t) if p.strip()]
    if not parts or len(parts) > 2:
        return None
    out = [normalize_time(p) for p in parts]
    if any(x is None for x in out):
        return None
    return out[0], (out[1] if len(out) == 2 else None), 0


def normalize_day(value):
    t = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%d/%m/%Y"):
        try:
            d = datetime.strptime(t, fmt).date()
        except ValueError:
            continue
        if 2000 <= d.year <= 2100:
            return d.isoformat()
    return None


def _table(text):
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    first = text.split("\n", 1)[0]
    delim = max((",", "\t", ";"), key=lambda d: first.count(d))
    if first.count(delim) == 0:
        delim = ","
    return [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(str(x).strip() for x in r)]


def employee_list(c):
    return [dict(r) for r in c.execute(
        "SELECT id, name, username, role, active FROM users WHERE role='employee' ORDER BY name COLLATE NOCASE")]


def flag_rows(rows, employees):
    """Add review issues to every row. Nothing uncertain passes silently."""
    name_count, user_count = {}, {}
    for r in rows:
        key = norm(r.get("name"))
        name_count[key] = name_count.get(key, 0) + 1
        if r.get("user_id"):
            user_count[r["user_id"]] = user_count.get(r["user_id"], 0) + 1
    for r in rows:
        issues = []
        name = str(r.get("name") or "").strip()
        if not name:
            issues.append("Employee name is missing")
        elif name_count.get(norm(name), 0) > 1:
            issues.append("Name appears more than once in this document")
        if not r.get("user_id"):
            issues.append("No matching employee account")
        elif user_count.get(r["user_id"], 0) > 1:
            issues.append("This account is matched more than once")
        for day, cell in (r.get("cells") or {}).items():
            value = str(cell or "").strip()
            if not value:
                issues.append(f"Blank entry on {day}")
            elif "?" in value:
                issues.append(f"Unclear value on {day}")
            elif parse_cell(value) is None:
                issues.append(f"Invalid value on {day}: {value}")
        r["issues"] = issues
        r["low_confidence"] = any(i.startswith(("Unclear", "Blank", "Invalid")) for i in issues)
    return rows


def parse_csv(text, employees):
    table = _table(text)
    if len(table) < 2 or len(table[0]) < 2:
        raise ValueError("Include a header row (Name, dates) and at least one employee row.")
    columns, days = [], []
    for idx, raw in enumerate(table[0][1:]):
        value = str(raw).strip()
        if not value or value == "?":
            continue
        day = normalize_day(value)
        if not day:
            raise ValueError(f"Date columns must look like 2026-12-21. Could not read '{value}'.")
        columns.append((idx, day))
        days.append(day)
    if not days:
        raise ValueError("No date columns were found in the header row.")
    if len(set(days)) != len(days):
        raise ValueError("A date appears twice in the header row.")
    ids = {}
    for e in employees:
        if e.get("role", "employee") != "employee":
            continue
        ids.setdefault(norm(e["name"]), []).append(e["id"])
    rows = []
    for r in table[1:]:
        name = str(r[0] if r else "").strip()
        match = ids.get(norm(name), [])
        cells = {}
        for idx, day in columns:
            cells[day] = str(r[idx + 1]).strip() if idx + 1 < len(r) else ""
        rows.append({"name": name, "user_id": match[0] if len(match) == 1 else None, "cells": cells})
    flag_rows(rows, employees)
    return rows


def get_shifts(c, uid, start=None, stop=None):
    sql = 'SELECT day, start, "end", off, revision, published_at FROM shifts WHERE user_id=?'
    args = [uid]
    if start:
        sql += " AND day>=?"
        args.append(start)
    if stop:
        sql += " AND day<=?"
        args.append(stop)
    return [dict(r) for r in c.execute(sql + " ORDER BY day", args)]


def draft_detail(c, draft, employees=None):
    rows = json.loads(draft["rows"])
    if employees is None:
        employees = employee_list(c)
    flag_rows(rows, employees)
    ext = os.path.splitext(draft["filename"] or "")[1].lower()
    return {
        "id": draft["id"], "filename": draft["filename"], "rows": rows,
        "source": draft["source"] or "", "published": bool(draft["published"]),
        "created": draft["created"], "published_at": draft["published_at"],
        "document_id": draft["document_id"], "ocr": ext in (".pdf", ".png", ".jpg", ".jpeg"),
    }


def _summarize_days(days):
    days = sorted(set(days))
    if len(days) == 1:
        return days[0]
    return f"{days[0]} to {days[-1]} ({len(days)} days)"


def publish(c, draft, rows, user, need):
    employees = {r["id"]: dict(r) for r in c.execute(
        "SELECT id, name, username, active FROM users WHERE role='employee'")}
    original = json.loads(draft["rows"])
    need(isinstance(rows, list) and len(rows) == len(original), 400, "Rows do not match the draft.")
    seen, plan, stored_rows = set(), [], []
    for r, o in zip(rows, original):
        need(isinstance(r, dict) and isinstance(r.get("cells", {}), dict), 400, "Invalid row data.")
        uid = r.get("user_id")
        try:
            uid = int(uid)
        except (TypeError, ValueError):
            uid = None
        need(uid in employees and uid not in seen, 400,
             f"Match {o.get('name') or 'each row'} to one employee account. Each account can be used once.")
        seen.add(uid)
        cells = {}
        for day in o.get("cells", {}):
            text = str((r.get("cells") or {}).get(day, "")).strip()
            value = parse_cell(text)
            need(value, 400, f"Fix {o.get('name') or 'row'} on {day}: use 17:00-21:00, 17:00 (end not listed) or OFF.")
            plan.append((uid, day, value[0], value[1], value[2]))
            cells[day] = text
        stored_rows.append({"name": o.get("name") or "", "user_id": uid, "cells": cells})
    # Keep the reviewed rows on the draft so a later revision starts from what was published.
    c.execute("UPDATE drafts SET rows=? WHERE id=?", (json.dumps(stored_rows), draft["id"]))

    added, updated = {}, {}
    for uid, day, start, end, off in plan:
        old = c.execute('SELECT start, "end", off FROM shifts WHERE user_id=? AND day=?', (uid, day)).fetchone()
        if old is None:
            c.execute('INSERT INTO shifts(user_id, day, start, "end", off) VALUES(?,?,?,?,?)',
                      (uid, day, start, end, off))
            added.setdefault(uid, []).append(day)
        elif (old["start"], old["end"], old["off"]) != (start, end, off):
            c.execute('UPDATE shifts SET start=?, "end"=?, off=?, revision=revision+1, published_at=CURRENT_TIMESTAMP '
                      'WHERE user_id=? AND day=?', (start, end, off, uid, day))
            c.execute('INSERT INTO revisions(user_id, day, old_start, old_end, old_off, new_start, new_end, new_off, changed_by) '
                      'VALUES(?,?,?,?,?,?,?,?,?)',
                      (uid, day, old["start"], old["end"], old["off"], start, end, off, user["id"]))
            updated.setdefault(uid, []).append(day)

    for uid, days in added.items():
        notify(c, uid, f"New schedule published for {_summarize_days(days)}.", "schedule_new")
    for uid, days in updated.items():
        notify(c, uid, f"Your schedule was updated for {_summarize_days(days)}.", "schedule_update")

    c.execute("UPDATE drafts SET published=1, published_at=CURRENT_TIMESTAMP, published_by=? WHERE id=?",
              (user["id"], draft["id"]))
    c.execute("INSERT INTO publications(draft_id, filename, published_by, employees, entries, updates) VALUES(?,?,?,?,?,?)",
              (draft["id"], draft["filename"], user["id"], len(seen), len(plan),
               sum(len(v) for v in updated.values())))
    db.log(c, user["id"], "Published schedule",
           f"draft #{draft['id']} ({draft['filename']}): {len(plan)} entries for {len(seen)} employee(s); "
           f"{sum(len(v) for v in added.values())} new, {sum(len(v) for v in updated.values())} updated")
    return {"published": len(plan), "employees": len(seen),
            "added": sum(len(v) for v in added.values()), "updated": sum(len(v) for v in updated.values())}


def route(c, method, path, query, body, user, need):
    if path == "/api/shifts" and method == "GET":
        if user["role"] == "employee":
            target = user["id"]
        else:
            try:
                target = int(query.get("user_id"))
            except (TypeError, ValueError):
                need(False, 400, "Choose an employee.")
            need(c.execute("SELECT 1 FROM users WHERE id=?", (target,)).fetchone(), 404, "Employee not found.")
        start, stop = query.get("from"), query.get("to")
        for value in (start, stop):
            if value:
                need(normalize_day(value) == value, 400, "Use YYYY-MM-DD dates.")
        return get_shifts(c, target, start, stop)

    if path == "/api/drafts" and method == "GET":
        need(user["role"] == "admin", 403, "Administrators only.")
        rows = c.execute(
            "SELECT d.id, d.filename, d.published, d.created, d.published_at, d.document_id, d.rows, "
            "COALESCE(uu.name,'-') AS uploaded_by_name, COALESCE(pu.name,'-') AS published_by_name "
            "FROM drafts d LEFT JOIN users uu ON uu.id=d.uploaded_by LEFT JOIN users pu ON pu.id=d.published_by "
            "ORDER BY d.id DESC LIMIT 200").fetchall()
        out = []
        for r in rows:
            try:
                parsed = json.loads(r["rows"])
            except ValueError:
                parsed = []
            out.append({"id": r["id"], "filename": r["filename"], "published": bool(r["published"]),
                        "created": r["created"], "published_at": r["published_at"],
                        "document_id": r["document_id"], "uploaded_by": r["uploaded_by_name"],
                        "published_by": r["published_by_name"], "employees": len(parsed),
                        "days": len(parsed[0].get("cells", {})) if parsed else 0})
        return out

    if path == "/api/draft" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        draft = c.execute("SELECT * FROM drafts WHERE id=?", (body.get("id"),)).fetchone()
        need(draft, 404, "Draft not found.")
        return draft_detail(c, draft)

    if path == "/api/upload" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        filename = os.path.basename(str(body.get("filename", "schedule")).replace("\\", "/")).strip()[:120] or "schedule"
        try:
            raw = base64.b64decode(str(body.get("data", "")), validate=True)
        except (ValueError, binascii.Error):
            need(False, 400, "The file could not be read.")
        need(raw, 400, "The file is empty.")
        need(len(raw) <= MAX_UPLOAD, 413, "File is larger than 5 MB.")
        employees = employee_list(c)
        try:
            text, used_ocr = reader.read(raw, filename)
            rows = parse_csv(text, employees)
        except ValueError as e:
            raise Fail(400, f"Could not read the file. {e}")
        ext = os.path.splitext(filename)[1].lower()
        if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".xlsx", ".csv"):
            ext = ".bin"
        stored = uuid.uuid4().hex + ext
        folder = os.path.join(db.STORAGE, "documents")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, stored), "wb") as f:
            f.write(raw)
        mime = MIME.get(ext) or mimetypes.guess_type("x" + ext)[0] or "application/octet-stream"
        doc = c.execute("INSERT INTO documents(filename, stored_name, mime, size, uploaded_by) VALUES(?,?,?,?,?)",
                        (filename, stored, mime, len(raw), user["id"]))
        draft = c.execute("INSERT INTO drafts(filename, rows, source, document_id, uploaded_by) VALUES(?,?,?,?,?)",
                          (filename, json.dumps(rows), text, doc.lastrowid, user["id"]))
        row = c.execute("SELECT * FROM drafts WHERE id=?", (draft.lastrowid,)).fetchone()
        db.log(c, user["id"], "Uploaded schedule",
               f"{filename} ({len(raw)} bytes, {'OCR' if used_ocr else 'direct read'}); draft #{row['id']}, {len(rows)} employee row(s)")
        result = draft_detail(c, row, employees)
        result["ocr"] = used_ocr
        return result

    if path == "/api/publish" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        draft = c.execute("SELECT * FROM drafts WHERE id=? AND published=0", (body.get("id"),)).fetchone()
        need(draft, 404, "Draft not found or already published.")
        return publish(c, draft, body.get("rows"), user, need)

    if path == "/api/revise" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        old = c.execute("SELECT * FROM drafts WHERE id=?", (body.get("id"),)).fetchone()
        need(old, 404, "Schedule not found.")
        name = (old["filename"] or "schedule")
        if not name.lower().startswith("revision"):
            name = f"Revision of {name}"
        cur = c.execute("INSERT INTO drafts(filename, rows, source, document_id, uploaded_by) VALUES(?,?,?,?,?)",
                        (name[:120], old["rows"], old["source"], old["document_id"], user["id"]))
        draft = c.execute("SELECT * FROM drafts WHERE id=?", (cur.lastrowid,)).fetchone()
        db.log(c, user["id"], "Started schedule revision", f"new draft #{draft['id']} from draft #{old['id']} ({old['filename']})")
        return draft_detail(c, draft)

    if path == "/api/publications" and method == "GET":
        need(user["role"] == "admin", 403, "Administrators only.")
        rows = c.execute(
            "SELECT p.id, p.draft_id, p.filename, p.employees, p.entries, p.updates, p.created, "
            "COALESCE(u.name,'-') AS published_by_name FROM publications p LEFT JOIN users u ON u.id=p.published_by "
            "ORDER BY p.id DESC LIMIT 200").fetchall()
        return [dict(r) for r in rows]

    if path == "/api/revisions" and method == "GET":
        need(user["role"] == "admin", 403, "Administrators only.")
        rows = c.execute(
            "SELECT r.id, r.day, r.old_start, r.old_end, r.old_off, r.new_start, r.new_end, r.new_off, r.changed_at, "
            "u.name AS employee_name, COALESCE(a.name,'-') AS changed_by_name FROM revisions r "
            "JOIN users u ON u.id=r.user_id LEFT JOIN users a ON a.id=r.changed_by ORDER BY r.id DESC LIMIT 300").fetchall()
        return [dict(r) for r in rows]

    if path == "/api/document" and method == "GET":
        need(user["role"] == "admin", 403, "Administrators only.")
        try:
            draft_id = int(query.get("draft_id"))
        except (TypeError, ValueError):
            need(False, 400, "Choose a document.")
        doc = c.execute(
            "SELECT d.*, dr.filename AS draft_filename FROM documents d JOIN drafts dr ON dr.document_id=d.id "
            "WHERE dr.id=?", (draft_id,)).fetchone()
        need(doc, 404, "No original document is stored for this schedule.")
        file_path = os.path.join(db.STORAGE, "documents", os.path.basename(doc["stored_name"]))
        need(os.path.isfile(file_path), 404, "The original document file is missing.")
        with open(file_path, "rb") as f:
            data = f.read()
        return Reply(data, doc["mime"] or "application/octet-stream", doc["filename"], inline=True)

    return None
