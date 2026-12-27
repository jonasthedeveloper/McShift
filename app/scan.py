"""Employee self-service AI schedule scanner and manager verification.

Uses the same AI reader, station guide and schedule interpretation logic as the
official admin upload. The authenticated employee account decides whose row is
extracted; only that employee's personal entries are ever returned or saved.

Employee scans are stored separately from the official shifts table. They never
change payroll calculations. Only a manager or administrator approval writes
the scanned entries into the official schedule.
"""
import base64
import binascii
import hashlib
import json
import os
import uuid
from datetime import date

from . import db, reader, schedule, stations
from .http_util import Fail
from .notices import notify

SOURCE_EMPLOYEE = "EMPLOYEE_SCANNED"
SOURCE_MANAGER = "MANAGER_PUBLISHED"
SOURCE_REVISED = "REVISED_OFFICIAL"

VERIFY_PENDING = "PENDING_VERIFICATION"
VERIFY_VERIFIED = "VERIFIED_EMPLOYEE_SCAN"
VERIFY_MATCHED = "MATCHED"
VERIFY_CONFLICT = "CONFLICT"
VERIFY_REJECTED = "REJECTED"

MAX_FILES = 6
MAX_FILE = 5_000_000
MAX_TOTAL = 5_000_000
EMPLOYEE_MEDIA = ("image/jpeg", "image/png", "image/webp")


def _norm_sig(value):
    parts = [p.strip().upper() for p in str(value or "").replace("|", "/").split("/") if p.strip()]
    return " / ".join(parts)


def _confidence_level(entries, confidence, extra_review=False):
    conf = float(confidence or 0)
    worst = min([conf] + [float(e.get("confidence") or 0) for e in entries]) if entries else conf
    if any(e.get("validation_status") == "INVALID" for e in entries):
        return "LOW"
    if worst < 0.6:
        return "LOW"
    if extra_review or any(e.get("validation_status") != "VERIFIED" for e in entries) or worst < 0.85:
        return "MEDIUM"
    return "HIGH"


def _decode_files(body, need):
    files_in = body.get("files")
    if not isinstance(files_in, list):
        files_in = [{"filename": body.get("filename", "schedule"), "data": body.get("data", "")}]
    need(1 <= len(files_in) <= MAX_FILES, 400,
         f"Add 1 to {MAX_FILES} schedule photos or PDF pages.")
    out, total = [], 0
    for item in files_in:
        need(isinstance(item, dict), 400, "Invalid file data.")
        filename = os.path.basename(str(item.get("filename", "schedule")).replace("\\", "/")).strip()[:120] or "schedule"
        try:
            raw = base64.b64decode(str(item.get("data", "")), validate=True)
        except (ValueError, binascii.Error):
            need(False, 400, f"The file {filename} could not be read.")
        need(raw, 400, f"The file {filename} is empty.")
        need(len(raw) <= MAX_FILE, 413, f"{filename} is larger than 5 MB. Reduce the image size.")
        total += len(raw)
        out.append((filename, raw))
    need(total <= MAX_TOTAL, 413, "The uploaded files are too large. Use 5 MB or less in total.")
    for filename, raw in out:
        media = reader.media_type(raw)
        is_pdf = raw.startswith(b"%PDF-")
        need(is_pdf or media in EMPLOYEE_MEDIA, 415,
             f"{filename} is not a supported schedule file. Use JPG, JPEG, PNG or PDF.")
    return out


def _merge_payloads(parsed_list, employees, station_map, filenames):
    """Merge rows from several photos/PDF pages into one schedule result."""
    merged, order = {}, []
    dates, warnings, model = [], [], ""
    layout = "unknown"
    for idx, (rows, meta, filename) in enumerate(parsed_list):
        if meta.get("warnings") and idx < len(parsed_list):
            for w in meta["warnings"]:
                if w not in warnings and len(warnings) < 12:
                    warnings.append(w)
        if meta.get("layout") and meta["layout"] != "unknown":
            layout = meta["layout"] if layout == "unknown" else ("mixed" if layout != meta["layout"] else layout)
        model = meta.get("model") or model
        for day in meta.get("dates") or []:
            if day not in dates:
                dates.append(day)
        for row in rows:
            key = schedule.norm(row.get("name")) or f"__unnamed_{idx}_{len(order)}"
            if key not in merged:
                copy = json.loads(json.dumps(row))
                copy.setdefault("scan_issues", [])
                merged[key] = copy
                order.append(key)
                continue
            target = merged[key]
            for day, text in (row.get("cells") or {}).items():
                existing = target["cells"].get(day, "")
                if existing and text and existing != text:
                    issue = f"Date {day} appears more than once for this employee"
                    if issue not in target["scan_issues"]:
                        target["scan_issues"].append(issue)
                elif (text or (row.get("details", {}).get(day) or {}).get("unclear")) and not existing:
                    target["cells"][day] = text
                    target["details"][day] = (row.get("details") or {}).get(day) or target["details"].get(day)
            for issue in row.get("scan_issues") or []:
                if issue not in target["scan_issues"]:
                    target["scan_issues"].append(issue)
            target["name_confidence"] = min(target.get("name_confidence", 0.5), row.get("name_confidence", 0.5))
            if target.get("printed_hours") is None and row.get("printed_hours") is not None:
                target["printed_hours"] = row["printed_hours"]
    rows = [merged[k] for k in order]
    if not rows:
        raise ValueError("No employee rows were found in the document. Check that the photo shows the schedule.")
    rows = schedule.flag_rows(rows, employees, station_map) or rows
    return rows, {"kind": "ai", "layout": layout, "dates": sorted(dates), "warnings": warnings[:12],
                  "model": model, "files": filenames}


def _read_files(raw_files, employees, station_map):
    parsed = []
    for filename, raw in raw_files:
        try:
            payload, used_ocr = reader.read(raw, filename)
        except ValueError as e:
            raise Fail(400, f"Could not read {filename}. {e}")
        if not used_ocr:
            raise Fail(400, f"{filename} is not a photo or PDF. Use JPG, JPEG, PNG or PDF.")
        try:
            rows, meta = schedule.parse_ai_schedule(payload, employees, station_map)
        except ValueError as e:
            raise Fail(400, f"Could not read {filename}. {e}")
        parsed.append((rows, meta, filename))
    return _merge_payloads(parsed, employees, station_map, [f for f, _ in raw_files])


# ---------- Personal entry extraction ----------

def _blocks_for(detail, start, end, station, station_map):
    blocks = schedule._sanitize_blocks((detail or {}).get("blocks"))
    if not blocks and not (detail or {}).get("off") and (start or end):
        if station or (detail or {}).get("station"):
            blocks = [{
                "start": start, "end": end, "station": schedule._clean_station(station or (detail or {}).get("station")),
                "station_name": None, "raw": (detail or {}).get("raw") or "",
                "break_minutes": schedule._coerce_break((detail or {}).get("break_minutes"), (detail or {}).get("break_text")),
                "break_text": schedule.clean_inline((detail or {}).get("break_text"), 60) or None,
                "confidence": schedule._clamp((detail or {}).get("confidence"), 0.5),
                "unclear": bool((detail or {}).get("unclear")),
                "station_unclear": bool((detail or {}).get("station_unclear")), "reviewed": False,
            }]
    out = []
    for b in blocks:
        code = schedule._clean_station(b.get("station"))
        name, known = stations.lookup(station_map, code) if code else (None, True)
        bs, be = b.get("start"), b.get("end")
        duration = round(schedule.span(bs, be) / 60.0, 2) if (bs and be) else None
        out.append({
            "station": code, "station_name": (name or "") if known else (stations.UNKNOWN if code else None),
            "known": bool(known), "start": bs, "end": be, "duration_hours": duration,
            "break_minutes": b.get("break_minutes"), "break_text": b.get("break_text"),
            "confidence": round(schedule._clamp(b.get("confidence"), 0.5), 2),
            "unclear": bool(b.get("unclear")), "station_unclear": bool(b.get("station_unclear")),
        })
    return out


def _entry_issues(entry, declared, edited=False, low_confidence=False, unclear=False):
    issues = []
    invalid = False
    if entry.get("off"):
        return [], False
    if not entry.get("start"):
        issues.append("Time-in is missing")
        invalid = True
    if entry.get("start") and not entry.get("end"):
        issues.append("Time-out is missing")
    blocks = entry.get("blocks") or []
    if not blocks:
        issues.append("Station assignment is missing")
    for b in blocks:
        code = b.get("station")
        if not code:
            issues.append("Station code is missing")
        elif not b.get("known", True):
            issues.append(f"Unknown station: {code} is not in the station guide (UNKNOWN STATION)")
        if not b.get("start"):
            issues.append("A station block is missing its start time")
            invalid = True
        elif not b.get("end"):
            issues.append("A station block is missing its end time")
        if b.get("station_unclear") and not edited:
            issues.append("Station is unclear")
        if b.get("unclear") and not edited:
            issues.append("A station block is unclear")
    if unclear and not edited:
        issues.append("Entry is marked unclear")
    if low_confidence and not edited:
        issues.append(f"Reading confidence is low ({int(round(float(entry.get('confidence') or 0) * 100))}%)")
    calc = schedule._calc_minutes(blocks, entry.get("start"), entry.get("end"), None)
    if calc is not None:
        entry["calculated_hours"] = round(calc / 60.0, 2)
        if declared and declared > 0 and calc > 0 and abs(calc / 60.0 - declared) > 0.51:
            issues.append(f"Declared hours ({declared:g}) do not match calculated hours ({calc / 60.0:.1f})")
    else:
        entry["calculated_hours"] = None
    for b in blocks:
        if b.get("start") and b.get("end") and b.get("break_minutes") is not None:
            if b["break_minutes"] >= schedule.span(b["start"], b["end"]):
                issues.append("Break is longer than the station block")
                invalid = True
    return list(dict.fromkeys(issues)), invalid


def _station_summary(blocks, fallback=None):
    codes = [b["station"] for b in blocks if b.get("station")]
    if codes:
        top = " / ".join(dict.fromkeys(codes))
        names = [b.get("station_name") for b in blocks if b.get("station") and b.get("station_name")]
        top_name = " / ".join(dict.fromkeys(names)) if names else None
        return top, top_name
    return fallback, None


def _shift_type(entry):
    if entry.get("off"):
        return "Rest day"
    if entry.get("blocks") and len(entry["blocks"]) > 1:
        starts = [b.get("start") for b in entry["blocks"] if b.get("start")]
        if len(set(starts)) > 1:
            return "Multiple stations / split shift"
        return "Multiple stations"
    s, e = entry.get("start"), entry.get("end")
    if s and e and schedule.mins(e) <= schedule.mins(s) and schedule.span(s, e) > 0:
        return "Overnight"
    return "Regular"


def _entries_from_row(row, user, station_map):
    cells = row.get("cells") or {}
    details = row.get("details") or {}
    present = [day for day in cells
               if str(cells.get(day) or "").strip() or (details.get(day) or {}).get("unclear")]
    if not present:
        return []
    printed = schedule._printed_hours(row.get("printed_hours"))
    single_day = len(present) == 1
    entries = []
    for day in sorted(present):
        text = schedule.clean_inline(cells.get(day), 80)
        detail = details.get(day) if isinstance(details.get(day), dict) else {}
        parsed = schedule.parse_cell(text)
        off = 1 if (parsed and parsed[2]) else 0
        start, end = (None, None) if (not parsed or off) else (parsed[0], parsed[1])
        station_raw = schedule._clean_station(detail.get("station"))
        blocks = [] if off else _blocks_for(detail, start, end, station_raw, station_map)
        station, station_name = (None, None) if off else _station_summary(blocks, station_raw)
        if not off and not station_name and station:
            name, known = stations.lookup(station_map, station)
            station_name = (name or "") if known else stations.UNKNOWN
        conf = schedule._clamp(detail.get("confidence"), 0.5)
        for b in blocks:
            conf = min(conf, float(b.get("confidence") or 0.5))
        declared = printed if (single_day and printed is not None and not off) else None
        ai_unclear = bool(detail.get("unclear"))
        low_conf = conf < schedule.AI_CONFIDENCE_MIN
        entry = {
            "day": day, "start": start, "end": end, "off": off,
            "station": station, "station_name": station_name, "blocks": blocks,
            "break_minutes": schedule._coerce_break(detail.get("break_minutes"), detail.get("break_text")),
            "break_text": schedule.clean_inline(detail.get("break_text"), 60) or None,
            "declared_hours": declared, "calculated_hours": None,
            "confidence": round(conf, 2), "validation_status": "VERIFIED", "issues": [],
            "source_type": SOURCE_EMPLOYEE,
        }
        issues, invalid = _entry_issues(entry, declared, edited=False, low_confidence=low_conf, unclear=ai_unclear)
        row_extra = [i for i in (row.get("scan_issues") or [])
                     if day in i or i.startswith(("Employee name", "Name "))]
        if not invalid and parsed is None and text:
            issues.append(f"Unclear or invalid value: {text}")
            invalid = True
        for issue in row_extra:
            if issue not in issues:
                issues.append(issue)
        entry["issues"] = issues
        entry["validation_status"] = "INVALID" if invalid else ("NEEDS REVIEW" if issues else "VERIFIED")
        entry["shift_type"] = _shift_type(entry)
        entries.append(entry)
    return entries


def _official(c, uid, days):
    days = sorted(set(d for d in days if d))
    if not days:
        return {}
    marks = ",".join("?" for _ in days)
    rows = {r["day"]: dict(r) for r in c.execute(
        'SELECT day, start, "end", off, station, revision, published_at FROM shifts '
        f"WHERE user_id=? AND day IN ({marks})", [uid] + days)}
    blocks = {}
    for b in c.execute(
            'SELECT day, seq, start, "end", station, station_name FROM shift_blocks '
            f"WHERE user_id=? AND day IN ({marks}) ORDER BY day, seq, id", [uid] + days):
        blocks.setdefault(b["day"], []).append(dict(b))
    for day, row in rows.items():
        row["blocks"] = blocks.get(day, [])
    return rows


def _official_station(official_row):
    if official_row.get("station"):
        return _norm_sig(official_row["station"])
    codes = [b.get("station") for b in official_row.get("blocks") or [] if b.get("station")]
    return _norm_sig(" / ".join(codes))


def _compare(entries, official):
    for e in entries:
        o = official.get(e["day"])
        if not o:
            e["comparison_status"] = "NO_OFFICIAL_SCHEDULE"
            e["official_diff"] = ["No official schedule is published for this date."]
            e["official"] = None
            continue
        diff = []
        if bool(e.get("off")) != bool(o.get("off")):
            diff.append("Official schedule marks this date differently (rest day vs shift).")
        elif not e.get("off"):
            os_, oe_ = o.get("start"), o.get("end")
            if (e.get("start"), e.get("end")) != (os_, oe_):
                diff.append(f"Time differs: official {os_ or '-'}-{oe_ or '-'}, scanned {e.get('start') or '-'}-{e.get('end') or '-'}.")
            osig, esig = _official_station(o), _norm_sig(e.get("station"))
            if osig != esig:
                diff.append(f"Station differs: official {osig or '-'}, scanned {esig or '-'}.")
        e["comparison_status"] = "MATCHED" if not diff else "CONFLICT"
        e["official_diff"] = diff
        e["official"] = {
            "start": o.get("start"), "end": o.get("end"), "off": bool(o.get("off")),
            "station": o.get("station"), "revision": o.get("revision"),
            "published_at": o.get("published_at"),
            "blocks": o.get("blocks") or [],
        }


def _overall(entries):
    statuses = [e.get("comparison_status") for e in entries]
    if any(s == "CONFLICT" for s in statuses):
        return VERIFY_CONFLICT, "CONFLICT"
    all_ok = bool(entries) and all(e.get("validation_status") == "VERIFIED" for e in entries)
    if entries and all(s == "MATCHED" for s in statuses) and all_ok:
        return VERIFY_MATCHED, "MATCHED"
    if any(s == "MATCHED" for s in statuses):
        return VERIFY_PENDING, "PARTIAL"
    return VERIFY_PENDING, "NO_OFFICIAL_SCHEDULE" if all(s == "NO_OFFICIAL_SCHEDULE" for s in statuses) else "PARTIAL"


# ---------- Saving scans ----------

def _store_documents(c, user, raw_files, meta):
    folder = os.path.join(db.STORAGE, "documents")
    os.makedirs(folder, exist_ok=True)
    ids = []
    for filename, raw in raw_files:
        ext = os.path.splitext(filename)[1].lower()
        if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".webp"):
            ext = ".bin"
        stored = uuid.uuid4().hex + ext
        with open(os.path.join(folder, stored), "wb") as f:
            f.write(raw)
        media = reader.media_type(raw) or ("application/pdf" if raw.startswith(b"%PDF-") else "application/octet-stream")
        cur = c.execute("INSERT INTO documents(filename, stored_name, mime, size, sha256, ocr_meta, uploaded_by) "
                        "VALUES(?,?,?,?,?,?,?)",
                        (filename, stored, media, len(raw), hashlib.sha256(raw).hexdigest(),
                         json.dumps(meta), user["id"]))
        ids.append(cur.lastrowid)
    return ids


def _entry_row(c, scan_id, employee_id, e, comparison="NO_OFFICIAL_SCHEDULE", diff=None):
    return (scan_id, employee_id, e["day"], e.get("start"), e.get("end"), 1 if e.get("off") else 0,
            e.get("station"), e.get("station_name"), json.dumps(e.get("blocks") or []),
            e.get("declared_hours"), e.get("calculated_hours"), e.get("confidence"),
            e.get("validation_status"), json.dumps(e.get("issues") or []),
            e.get("comparison_status") or comparison, json.dumps(e.get("official_diff") or diff or []),
            e.get("source_type") or SOURCE_EMPLOYEE)


def _save_entries(c, scan_id, employee_id, entries):
    c.execute("DELETE FROM employee_scan_entries WHERE scan_id=?", (scan_id,))
    for e in entries:
        c.execute(
            "INSERT INTO employee_scan_entries(scan_id, employee_id, day, start, \"end\", off, station, station_name, "
            "blocks, declared_hours, calculated_hours, confidence, validation_status, issues, comparison_status, "
            "official_diff, source_type) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            _entry_row(c, scan_id, employee_id, e))


def _load_entries(c, scan_id, employee_id=None):
    sql = "SELECT * FROM employee_scan_entries WHERE scan_id=?"
    args = [scan_id]
    if employee_id is not None:
        sql += " AND employee_id=?"
        args.append(employee_id)
    rows = c.execute(sql + " ORDER BY day, id", args).fetchall()
    out = []
    for r in rows:
        blocks = json.loads(r["blocks"] or "[]")
        entry = {
            "day": r["day"], "start": r["start"], "end": r["end"], "off": bool(r["off"]),
            "station": r["station"], "station_name": r["station_name"], "blocks": blocks,
            "declared_hours": r["declared_hours"], "calculated_hours": r["calculated_hours"],
            "confidence": r["confidence"], "validation_status": r["validation_status"] or "NEEDS REVIEW",
            "issues": json.loads(r["issues"] or "[]"),
            "comparison_status": r["comparison_status"], "official_diff": json.loads(r["official_diff"] or "[]"),
            "source_type": r["source_type"] or SOURCE_EMPLOYEE,
        }
        entry["shift_type"] = _shift_type(entry)
        out.append(entry)
    return out


def _audit(c, scan_id, actor_id, action, details=""):
    c.execute("INSERT INTO scan_audit(scan_id, actor_id, action, details) VALUES(?,?,?,?)",
              (scan_id, actor_id, action, str(details)[:500]))


def _payload(c, scan_id, include_entries=True):
    scan = c.execute(
        "SELECT s.*, u.name AS employee_name, u.username AS employee_username, "
        "COALESCE(r.name,'') AS reviewed_by_name FROM scan_uploads s "
        "JOIN users u ON u.id=s.employee_id LEFT JOIN users r ON r.id=s.reviewed_by WHERE s.id=?",
        (scan_id,)).fetchone()
    if not scan:
        return None
    entries = _load_entries(c, scan_id, scan["employee_id"])
    try:
        dates = json.loads(scan["schedule_dates"] or "[]")
    except ValueError:
        dates = []
    conf = scan["ocr_confidence"] if scan["ocr_confidence"] is not None else 0.5
    out = {
        "id": scan["id"], "filename": scan["original_filename"], "created": scan["created"],
        "status": scan["status"], "source_type": scan["source_type"] or SOURCE_EMPLOYEE,
        "verification_status": scan["verification_status"] or VERIFY_PENDING,
        "comparison_status": scan["comparison_status"] or "NO_OFFICIAL_SCHEDULE",
        "matched_name": scan["matched_name"] or scan["employee_name"],
        "matching_status": scan["matching_status"] or "EXACT",
        "employee": {"id": scan["employee_id"], "name": scan["employee_name"],
                     "username": scan["employee_username"]},
        "ocr_confidence": round(float(conf), 2),
        "confidence_level": _confidence_level(entries, conf, extra_review=(scan["matching_status"] or "EXACT") != "EXACT"),
        "dates": dates, "entries_count": len(entries),
        "needs_review": sum(1 for e in entries if e.get("validation_status") != "VERIFIED"),
        "ocr": True,
        "review_note": scan["review_note"] or "",
        "reviewed_by": scan["reviewed_by_name"] or "",
        "reviewed_at": scan["reviewed_at"],
    }
    if include_entries:
        out["entries"] = entries
        try:
            out["warnings"] = json.loads(scan["meta"] or "{}").get("warnings", [])
        except ValueError:
            out["warnings"] = []
        out["audit"] = [dict(r) for r in c.execute(
            "SELECT a.action, a.details, a.created, COALESCE(u.name,'System') AS actor "
            "FROM scan_audit a LEFT JOIN users u ON u.id=a.actor_id WHERE a.scan_id=? ORDER BY a.id", (scan_id,))]
    return out


def _own_scan(c, scan_id, user, need, roles=("employee",)):
    need(user["role"] in roles, 403, "You do not have access to this scan.")
    try:
        scan_id = int(scan_id)
    except (TypeError, ValueError):
        raise Fail(400, "Choose a scan.")
    scan = c.execute("SELECT * FROM scan_uploads WHERE id=? AND uploader_role='employee'", (scan_id,)).fetchone()
    need(scan, 404, "Scan not found.")
    return scan


def _employee_scan(c, scan_id, user, need):
    scan = _own_scan(c, scan_id, user, need)
    need(scan["uploaded_by"] == user["id"] and scan["employee_id"] == user["id"], 404, "Scan not found.")
    return scan


# ---------- Validation of edited personal entries ----------

def _validate_entries(items, stored_by_day, station_map, need):
    need(isinstance(items, list) and items, 400, "Add at least one schedule entry.")
    need(len(items) <= 200, 400, "Too many entries.")
    seen, out = set(), []
    for item in items:
        need(isinstance(item, dict), 400, "Invalid schedule entry.")
        day = schedule.normalize_day(item.get("day"))
        need(day and day in stored_by_day, 400, "Unknown schedule date in the edited entries.")
        need(day not in seen, 400, f"Date {day} appears twice.")
        seen.add(day)
        stored = stored_by_day[day]
        off = 1 if item.get("off") else 0
        start = end = None
        blocks = []
        station = station_name = None
        if not off:
            start_raw, end_raw = item.get("start"), item.get("end")
            if start_raw not in (None, ""):
                start = schedule.normalize_time(start_raw)
                need(start, 400, f"Use HH:MM for the time-in on {day}.")
            if end_raw not in (None, ""):
                end = schedule._norm_end(end_raw)
                need(end, 400, f"Use HH:MM for the time-out on {day}.")
            need(start, 400, f"Enter the time-in for {day}, or mark the day OFF.")
            raw_blocks = item.get("blocks") if isinstance(item.get("blocks"), list) else []
            for b in raw_blocks[:12]:
                if not isinstance(b, dict):
                    continue
                bs = schedule.normalize_time(b.get("start")) if b.get("start") else None
                be = schedule._norm_end(b.get("end")) if b.get("end") else None
                need(bs, 400, f"Use HH:MM for a station block start on {day}.")
                code = schedule._clean_station(b.get("station"))
                name, known = stations.lookup(station_map, code) if code else (None, True)
                bm = schedule._coerce_break(b.get("break_minutes"), b.get("break_text"))
                blocks.append({
                    "station": code, "station_name": (name or "") if known else (stations.UNKNOWN if code else None),
                    "known": bool(known), "start": bs, "end": be,
                    "duration_hours": round(schedule.span(bs, be) / 60.0, 2) if (bs and be) else None,
                    "break_minutes": bm, "break_text": schedule.clean_inline(b.get("break_text"), 60) or None,
                    "confidence": 1.0, "unclear": False, "station_unclear": False,
                })
            if not blocks and (item.get("station") or stored.get("station")):
                code = schedule._clean_station(item.get("station") or stored.get("station"))
                name, known = stations.lookup(station_map, code) if code else (None, True)
                blocks = [{
                    "station": code, "station_name": (name or "") if known else (stations.UNKNOWN if code else None),
                    "known": bool(known), "start": start, "end": end,
                    "duration_hours": round(schedule.span(start, end) / 60.0, 2) if (start and end) else None,
                    "break_minutes": stored.get("break_minutes"), "break_text": stored.get("break_text"),
                    "confidence": 1.0, "unclear": False, "station_unclear": False,
                }]
            station, station_name = _station_summary(blocks, schedule._clean_station(item.get("station")))
            if not station_name and station:
                name, known = stations.lookup(station_map, station)
                station_name = (name or "") if known else stations.UNKNOWN
        entry = {
            "day": day, "start": start, "end": end, "off": off,
            "station": station, "station_name": station_name, "blocks": blocks,
            "break_minutes": stored.get("break_minutes"), "break_text": stored.get("break_text"),
            "declared_hours": stored.get("declared_hours"), "calculated_hours": None,
            "confidence": 1.0, "validation_status": "VERIFIED", "issues": [],
            "source_type": SOURCE_EMPLOYEE, "edited": True,
        }
        issues, invalid = _entry_issues(entry, entry["declared_hours"], edited=True)
        entry["issues"] = list(dict.fromkeys(issues))
        entry["validation_status"] = "INVALID" if invalid else ("NEEDS REVIEW" if entry["issues"] else "VERIFIED")
        if item.get("id") is not None:
            entry["id"] = item.get("id")
        entry["shift_type"] = _shift_type(entry)
        out.append(entry)
    return out


# ---------- Official schedule updates on manager approval ----------

def _apply_entries(c, scan, entries, reviewer):
    uid = scan["employee_id"]
    added, updated = [], []
    for e in entries:
        day = e["day"]
        off = 1 if e.get("off") else 0
        blocks = [] if off else (e.get("blocks") or [])
        if not off:
            if not (e.get("start") and e.get("end")):
                raise Fail(400, f"Fix {day}: the time-in and time-out are both needed before approval, or mark the day OFF.")
            for b in blocks:
                if not (b.get("start") and b.get("end")):
                    raise Fail(400, f"Fix {day}: every station block needs a start and end time before approval.")
        start = None if off else e.get("start")
        end = None if off else e.get("end")
        station = None if off else e.get("station")
        station_name = None if off else e.get("station_name")
        break_minutes = None if off else e.get("break_minutes")
        break_text = None if off else e.get("break_text")
        c.execute("DELETE FROM shift_blocks WHERE user_id=? AND day=?", (uid, day))
        if not off:
            for seq, b in enumerate(blocks):
                c.execute('INSERT INTO shift_blocks(user_id, day, seq, start, "end", station, station_name, '
                          'break_minutes, break_text) VALUES(?,?,?,?,?,?,?,?,?)',
                          (uid, day, seq, b.get("start"), b.get("end"), b.get("station"),
                           b.get("station_name"), b.get("break_minutes"), b.get("break_text")))
        old = c.execute('SELECT start, "end", off, station, break_minutes, break_text FROM shifts '
                        'WHERE user_id=? AND day=?', (uid, day)).fetchone()
        if old is None:
            c.execute('INSERT INTO shifts(user_id, day, start, "end", off, station, break_minutes, break_text) '
                      'VALUES(?,?,?,?,?,?,?,?)', (uid, day, start, end, off, station, break_minutes, break_text))
            added.append(day)
        elif (old["start"], old["end"], old["off"], old["station"],
              old["break_minutes"], old["break_text"]) != (start, end, off, station, break_minutes, break_text):
            c.execute('UPDATE shifts SET start=?, "end"=?, off=?, station=?, break_minutes=?, break_text=?, '
                      'revision=revision+1, published_at=CURRENT_TIMESTAMP WHERE user_id=? AND day=?',
                      (start, end, off, station, break_minutes, break_text, uid, day))
            c.execute("INSERT INTO revisions(user_id, day, old_start, old_end, old_off, new_start, new_end, new_off, "
                      "old_station, new_station, old_break, new_break, changed_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (uid, day, old["start"], old["end"], old["off"], start, end, off,
                       old["station"], station, old["break_minutes"], break_minutes, reviewer["id"]))
            updated.append(day)
    if added:
        notify(c, uid, f"Your scanned schedule was approved and published for {schedule._summarize_days(added)}.",
               "schedule_new")
    if updated:
        notify(c, uid, f"Your scanned schedule was approved. Your schedule was updated for {schedule._summarize_days(updated)}.",
               "schedule_update")
    return added, updated


# ---------- Routes ----------

def _scan_upload(c, user, body, need):
    need(user["role"] == "employee", 403, "Employee accounts only.")
    raw_files = _decode_files(body, need)
    digest = hashlib.sha256(b"".join(hashlib.sha256(raw).digest() for _, raw in raw_files)).hexdigest()
    duplicate = c.execute(
        "SELECT id, original_filename, created, status FROM scan_uploads WHERE uploaded_by=? AND sha256=? "
        "AND status IN ('PREVIEW','SUBMITTED') ORDER BY id DESC LIMIT 1", (user["id"], digest)).fetchone()
    if duplicate and not body.get("allow_duplicate"):
        raise Fail(409,
                   f"This schedule was already scanned as scan #{duplicate['id']} "
                   f"({duplicate['original_filename']}). Open that scan from your history, or scan again to create a new one.",
                   {"duplicate": {"scan_id": duplicate["id"], "filename": duplicate["original_filename"],
                                  "created": duplicate["created"], "status": duplicate["status"]}})
    employees = schedule.employee_list(c)
    station_map = stations.load(c)
    rows, meta = _read_files(raw_files, employees, station_map)
    mine = [r for r in rows if not r.get("skip") and r.get("user_id") == user["id"]
            and r.get("match_method") == "exact"]
    filename = raw_files[0][0] if len(raw_files) == 1 else f"{raw_files[0][0]} (+{len(raw_files) - 1} more)"
    if not mine:
        candidates = [r for r in rows
                      if any(cd.get("user_id") == user["id"] for cd in (r.get("match_candidates") or []))]
        db.log(c, user["id"], "Employee scan name not matched", f"{filename}: {len(rows)} employee row(s) detected")
        if candidates:
            raise Fail(409, "We found a name close to yours in the schedule, but it is not an exact match. "
                            "Ask your manager to check the printed name or use Official Schedule Upload.")
        raise Fail(404, "Your name was not found in this schedule. Check that your registered name matches the "
                        "printed schedule, or ask your manager.")
    if len(mine) > 1:
        raise Fail(409, "Your name appears more than once in this schedule. Ask your manager to check the document.")
    close_rows = [r for r in rows if r not in mine
                  and any(cd.get("user_id") == user["id"] for cd in (r.get("match_candidates") or []))]
    if close_rows:
        db.log(c, user["id"], "Employee scan ambiguous name", f"{filename}: close name rows exist next to the exact row")
        raise Fail(409, "More than one name in this schedule is close to your registered name. Ask your manager "
                        "to confirm which row is yours before you submit a scan.")
    row = mine[0]
    entries = _entries_from_row(row, user, station_map)
    need(entries, 400, "No duty entries were found for your name in this schedule.")
    official = _official(c, user["id"], [e["day"] for e in entries])
    _compare(entries, official)
    _, preview_comparison = _overall(entries)
    doc_ids = _store_documents(c, user, raw_files, meta)
    name_norm = schedule.norm(row.get("name"))
    base_name = schedule.norm(user["name"])
    if name_norm == base_name or schedule._name_key_variants(row.get("name"))[1] == schedule._name_key_variants(user["name"])[1]:
        matching = "EXACT"
    else:
        matching = "PARTIAL_NAME"
        for e in entries:
            if e["validation_status"] == "VERIFIED":
                e["validation_status"] = "NEEDS REVIEW"
            e["issues"].append("The printed name is a short or different form of your account name. Confirm it is you.")
    conf = round(sum(float(e.get("confidence") or 0.5) for e in entries) / len(entries), 2)
    cur = c.execute(
        "INSERT INTO scan_uploads(uploaded_by, uploader_role, employee_id, source_type, original_filename, "
        "document_id, sha256, meta, schedule_dates, detected_count, entries_count, needs_review, matched_name, "
        "matching_status, verification_status, comparison_status, ocr_confidence, status) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (user["id"], "employee", user["id"], SOURCE_EMPLOYEE, filename, doc_ids[0], digest, json.dumps(meta),
         json.dumps(sorted({e["day"] for e in entries})), len(rows), len(entries),
         sum(1 for e in entries if e["validation_status"] != "VERIFIED"), row.get("name"), matching,
         VERIFY_PENDING, preview_comparison, conf, "PREVIEW"))
    scan_id = cur.lastrowid
    _save_entries(c, scan_id, user["id"], entries)
    _audit(c, scan_id, user["id"], "UPLOADED", f"{filename}: {len(entries)} personal entr{'y' if len(entries) == 1 else 'ies'}")
    db.log(c, user["id"], "Employee scanned schedule",
           f"scan #{scan_id} ({filename}): printed name '{row.get('name')}', {len(entries)} personal entry(s)")
    return _payload(c, scan_id)


def _scan_confirm(c, user, body, need):
    need(user["role"] == "employee", 403, "Employee accounts only.")
    scan = _employee_scan(c, int(body.get("id") or 0), user, need) if str(body.get("id") or "").isdigit() else None
    need(scan, 400, "Choose a scan.")
    need(scan["status"] == "PREVIEW", 400, "This scan was already submitted.")
    station_map = stations.load(c)
    stored = _load_entries(c, scan["id"], user["id"])
    stored_by_day = {e["day"]: e for e in stored}
    entries_in = body.get("entries")
    if entries_in is not None:
        entries = _validate_entries(entries_in, stored_by_day, station_map, need)
    else:
        entries = stored
    for e in entries:
        e["comparison_status"] = None
        e["official_diff"] = []
    official = _official(c, user["id"], [e["day"] for e in entries])
    _compare(entries, official)
    verification, comparison = _overall(entries)
    _save_entries(c, scan["id"], user["id"], entries)
    c.execute(
        "UPDATE scan_uploads SET status='SUBMITTED', verification_status=?, comparison_status=?, "
        "entries_count=?, needs_review=? WHERE id=?",
        (verification, comparison, len(entries),
         sum(1 for e in entries if e["validation_status"] != "VERIFIED"), scan["id"]))
    _audit(c, scan["id"], user["id"], "SUBMITTED",
           f"{len(entries)} entr{'y' if len(entries) == 1 else 'ies'}; {verification}")
    notify(c, user["id"], f"Your scanned schedule for {schedule._summarize_days([e['day'] for e in entries])} "
                          "was submitted for verification.", "schedule_scan")
    db.log(c, user["id"], "Submitted scanned schedule", f"scan #{scan['id']}: {verification}")
    return _payload(c, scan["id"])


def _apply_official_upload(c, user, draft_row, rows, used_ocr, raw, filename, digest, meta, auto_pub):
    """Record an official admin upload in the scanning history with its source type."""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".webp"):
        return
    source = SOURCE_REVISED if str(filename or "").lower().startswith("revision") else SOURCE_MANAGER
    dates = sorted({d for r in rows for d in (r.get("cells") or {})})
    needs = sum(1 for r in rows if r.get("status") != schedule.STATUS_VERIFIED)
    status = "PUBLISHED" if auto_pub else "REVIEW"
    verification = "VERIFIED" if auto_pub else VERIFY_PENDING
    c.execute(
        "INSERT INTO scan_uploads(uploaded_by, uploader_role, employee_id, source_type, original_filename, "
        "document_id, sha256, meta, schedule_dates, detected_count, entries_count, needs_review, matched_name, "
        "matching_status, verification_status, comparison_status, ocr_confidence, status) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (user["id"], user["role"], None, source, filename, draft_row["document_id"], digest, json.dumps(meta or {}),
         json.dumps(dates), len(rows), 0, needs, None, "OFFICIAL", verification, "OFFICIAL", 1.0, status))


def _scan_routes(c, method, path, query, body, user, need):
    if path == "/api/scan" and method == "POST":
        return _scan_upload(c, user, body, need)

    if path == "/api/scan/confirm" and method == "POST":
        return _scan_confirm(c, user, body, need)

    if path == "/api/scan/cancel" and method == "POST":
        need(user["role"] == "employee", 403, "Employee accounts only.")
        scan = _employee_scan(c, int(body.get("id") or 0), user, need) if str(body.get("id") or "").isdigit() else None
        need(scan, 400, "Choose a scan.")
        need(scan["status"] == "PREVIEW", 400, "Only a scan that is not submitted yet can be cancelled.")
        c.execute("DELETE FROM scan_uploads WHERE id=?", (scan["id"],))
        db.log(c, user["id"], "Cancelled scanned schedule", f"scan #{scan['id']} ({scan['original_filename']})")
        return {"ok": True, "id": scan["id"]}

    if path in ("/api/scan/preview", "/api/scan/result") and method == "GET":
        need(user["role"] == "employee", 403, "Employee accounts only.")
        scan_id = query.get("id")
        scan = _employee_scan(c, scan_id, user, need)
        return _payload(c, scan["id"])

    if path == "/api/scan/history" and method == "GET":
        need(user["role"] == "employee", 403, "Employee accounts only.")
        rows = c.execute(
            "SELECT id, original_filename, created, status, verification_status, comparison_status, matched_name, "
            "matching_status, entries_count, needs_review, schedule_dates FROM scan_uploads "
            "WHERE uploaded_by=? AND employee_id=? AND uploader_role='employee' ORDER BY id DESC LIMIT 50",
            (user["id"], user["id"])).fetchall()
        out = []
        for r in rows:
            try:
                dates = json.loads(r["schedule_dates"] or "[]")
            except ValueError:
                dates = []
            out.append({"id": r["id"], "filename": r["original_filename"], "created": r["created"],
                        "status": r["status"], "verification_status": r["verification_status"],
                        "comparison_status": r["comparison_status"], "matched_name": r["matched_name"],
                        "matching_status": r["matching_status"], "entries_count": r["entries_count"],
                        "needs_review": r["needs_review"], "dates": dates,
                        "entries": _load_entries(c, r["id"], user["id"])})
        return out

    if path == "/api/scan/reviews" and method == "GET":
        need(user["role"] in ("admin", "manager"), 403, "Managers and administrators only.")
        scope = query.get("status", "pending")
        sql = ("SELECT s.id, s.original_filename, s.created, s.status, s.verification_status, s.comparison_status, "
               "s.matched_name, s.matching_status, s.entries_count, s.needs_review, s.schedule_dates, s.ocr_confidence, "
               "s.review_note, s.reviewed_at, s.employee_id, u.name AS employee_name, u.username AS employee_username, "
               "COALESCE(r.name,'') AS reviewed_by_name FROM scan_uploads s JOIN users u ON u.id=s.employee_id "
               "LEFT JOIN users r ON r.id=s.reviewed_by WHERE s.uploader_role='employee'")
        args = []
        if scope == "pending":
            sql += " AND s.status='SUBMITTED'"
        elif scope == "all":
            sql += " AND s.status<>'PREVIEW'"
        elif scope in ("approved", "rejected"):
            sql += " AND s.status=?"
            args.append(scope.upper())
        else:
            sql += " AND s.status!='PREVIEW'"
        sql += " ORDER BY s.id DESC LIMIT 200"
        out = []
        for r in c.execute(sql, args):
            try:
                dates = json.loads(r["schedule_dates"] or "[]")
            except ValueError:
                dates = []
            entries = _load_entries(c, r["id"], r["employee_id"])
            conflicts = sum(1 for e in entries if e.get("comparison_status") == "CONFLICT")
            out.append({"id": r["id"], "filename": r["original_filename"], "created": r["created"],
                        "status": r["status"], "verification_status": r["verification_status"],
                        "comparison_status": r["comparison_status"], "matched_name": r["matched_name"],
                        "matching_status": r["matching_status"], "entries_count": r["entries_count"],
                        "needs_review": r["needs_review"], "dates": dates, "conflicts": conflicts,
                        "employee": {"id": r["employee_id"], "name": r["employee_name"],
                                     "username": r["employee_username"]},
                        "ocr_confidence": r["ocr_confidence"], "review_note": r["review_note"] or "",
                        "reviewed_by": r["reviewed_by_name"] or "", "reviewed_at": r["reviewed_at"]})
        return out

    if path == "/api/scan/review" and method == "GET":
        need(user["role"] in ("admin", "manager"), 403, "Managers and administrators only.")
        scan = _own_scan(c, query.get("id"), user, need, roles=("admin", "manager"))
        payload = _payload(c, scan["id"])
        need(payload, 404, "Scan not found.")
        payload["source_type"] = payload.get("source_type") or SOURCE_EMPLOYEE
        return payload

    if path == "/api/scan/review" and method == "POST":
        need(user["role"] in ("admin", "manager"), 403, "Managers and administrators only.")
        scan = _own_scan(c, body.get("id"), user, need, roles=("admin", "manager"))
        action = str(body.get("action") or "").strip().lower()
        need(action in ("approve", "reject", "save"), 400, "Choose approve, reject or save.")
        need(scan["status"] != "PREVIEW", 400, "This scan was not submitted yet.")
        station_map = stations.load(c)
        stored = _load_entries(c, scan["id"], scan["employee_id"])
        stored_by_day = {e["day"]: e for e in stored}
        entries = stored
        if body.get("entries") is not None:
            entries = _validate_entries(body.get("entries"), stored_by_day, station_map, need)
            for e in entries:
                e["comparison_status"] = None
                e["official_diff"] = []
            official = _official(c, scan["employee_id"], [e["day"] for e in entries])
            _compare(entries, official)
            _save_entries(c, scan["id"], scan["employee_id"], entries)
            note = "Corrected by reviewer"
            _audit(c, scan["id"], user["id"], "CORRECTED", f"{len(entries)} entries; {note}")
        scan = c.execute("SELECT * FROM scan_uploads WHERE id=?", (scan["id"],)).fetchone()
        note = schedule.clean_inline(body.get("note"), 300) or None
        if action == "save":
            if note:
                c.execute("UPDATE scan_uploads SET review_note=? WHERE id=?", (note, scan["id"]))
            verification, comparison = _overall(entries)
            c.execute("UPDATE scan_uploads SET verification_status=?, comparison_status=?, entries_count=?, "
                      "needs_review=? WHERE id=?",
                      (verification, comparison, len(entries),
                       sum(1 for e in entries if e["validation_status"] != "VERIFIED"), scan["id"]))
            db.log(c, user["id"], "Saved scan review corrections", f"scan #{scan['id']}")
            return _payload(c, scan["id"])
        if action == "reject":
            c.execute("UPDATE scan_uploads SET status='REJECTED', verification_status=?, comparison_status=?, "
                      "review_note=?, reviewed_by=?, reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
                      (VERIFY_REJECTED, scan["comparison_status"] or "NO_OFFICIAL_SCHEDULE", note, user["id"], scan["id"]))
            _audit(c, scan["id"], user["id"], "REJECTED", note or "Rejected by reviewer")
            notify(c, scan["employee_id"],
                   f"Your scanned schedule for {schedule._summarize_days([e['day'] for e in entries])} was rejected."
                   + (f" Note: {note}" if note else ""), "schedule_scan")
            db.log(c, user["id"], "Rejected scanned schedule", f"scan #{scan['id']} ({scan['original_filename']})")
            return _payload(c, scan["id"])
        # Approve: write the entries into the official shifts table as a revision.
        need(scan["status"] != "APPROVED", 400, "This scan was already approved.")
        added, updated = _apply_entries(c, scan, entries, user)
        official = _official(c, scan["employee_id"], [e["day"] for e in entries])
        for e in entries:
            e["comparison_status"] = None
            e["official_diff"] = []
        _compare(entries, official)
        _save_entries(c, scan["id"], scan["employee_id"], entries)
        c.execute("UPDATE scan_uploads SET status='APPROVED', verification_status=?, comparison_status='MATCHED', "
                  "review_note=?, reviewed_by=?, reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
                  (VERIFY_VERIFIED, note, user["id"], scan["id"]))
        _audit(c, scan["id"], user["id"], "APPROVED",
               f"Official schedule updated: {len(added)} added, {len(updated)} updated"
               + (f"; {note}" if note else ""))
        db.log(c, user["id"], "Approved scanned schedule",
               f"scan #{scan['id']} for employee #{scan['employee_id']}: {len(added)} new, {len(updated)} updated")
        return _payload(c, scan["id"])

    return None


def route(c, method, path, query, body, user, need):
    return _scan_routes(c, method, path, query, body, user, need)
