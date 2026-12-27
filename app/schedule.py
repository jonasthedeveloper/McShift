"""Schedule parsing, AI extraction review, publishing, revisions and audit records."""
import base64
import binascii
import csv
import hashlib
import io
import json
import mimetypes
import os
import re
import uuid
from datetime import date, datetime
from difflib import SequenceMatcher
from . import db, reader, stations
from .notices import notify
from .http_util import Fail, Reply

CLOCK = re.compile(r"^([01]?\d|2[0-3]):?([0-5]\d)$")
SPLIT = re.compile(r"\s*(?:-|–|—|\bto\b)\s*", re.I)
REST_WORDS = ("OFF", "RD", "REST", "REST DAY", "DAY OFF")
MAX_UPLOAD = 5_000_000
MIME = {".csv": "text/csv", ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg", ".webp": "image/webp",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
OCR_EXTS = (".pdf", ".png", ".jpg", ".jpeg", ".webp")
AI_CONFIDENCE_MIN = 0.75
MAX_DATES = 93
STATUS_VERIFIED = "VERIFIED"
STATUS_REVIEW = "NEEDS REVIEW"
STATUS_UNMATCHED = "UNMATCHED"
STATUS_INVALID = "INVALID"


def norm(s):
    return " ".join(str(s or "").lower().split())


def clean_inline(value, limit=80):
    text = "".join(ch if ch in "\t" or ord(ch) >= 32 else " " for ch in str(value or ""))
    return " ".join(text.split())[:limit]


def mins(t):
    return int(t[:2]) * 60 + int(t[3:])


def span(start, end):
    """Minutes from start to end, wrapping past midnight when needed."""
    return (mins(end) - mins(start)) % 1440


def normalize_time(value):
    m = CLOCK.match(str(value or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def _norm_end(value):
    """End time that accepts 24:00 / 2400 as midnight (00:00)."""
    text = str(value or "").strip()
    if re.fullmatch(r"24:?00", text):
        return "00:00"
    return normalize_time(value)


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
    t = clean_inline(value, 40)
    if not t:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%d/%m/%Y",
                "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y",
                "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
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


# ---------- Employee name matching ----------

def _name_key_variants(name):
    """Normalized name and a variant without a trailing printed date code (e.g. 'MYCA 06/10')."""
    base = norm(name)
    trimmed = re.sub(r"\s+\d{1,2}[/\-.]\d{1,2}\s*$", "", base).strip()
    trimmed = re.sub(r"\s*#\d+\s*$", "", trimmed).strip()
    return base, (trimmed or base)


def _candidates(name, employees):
    a, trimmed = _name_key_variants(name)
    if not a:
        return []
    found = []
    for e in employees:
        b = norm(e.get("name"))
        if not b:
            continue
        if b == a:
            score = 1.0
        elif b == trimmed:
            score = 0.97
        else:
            score = SequenceMatcher(None, a, b).ratio()
            if trimmed != a:
                score = max(score, SequenceMatcher(None, trimmed, b).ratio() * 0.99)
            ta, tb = set(a.split()), set(b.split())
            if ta and tb and (ta <= tb or tb <= ta):
                short, longer = sorted((len(a), len(b)))
                score = max(score, 0.88 + 0.09 * (short / float(longer or 1)))
        if score >= 0.78:
            found.append({"user_id": e["id"], "name": e["name"],
                          "username": e.get("username") or "", "score": round(min(score, 1.0), 2)})
    found.sort(key=lambda x: (-x["score"], x["name"].lower(), x["user_id"]))
    return found[:4]


def _strong_matches(name, employees):
    """Active accounts that clearly own a printed name.

    A printed name (or the name without a trailing date code such as '06/10')
    matches an account when it equals the full name, the username, the username
    without trailing digits, or the first name of a multi-word full name.
    """
    variants = {v for v in _name_key_variants(name) if v}
    if not variants:
        return []
    hits = {}
    for e in employees:
        if not e.get("active", 1):
            continue
        full = norm(e.get("name"))
        uname = norm(e.get("username"))
        keys = set()
        if full:
            keys.add(full)
            parts = full.split()
            if len(parts) > 1:
                keys.add(parts[0])
        if uname:
            keys.add(uname)
            base = re.sub(r"\d+$", "", uname).strip()
            if base:
                keys.add(base)
        if variants & keys:
            hits[e["id"]] = e
    return list(hits.values())


def match_employee(name, employees):
    """Unique real account name/username/first name -> auto match. Close names -> suggestions only."""
    key = norm(name)
    if not key:
        return {"user_id": None, "match_method": "none", "match_candidates": []}
    strong = _strong_matches(name, employees)
    if len(strong) == 1:
        return {"user_id": strong[0]["id"], "match_method": "exact", "match_candidates": []}
    if len(strong) > 1:
        cands = [{"user_id": e["id"], "name": e["name"], "username": e.get("username") or "",
                  "score": 1.0} for e in strong]
        return {"user_id": None, "match_method": "suggested", "match_candidates": cands[:4]}
    exact = [e for e in employees if norm(e.get("name")) == key]
    active_exact = [e for e in exact if e.get("active", 1)]
    if len(exact) == 1 and len(active_exact) == 1:
        return {"user_id": exact[0]["id"], "match_method": "exact", "match_candidates": []}
    if len(exact) > 1:
        cands = [{"user_id": e["id"], "name": e["name"], "username": e.get("username") or "",
                  "score": 1.0} for e in exact]
        for c in _candidates(name, employees):
            if all(x["user_id"] != c["user_id"] for x in cands):
                cands.append(c)
        return {"user_id": None, "match_method": "suggested", "match_candidates": cands[:4]}
    cands = _candidates(name, employees)
    if not cands:
        return {"user_id": None, "match_method": "none", "match_candidates": []}
    return {"user_id": None, "match_method": "suggested", "match_candidates": cands}


def _match_issue(candidates):
    names = ", ".join(f"{c['name']} ({int(round(c['score'] * 100))}%)" for c in candidates[:3])
    return f"Close name match needs review. Possible: {names}"


# ---------- AI payload parsing ----------

def _clamp(value, default=0.5):
    try:
        n = float(value)
    except (TypeError, ValueError):
        return default
    if n != n:  # NaN
        return default
    return max(0.0, min(1.0, n))


def _coerce_break(value, text=None):
    for source in (value, text):
        if source is None or isinstance(source, bool):
            continue
        if isinstance(source, (int, float)) and source == int(source):
            n = int(source)
            return n if 0 <= n <= 480 else None
        s = str(source).strip().lower()
        if not s:
            continue
        m = re.search(r"(\d{1,3})\s*(?:m|min|mins|minute|minutes)\b", s)
        if m:
            n = int(m.group(1))
            return n if 0 <= n <= 480 else None
        m = re.search(r"(\d{1,2}(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours)\b", s)
        if m:
            n = int(round(float(m.group(1)) * 60))
            return n if 0 <= n <= 480 else None
        if s.isdigit():
            n = int(s)
            return n if 0 <= n <= 480 else None
    return None


def _clean_station(value):
    s = clean_inline(value, 40).replace("|", "/")
    return s or None


def _printed_hours(value):
    """Return the printed Hrs value (0 to 24), or None when missing/invalid."""
    if value is None or isinstance(value, bool):
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    if n != n:
        return None
    return round(n, 2) if 0 <= n <= 24 else None


def _block_effective_end(start, end):
    """Minutes from start to end, wrapping past midnight for an overnight block."""
    if not start or not end:
        return None
    return span(start, end)

def _parse_block(item, fallback=None):
    """Return one station block dict from the AI result, or None when empty."""
    src = item if isinstance(item, dict) else {}
    fallback = fallback or {}
    start_raw, end_raw = src.get("start"), src.get("end")
    start = normalize_time(start_raw) if start_raw not in (None, "") else None
    end = _norm_end(end_raw) if end_raw not in (None, "") else None
    unclear = bool(src.get("unclear"))
    if start_raw not in (None, "") and start is None:
        unclear = True
    if end_raw not in (None, "") and end is None:
        unclear = True
    station = _clean_station(src.get("station"))
    raw = clean_inline(src.get("raw"), 120)
    if not (start or end or station or raw):
        return None
    break_minutes = _coerce_break(src.get("break_minutes"), src.get("break_text"))
    break_text = clean_inline(src.get("break_text"), 60) or None
    block = {
        "start": start, "end": end, "station": station, "raw": raw or (station or ""),
        "break_minutes": break_minutes, "break_text": break_text,
        "confidence": round(_clamp(src.get("confidence", fallback.get("confidence")), 0.5), 2),
        "unclear": unclear, "station_unclear": bool(src.get("station_unclear")),
        "reviewed": False, "station_name": None,
    }
    if not start:
        block["unclear"] = True
    if not end:
        block["unclear"] = True
    if not block["station"]:
        block["station_name"] = None
    return block

def _parse_ai_cell(item):
    """Return (text, detail, extra_issue) for one cell object from the AI result.

    A cell holds one or more separate station blocks (for example TS then
    LOBBY, or a split shift). Each block keeps its own start, end and station.
    """
    if not isinstance(item, dict):
        item = {"raw": str(item or "")}
    raw = clean_inline(item.get("raw"), 160)
    conf = _clamp(item.get("confidence"), 0.5)
    unclear = bool(item.get("unclear"))
    station_unclear = bool(item.get("station_unclear"))
    off = bool(item.get("off"))
    empty = bool(item.get("empty"))
    start_raw, end_raw = item.get("start"), item.get("end")
    start = normalize_time(start_raw) if start_raw not in (None, "") else None
    end = _norm_end(end_raw) if end_raw not in (None, "") else None
    if start_raw not in (None, "") and start is None:
        unclear = True
    if end_raw not in (None, "") and end is None:
        unclear = True
    blocks = []
    raw_blocks = item.get("blocks")
    if isinstance(raw_blocks, list) and not off:
        for entry in raw_blocks[:12]:
            block = _parse_block(entry, {"confidence": conf})
            if block:
                blocks.append(block)
    if not off and not blocks and (start or end or item.get("station")):
        single = _parse_block({
            "start": start, "end": end, "station": item.get("station"), "raw": raw,
            "break_minutes": item.get("break_minutes"), "break_text": item.get("break_text"),
            "confidence": conf, "unclear": unclear, "station_unclear": station_unclear,
        })
        if single:
            blocks = [single]
    if not off:
        parsed_raw = parse_cell(raw)
        if parsed_raw and parsed_raw[2]:
            off = True
    if off:
        text = "RD" if re.search(r"\bRD\b", raw.upper()) else "OFF"
        start = end = None
        blocks = []
    elif empty and not start and not end and not blocks:
        text = ""
    elif blocks:
        valid = [b for b in blocks if b.get("start")]
        if valid:
            first = min(valid, key=lambda b: mins(b["start"]))
            start = first["start"]
            best, best_len = None, -1
            for b in valid:
                length = _block_effective_end(b["start"], b.get("end"))
                if length is not None and length > best_len:
                    best, best_len = b, length
            end = best["end"] if best else None
        else:
            start = end = None
        if not start and not end:
            text = "?"
            unclear = True
        elif start and end:
            text = f"{start}-{end}"
        elif start:
            text = start
        else:
            text = "?"
            unclear = True
        for b in blocks:
            if b.get("unclear"):
                unclear = True
            if b.get("station_unclear"):
                station_unclear = True
    elif start and end:
        text = f"{start}-{end}"
    elif start:
        text = start
    elif end:
        text = "?"
        unclear = True
    else:
        parsed = parse_cell(raw)
        if parsed and not parsed[2]:
            start, end = parsed[0], parsed[1]
            text = f"{start}-{end}" if end else start
        else:
            text = "?"
            unclear = True
    if text == "?":
        unclear = True
    station = _clean_station(item.get("station"))
    if blocks:
        names = [b["station"] for b in blocks if b.get("station")]
        station = " / ".join(dict.fromkeys(names)) or None
    if off or text == "":
        station = None
    break_minutes = _coerce_break(item.get("break_minutes"), item.get("break_text"))
    break_text = clean_inline(item.get("break_text"), 60) or None
    if off or text == "":
        break_minutes = break_text = None
        blocks = []
    if len(blocks) == 1:
        if break_minutes is None and blocks[0].get("break_minutes") is not None:
            break_minutes = blocks[0]["break_minutes"]
            break_text = blocks[0].get("break_text") or break_text
    if not blocks and station and (start or end):
        single = _parse_block({"start": start, "end": end, "station": station, "raw": raw,
                               "break_minutes": break_minutes, "break_text": break_text,
                               "confidence": conf, "unclear": unclear,
                               "station_unclear": station_unclear})
        if single:
            blocks = [single]
    detail = {
        "raw": raw, "start": start, "end": end, "off": 1 if off else 0,
        "empty": bool(text == ""), "station": station,
        "break_minutes": break_minutes, "break_text": break_text,
        "confidence": round(conf, 2), "unclear": unclear,
        "station_unclear": station_unclear, "reviewed": False,
        "blocks": blocks,
    }
    return text, detail, None


def parse_ai_schedule(payload, employees, station_map=None):
    """Turn the AI result into draft rows. Returns (rows, meta)."""
    if not isinstance(payload, dict):
        raise ValueError("The reading service returned an unreadable schedule result.")
    raw_employees = payload.get("employees")
    if not isinstance(raw_employees, list) or not raw_employees:
        raise ValueError("No employee rows were found in the document. Check that the image shows the schedule and try a clearer photo.")
    warnings = []
    for w in (payload.get("warnings") or [])[:20]:
        text = clean_inline(w, 200)
        if text and text not in warnings and len(warnings) < 12:
            warnings.append(text)
    layout = clean_inline(payload.get("layout"), 40) or "unknown"
    if layout not in ("date_columns", "hour_timeline", "mixed", "unknown"):
        layout = "unknown"
    dates = []

    def add_date(value):
        day = normalize_day(value)
        if day and day not in dates:
            dates.append(day)
        return day

    for raw_day in (payload.get("dates") or [])[:500]:
        if not add_date(raw_day):
            text = clean_inline(raw_day, 40)
            if text and len(warnings) < 12:
                warnings.append(f"Unreadable date skipped: {text}")

    rows_by_key, ordered = {}, []
    for entry in raw_employees[:1500]:
        if not isinstance(entry, dict):
            continue
        name = clean_inline(entry.get("name"), 120)
        name_conf = round(_clamp(entry.get("name_confidence"), 0.5), 2)
        hours_printed = _printed_hours(entry.get("hours"))
        raw_cells = entry.get("cells")
        if isinstance(raw_cells, dict):
            raw_cells = [dict(v if isinstance(v, dict) else {"raw": str(v)}, date=k) for k, v in raw_cells.items()]
        elif not isinstance(raw_cells, list):
            raw_cells = []
        cells, details, scan_issues = {}, {}, []
        for item in raw_cells:
            if not isinstance(item, dict):
                continue
            day = normalize_day(item.get("date"))
            if not day:
                bad = clean_inline(item.get("date"), 40)
                issue = f"Unreadable date: {bad or 'missing'}"
                if issue not in scan_issues:
                    scan_issues.append(issue)
                continue
            add_date(day)
            text, detail, issue = _parse_ai_cell(item)
            if issue and issue not in scan_issues:
                scan_issues.append(issue)
            if day in cells:
                if cells[day] and text and cells[day] != text:
                    dup_issue = f"Date {day} appears more than once for this employee"
                    if dup_issue not in scan_issues:
                        scan_issues.append(dup_issue)
                elif not cells[day] and text:
                    cells[day], details[day] = text, detail
                continue
            cells[day], details[day] = text, detail
        if not name and not cells:
            continue
        key = norm(name) if name else f"__unnamed_{len(ordered)}"
        if key in rows_by_key:
            row = rows_by_key[key]
            for day, text in cells.items():
                existing = row["cells"].get(day, "")
                if existing and text and existing != text:
                    dup_issue = f"Date {day} appears more than once for this employee"
                    if dup_issue not in row["scan_issues"]:
                        row["scan_issues"].append(dup_issue)
                elif text or detail.get("unclear"):
                    row["cells"][day] = text or existing
                    row["details"][day] = details[day]
            for issue in scan_issues:
                if issue not in row["scan_issues"]:
                    row["scan_issues"].append(issue)
            row["name_confidence"] = min(row["name_confidence"], name_conf)
            if row.get("printed_hours") is None and hours_printed is not None:
                row["printed_hours"] = hours_printed
            continue
        page = entry.get("page")
        row = {"name": name, "user_id": None, "cells": cells, "details": details,
               "source": "ai", "name_confidence": name_conf, "skip": False,
               "printed_hours": hours_printed,
               "scan_issues": scan_issues, "page": page if isinstance(page, int) else None}
        rows_by_key[key] = row
        ordered.append(row)

    if not ordered:
        raise ValueError("No employee rows were found in the document. Check that the image shows the schedule and try a clearer photo.")
    if not dates:
        raise ValueError("No readable schedule dates were found in the document. Check that the date header is visible and try a clearer photo.")
    if len(dates) > MAX_DATES:
        warnings.append(f"More than {MAX_DATES} dates were found. Extra date columns were ignored.")
        dates = dates[:MAX_DATES]

    default_detail = {"raw": "", "start": None, "end": None, "off": 0, "empty": True, "station": None,
                      "break_minutes": None, "break_text": None, "confidence": 1.0,
                      "unclear": False, "station_unclear": False, "reviewed": True}
    rows = []
    for row in ordered:
        for day in dates:
            if day not in row["cells"]:
                row["cells"][day] = ""
                row["details"][day] = dict(default_detail)
        row["cells"] = {day: row["cells"].get(day, "") for day in dates}
        row["details"] = {day: row["details"].get(day, dict(default_detail)) for day in dates}
        match = match_employee(row["name"], employees)
        row.update({"user_id": match["user_id"], "match_method": match["match_method"],
                    "match_candidates": match["match_candidates"],
                    "match_confirmed": match["match_method"] == "exact",
                    "name_reviewed": False})
        rows.append(row)
    flag_rows(rows, employees, station_map)
    meta = {"kind": "ai", "layout": layout, "dates": dates, "warnings": warnings[:12],
            "model": clean_inline(payload.get("_model"), 80) or os.environ.get("OCR_MODEL", reader.DEFAULT_MODEL),
            "year": payload.get("year") if isinstance(payload.get("year"), int) else None}
    return rows, meta


# ---------- Review flags and statuses ----------

def _conf_text(detail):
    return int(round(_clamp(detail.get("confidence"), 0.5) * 100))


def _sanitize_blocks(blocks):
    out = []
    if not isinstance(blocks, list):
        return out
    for item in blocks[:12]:
        if not isinstance(item, dict):
            continue
        start = normalize_time(item.get("start")) if item.get("start") else None
        end = normalize_time(item.get("end")) if item.get("end") else None
        station = _clean_station(item.get("station"))
        out.append({
            "start": start, "end": end, "station": station,
            "station_name": clean_inline(item.get("station_name"), 80) or None,
            "raw": clean_inline(item.get("raw"), 120),
            "break_minutes": _coerce_break(item.get("break_minutes"), item.get("break_text")),
            "break_text": clean_inline(item.get("break_text"), 60) or None,
            "confidence": round(_clamp(item.get("confidence"), 0.5), 2),
            "unclear": bool(item.get("unclear")),
            "station_unclear": bool(item.get("station_unclear")),
            "reviewed": bool(item.get("reviewed")),
        })
    return out


def _calc_minutes(blocks, start=None, end=None, break_minutes=None):
    """Calculated duty minutes from the station blocks (or the single shift)."""
    total = 0
    used = False
    for b in blocks or []:
        if b.get("start") and b.get("end"):
            total += span(b["start"], b["end"]) - (b.get("break_minutes") or 0)
            used = True
    if not used and start and end:
        total = span(start, end) - (break_minutes or 0)
    return max(0, total) if (used or (start and end)) else None


def flag_rows(rows, employees, station_map=None):
    """Add review issues and statuses to every row. Nothing uncertain passes silently."""
    station_map = station_map if station_map is not None else stations.default_map()
    name_count, user_count = {}, {}
    for r in rows:
        if r.get("skip"):
            continue
        key = norm(r.get("name"))
        name_count[key] = name_count.get(key, 0) + 1
        if r.get("user_id"):
            user_count[r["user_id"]] = user_count.get(r["user_id"], 0) + 1
    for r in rows:
        issues = list(r.get("scan_issues") or [])
        low = False
        name = clean_inline(r.get("name"), 120)
        ai = r.get("source") == "ai" or bool(r.get("details"))
        details = r.get("details") if isinstance(r.get("details"), dict) else {}
        if not name:
            issues.append("Employee name is missing")
        elif not r.get("skip") and name_count.get(norm(name), 0) > 1:
            issues.append("Name appears more than once in this document")
        candidates = r.get("match_candidates")
        if not isinstance(candidates, list):
            candidates = []
            if not r.get("user_id") and name:
                candidates = match_employee(name, employees)["match_candidates"]
            r["match_candidates"] = candidates
        if not r.get("user_id"):
            if candidates:
                issues.append(_match_issue(candidates))
            else:
                issues.append("No matching employee account")
        elif not r.get("skip") and user_count.get(r.get("user_id"), 0) > 1:
            issues.append("This account is matched more than once")
        if ai:
            method = str(r.get("match_method") or "none")
            if r.get("user_id") and method != "exact" and not r.get("match_confirmed"):
                issues.append("Confirm the employee match")
            if _clamp(r.get("name_confidence"), 0.5) < AI_CONFIDENCE_MIN and not r.get("name_reviewed"):
                issues.append(f"Employee name is low confidence ({int(round(_clamp(r.get('name_confidence'), 0.5) * 100))}%)")
        for day, cell in (r.get("cells") or {}).items():
            value = str(cell or "").strip()
            detail = details.get(day) if isinstance(details.get(day), dict) else {}
            if ai:
                if not value:
                    if detail.get("empty") and not detail.get("unclear"):
                        continue
                    issues.append(f"Blank entry on {day}")
                    low = True
                    continue
                if "?" in value:
                    issues.append(f"Unclear value on {day}")
                    low = True
                    continue
                parsed = parse_cell(value)
                if parsed is None:
                    issues.append(f"Invalid value on {day}: {value}")
                    low = True
                    continue
                start, end, off = parsed
                reviewed = bool(detail.get("reviewed"))
                blocks = _sanitize_blocks(detail.get("blocks"))
                if not blocks and not off and detail.get("station") and (start or end):
                    blocks = [{"start": start, "end": end, "station": _clean_station(detail.get("station")),
                               "station_name": None, "raw": detail.get("raw") or "",
                               "break_minutes": _coerce_break(detail.get("break_minutes"), detail.get("break_text")),
                               "break_text": clean_inline(detail.get("break_text"), 60) or None,
                               "confidence": _clamp(detail.get("confidence"), 0.5),
                               "unclear": bool(detail.get("unclear")), "station_unclear": bool(detail.get("station_unclear")),
                               "reviewed": reviewed}]
                detail["blocks"] = [] if off else blocks
                if detail.get("unclear") and not reviewed:
                    issues.append(f"Unclear value on {day}")
                    low = True
                if _clamp(detail.get("confidence"), 0.5) < AI_CONFIDENCE_MIN and not reviewed:
                    issues.append(f"Low confidence on {day} ({_conf_text(detail)}%)")
                    low = True
                if not off:
                    if start and not end:
                        issues.append(f"End time is missing on {day}")
                        low = True
                    if detail.get("station_unclear") and not reviewed:
                        issues.append(f"Station unclear on {day}")
                        low = True
                    bm = _coerce_break(detail.get("break_minutes"), detail.get("break_text"))
                    sp = span(start, end) if (start and end) else 0
                    if bm is not None and end and sp and bm >= sp:
                        issues.append(f"Break is longer than the shift on {day}")
                        low = True
                    for b in blocks:
                        code = b.get("station")
                        if code:
                            name, known = stations.lookup(station_map, code)
                            b["station_name"] = (name or "") if known else stations.UNKNOWN
                            if not known and not reviewed and not b.get("reviewed"):
                                issues.append(f"Unknown station on {day}: {code} is not in the station guide (UNKNOWN STATION)")
                        bs, be = b.get("start"), b.get("end")
                        if bs and not be:
                            issues.append(f"End time is missing on {day}")
                            low = True
                        if b.get("unclear") and not reviewed and not b.get("reviewed"):
                            issues.append(f"Unclear value on {day}")
                            low = True
                        if b.get("station_unclear") and not reviewed and not b.get("reviewed"):
                            issues.append(f"Station unclear on {day}")
                            low = True
                        bbm = b.get("break_minutes")
                        if bbm is not None and bs and be and bbm >= span(bs, be):
                            issues.append(f"Break is longer than the shift on {day}")
                            low = True
                    if blocks and any(not b.get("start") for b in blocks):
                        issues.append(f"Missing time-in on {day}")
                        low = True
                    name, known = stations.lookup(station_map, detail.get("station")) if detail.get("station") else (None, True)
                    detail["station_name"] = (name or "") if known else stations.UNKNOWN
                    calc = _calc_minutes(blocks, start, end, bm)
                    detail["calculated_hours"] = round(calc / 60.0, 2) if calc is not None else None
                    ph = _printed_hours(r.get("printed_hours"))
                    if ph and ph > 0 and calc and calc > 0 and not reviewed:
                        if abs(calc / 60.0 - ph) > 0.51:
                            issues.append(f"Declared hours ({ph:g}) do not match calculated hours ({calc / 60.0:.1f}) on {day}")
            else:
                if not value:
                    issues.append(f"Blank entry on {day}")
                    low = True
                elif "?" in value:
                    issues.append(f"Unclear value on {day}")
                    low = True
                elif parse_cell(value) is None:
                    issues.append(f"Invalid value on {day}: {value}")
                    low = True
        r["issues"] = list(dict.fromkeys(issues))
        r["low_confidence"] = low
        r["status"] = _row_status(r, ai, candidates, name, low)
        r["match_status"] = _match_status(r, ai, candidates, name)
    return rows


def _is_invalid_issue(text):
    return text.startswith(("Invalid value", "Unreadable date", "Break is longer", "Blank entry",
                            "Unclear value", "End time is missing", "Date ", "Employee name is missing",
                            "No schedule")) or "appears more than once for this employee" in text


def _row_status(r, ai, candidates, name, low):
    issues = r.get("issues") or []
    if any(_is_invalid_issue(i) for i in issues):
        return STATUS_INVALID
    if not r.get("user_id") and not candidates:
        return STATUS_UNMATCHED
    if issues or not r.get("user_id") or (ai and not r.get("match_confirmed")):
        return STATUS_REVIEW
    return STATUS_VERIFIED


def _match_status(r, ai, candidates, name):
    if not name:
        return STATUS_INVALID
    if r.get("user_id"):
        if ai and r.get("match_method") != "exact" and not r.get("match_confirmed"):
            return STATUS_REVIEW
        return STATUS_VERIFIED
    return STATUS_REVIEW if candidates else STATUS_UNMATCHED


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
    rows = []
    for r in table[1:]:
        name = str(r[0] if r else "").strip()
        cells = {}
        for idx, day in columns:
            cells[day] = str(r[idx + 1]).strip() if idx + 1 < len(r) else ""
        match = match_employee(name, employees)
        rows.append({"name": name, "user_id": match["user_id"], "cells": cells,
                     "source": "table", "match_method": match["match_method"],
                     "match_candidates": match["match_candidates"],
                     "match_confirmed": match["match_method"] == "exact",
                     "name_reviewed": True, "skip": False})
    flag_rows(rows, employees)
    return rows


# ---------- Draft details, saving and publishing ----------

def get_shifts(c, uid, start=None, stop=None):
    sql = ('SELECT day, start, "end", off, station, break_minutes, break_text, revision, published_at '
           'FROM shifts WHERE user_id=?')
    args = [uid]
    if start:
        sql += " AND day>=?"
        args.append(start)
    if stop:
        sql += " AND day<=?"
        args.append(stop)
    rows = [dict(r) for r in c.execute(sql + " ORDER BY day", args)]
    if not rows:
        return rows
    bsql = ('SELECT day, seq, start, "end", station, station_name, break_minutes, break_text '
            'FROM shift_blocks WHERE user_id=?')
    bargs = [uid]
    if start:
        bsql += " AND day>=?"
        bargs.append(start)
    if stop:
        bsql += " AND day<=?"
        bargs.append(stop)
    by_day = {}
    for b in c.execute(bsql + " ORDER BY day, seq, id", bargs):
        item = dict(b)
        item.pop("day", None)
        by_day.setdefault(b["day"], []).append(item)
    for r in rows:
        r["blocks"] = by_day.get(r["day"], [])
    return rows


def _user_name(c, uid):
    if not uid:
        return "-"
    row = c.execute("SELECT name FROM users WHERE id=?", (uid,)).fetchone()
    return row["name"] if row else "-"


def _draft_meta(draft, rows):
    try:
        meta = json.loads(draft["meta"] or "{}")
    except (KeyError, IndexError, ValueError, TypeError):
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    if not meta:
        ext = os.path.splitext(draft["filename"] or "")[1].lower()
        dates = sorted({d for r in rows for d in (r.get("cells") or {})})
        is_ai = ext in OCR_EXTS or any(r.get("source") == "ai" for r in rows)
        meta = {"kind": "ai" if is_ai else "table",
                "layout": "date_columns" if dates else "unknown",
                "dates": dates, "warnings": [], "model": ""}
    if not meta.get("dates"):
        try:
            meta["dates"] = sorted({d for r in rows for d in (r.get("cells") or {})})
        except Exception:
            meta["dates"] = []
    return meta


def _refresh_matches(rows, employees):
    """Match stored rows again against current accounts (accounts can register later)."""
    changed = False
    for r in rows:
        if r.get("skip") or r.get("user_id") or r.get("match_confirmed"):
            continue
        m = match_employee(r.get("name"), employees)
        if m["user_id"] and m["match_method"] == "exact":
            r["user_id"] = m["user_id"]
            r["match_method"] = "exact"
            r["match_confirmed"] = True
            r["name_reviewed"] = True
            r["match_candidates"] = []
            changed = True
        elif m.get("match_candidates") != r.get("match_candidates"):
            r["match_candidates"] = m["match_candidates"]
            changed = True
    return changed


def auto_publish_rows(rows, employees):
    """Return prepared rows when an AI upload can publish without review, else None.

    Ready rows match one active registered employee account and every value is
    clear (verified, no issues, valid time, in the station guide). Rows that match
    no account at all are skipped. Close-name suggestions, duplicate accounts and
    uncertain or flagged rows stay in review.
    """
    active = {e["id"] for e in employees if e.get("active", 1)}
    prepared, seen, matched, entries = [], set(), 0, 0
    for src in rows:
        r = json.loads(json.dumps(src))
        if r.get("skip") or not r.get("user_id"):
            if r.get("match_candidates"):
                return None
            r["skip"] = True
            prepared.append(r)
            continue
        uid = r["user_id"]
        if uid not in active or uid in seen:
            return None
        seen.add(uid)
        if r.get("status") != STATUS_VERIFIED or r.get("issues"):
            return None
        matched += 1
        for text in (r.get("cells") or {}).values():
            value = str(text or "").strip()
            if not value:
                continue
            parsed = parse_cell(value)
            if parsed is None:
                return None
            if not parsed[2]:
                entries += 1
        prepared.append(r)
    if not matched or not entries:
        return None
    return prepared


def draft_detail(c, draft, employees=None):
    rows = json.loads(draft["rows"])
    if employees is None:
        employees = employee_list(c)
    if not draft["published"] and _refresh_matches(rows, employees):
        c.execute("UPDATE drafts SET rows=? WHERE id=?", (json.dumps(rows), draft["id"]))
    station_map = stations.load(c)
    flag_rows(rows, employees, station_map)
    ext = os.path.splitext(draft["filename"] or "")[1].lower()
    meta = _draft_meta(draft, rows)
    keys = draft.keys()
    return {
        "stations": station_map,
        "id": draft["id"], "filename": draft["filename"], "rows": rows,
        "source": draft["source"] or "", "published": bool(draft["published"]),
        "created": draft["created"], "published_at": draft["published_at"],
        "document_id": draft["document_id"],
        "ocr": ext in OCR_EXTS or meta.get("kind") == "ai",
        "meta": meta,
        "uploaded_by": _user_name(c, draft["uploaded_by"] if "uploaded_by" in keys else None),
        "reviewed_by": _user_name(c, draft["reviewed_by"] if "reviewed_by" in keys else None),
        "reviewed_at": draft["reviewed_at"] if "reviewed_at" in keys else None,
        "edited_by": _user_name(c, draft["edited_by"] if "edited_by" in keys else None),
        "edited_at": draft["edited_at"] if "edited_at" in keys else None,
        "published_by": _user_name(c, draft["published_by"] if "published_by" in keys else None),
    }


def _sanitize_detail(d):
    d = d if isinstance(d, dict) else {}
    return {
        "raw": clean_inline(d.get("raw"), 160),
        "start": normalize_time(d.get("start")) if d.get("start") else None,
        "end": normalize_time(d.get("end")) if d.get("end") else None,
        "off": 1 if d.get("off") else 0,
        "empty": bool(d.get("empty")),
        "station": _clean_station(d.get("station")),
        "break_minutes": _coerce_break(d.get("break_minutes"), d.get("break_text")),
        "break_text": clean_inline(d.get("break_text"), 60) or None,
        "confidence": round(_clamp(d.get("confidence"), 1.0), 2),
        "unclear": bool(d.get("unclear")),
        "station_unclear": bool(d.get("station_unclear")),
        "reviewed": bool(d.get("reviewed")),
        "blocks": _sanitize_blocks(d.get("blocks")),
        "station_name": clean_inline(d.get("station_name"), 80) or None,
        "calculated_hours": d.get("calculated_hours") if isinstance(d.get("calculated_hours"), (int, float)) else None,
    }


def _safe_saved_rows(rows, original, valid_ids, need):
    need(isinstance(rows, list) and len(rows) == len(original), 400, "Rows do not match the draft.")
    out = []
    for r, o in zip(rows, original):
        need(isinstance(r, dict) and isinstance(r.get("cells", {}), dict), 400, "Invalid row data.")
        uid = r.get("user_id")
        if uid in ("", None):
            uid = None
        else:
            try:
                uid = int(uid)
            except (TypeError, ValueError):
                uid = None
            need(uid in valid_ids, 400, "Choose an employee account from the list, or leave the row unmatched.")
        ai = o.get("source") == "ai" or bool(o.get("details") or r.get("details"))
        orig_cells = o.get("cells") or {}
        src_cells = r.get("cells") or {}
        cells = {day: clean_inline(src_cells.get(day, orig_cells.get(day, "")), 80) for day in orig_cells}
        row = {"name": clean_inline(r.get("name", o.get("name")), 120), "user_id": uid, "cells": cells,
               "source": "ai" if ai else "table",
               "skip": bool(r.get("skip")),
               "match_method": clean_inline(r.get("match_method"), 20) or o.get("match_method") or "none",
               "match_confirmed": bool(r.get("match_confirmed", o.get("match_confirmed"))),
               "name_reviewed": bool(r.get("name_reviewed", o.get("name_reviewed"))),
               "name_confidence": round(_clamp(r.get("name_confidence", o.get("name_confidence")), 1.0), 2)}
        if ai:
            ph = _printed_hours(r.get("printed_hours", o.get("printed_hours")))
            if ph is not None:
                row["printed_hours"] = ph
        if norm(row["name"]) == norm(o.get("name")):
            if isinstance(o.get("match_candidates"), list):
                row["match_candidates"] = o["match_candidates"]
            elif isinstance(r.get("match_candidates"), list):
                row["match_candidates"] = r["match_candidates"]
        if isinstance(o.get("scan_issues"), list):
            row["scan_issues"] = [clean_inline(x, 160) for x in o["scan_issues"][:20]]
        if ai:
            orig_details = o.get("details") or {}
            src_details = r.get("details") if isinstance(r.get("details"), dict) else {}
            details = {}
            for day in orig_cells:
                merged = dict(orig_details.get(day) or {})
                update = src_details.get(day) if isinstance(src_details.get(day), dict) else {}
                for key in ("raw", "start", "end", "off", "empty", "station", "break_minutes",
                            "break_text", "confidence", "unclear", "station_unclear", "reviewed", "blocks"):
                    if key in update:
                        merged[key] = update[key]
                details[day] = _sanitize_detail(merged)
            row["details"] = details
        out.append(row)
    return out


def _summarize_days(days):
    days = sorted(set(days))
    if len(days) == 1:
        return days[0]
    return f"{days[0]} to {days[-1]} ({len(days)} days)"


def _row_fingerprint(r):
    cells = r.get("cells") or {}
    details = r.get("details") or {}
    keys = sorted(cells)
    return (clean_inline(r.get("name"), 120), r.get("user_id"), bool(r.get("skip", False)),
            tuple((k, str(cells.get(k) or "").strip(),
                   json.dumps(details.get(k) or {}, sort_keys=True)) for k in keys))


def _rows_changed(submitted, original):
    if len(submitted) != len(original):
        return True
    return any(_row_fingerprint(a) != _row_fingerprint(b) for a, b in zip(submitted, original))


def publish(c, draft, rows, user, need):
    employees = {r["id"]: dict(r) for r in c.execute(
        "SELECT id, name, username, active FROM users WHERE role='employee'")}
    original = json.loads(draft["rows"])
    draft_meta = _draft_meta(draft, original)
    station_map = stations.load(c)
    need(isinstance(rows, list) and len(rows) == len(original), 400, "Rows do not match the draft.")
    seen, plan, stored_rows = set(), [], []
    for r, o in zip(rows, original):
        need(isinstance(r, dict) and isinstance(r.get("cells", {}), dict), 400, "Invalid row data.")
        label = clean_inline(o.get("name") or r.get("name"), 80) or "row"
        orig_cells = o.get("cells") or {}
        src_cells = r.get("cells") or {}
        orig_details = o.get("details") if isinstance(o.get("details"), dict) else {}
        src_details = r.get("details") if isinstance(r.get("details"), dict) else {}
        ai_row = bool(o.get("source") == "ai" or o.get("details") or r.get("details")
                      or draft_meta.get("kind") == "ai")
        skip = bool(r.get("skip", False))
        if skip:
            skip_cells = {day: clean_inline(src_cells.get(day, orig_cells.get(day, "")), 80) for day in orig_cells}
            stored = {"name": clean_inline(r.get("name", o.get("name")), 120), "user_id": None,
                      "cells": skip_cells, "skip": True, "source": "ai" if ai_row else "table"}
            if ai_row:
                skip_hours = _printed_hours(o.get("printed_hours", r.get("printed_hours")))
                if skip_hours is not None:
                    stored["printed_hours"] = skip_hours
                stored["details"] = {day: _sanitize_detail(
                    dict(orig_details.get(day) or {}, **(src_details.get(day) or {}))) for day in orig_cells}
                stored.update({
                    "match_method": clean_inline(r.get("match_method") or o.get("match_method"), 20) or "none",
                    "match_confirmed": bool(r.get("match_confirmed", o.get("match_confirmed"))),
                    "name_reviewed": bool(r.get("name_reviewed", o.get("name_reviewed"))),
                    "name_confidence": round(_clamp(r.get("name_confidence", o.get("name_confidence")), 0.5), 2),
                })
                if isinstance(o.get("match_candidates"), list):
                    stored["match_candidates"] = o["match_candidates"]
                if isinstance(o.get("scan_issues"), list):
                    stored["scan_issues"] = o["scan_issues"]
            stored_rows.append(stored)
            continue
        uid = r.get("user_id")
        try:
            uid = int(uid)
        except (TypeError, ValueError):
            uid = None
        need(uid in employees and uid not in seen, 400,
             f"Match {o.get('name') or 'each row'} to one employee account. Each account can be used once.")
        seen.add(uid)
        cells, stored_details = {}, {}
        for day in orig_cells:
            text = clean_inline(src_cells.get(day, ""), 80)
            detail = dict(orig_details.get(day) or {})
            if isinstance(src_details.get(day), dict):
                detail.update(src_details[day])
            if ai_row:
                if text == "":
                    if detail.get("unclear") and not detail.get("reviewed"):
                        need(False, 400, f"Fix {label} on {day}: the entry is unclear. Correct it or mark it OFF.")
                    if detail.get("empty") or (orig_details.get(day) or {}).get("empty"):
                        cells[day] = ""
                        stored_details[day] = _sanitize_detail(dict(detail, empty=True, reviewed=True))
                        continue
                    need(False, 400, f"Fix {label} on {day}: the entry is blank. Enter the time, OFF, or confirm that it is empty.")
                value = parse_cell(text)
                need(value, 400, f"Fix {label} on {day}: use 07:00-15:00, 07:00 (end not listed) or OFF.")
                start, end, off = value
                reviewed = bool(detail.get("reviewed"))
                if not reviewed:
                    if detail.get("unclear"):
                        need(False, 400, f"Review {label} on {day}: the entry is marked unclear. Correct it or confirm the row first.")
                    if detail.get("station_unclear") and not off:
                        need(False, 400, f"Review {label} on {day}: the station is marked unclear. Correct it or confirm the row first.")
                    if _clamp(detail.get("confidence"), 0.5) < AI_CONFIDENCE_MIN:
                        need(False, 400, f"Review {label} on {day}: the reading confidence is low. Correct it or confirm the row first.")
                    if not off and start and not end:
                        need(False, 400, f"Fix {label} on {day}: add the end time, or confirm the row if no end time is printed.")
                station = None
                break_minutes = break_text = None
                blocks = []
                if not off:
                    station = _clean_station(detail.get("station"))
                    break_minutes = _coerce_break(detail.get("break_minutes"), detail.get("break_text"))
                    break_text = clean_inline(detail.get("break_text"), 60) or None
                    if break_minutes is not None:
                        need(0 <= break_minutes <= 480, 400,
                             f"Fix break time for {label} on {day}: use minutes from 0 to 480.")
                        if end and span(start, end) and break_minutes >= span(start, end):
                            need(False, 400, f"Fix break time for {label} on {day}: the break is longer than the shift.")
                    blocks = _sanitize_blocks(detail.get("blocks"))
                    for b in blocks:
                        need(b.get("start") and b.get("end"), 400,
                             f"Fix {label} on {day}: every station block needs a start and end time.")
                        code = b.get("station")
                        name, known = stations.lookup(station_map, code) if code else (None, True)
                        b["station_name"] = ((name or "") if known else stations.UNKNOWN) if code else None
                        if not reviewed:
                            if code and not known and not b.get("reviewed"):
                                need(False, 400, f"Review {label} on {day}: station {code} is not in the station guide "
                                                 f"(UNKNOWN STATION). Correct it or confirm the row first.")
                            if b.get("unclear") and not b.get("reviewed"):
                                need(False, 400, f"Review {label} on {day}: a station block is marked unclear. "
                                                 f"Correct it or confirm the row first.")
                            if b.get("station_unclear") and not b.get("reviewed"):
                                need(False, 400, f"Review {label} on {day}: a station is marked unclear. "
                                                 f"Correct it or confirm the row first.")
                            bbm = b.get("break_minutes")
                            if bbm is not None and bbm >= span(b["start"], b["end"]):
                                need(False, 400, f"Fix break time for {label} on {day}: the break is longer than the block.")
                    calc = _calc_minutes(blocks, start, end, break_minutes)
                    ph = _printed_hours(o.get("printed_hours", r.get("printed_hours")))
                    if not reviewed and ph and ph > 0 and calc and abs(calc / 60.0 - ph) > 0.51:
                        need(False, 400, f"Review {label} on {day}: declared hours ({ph:g}) do not match "
                                         f"calculated hours ({calc / 60.0:.1f}). Correct the entry or confirm the row first.")
                cells[day] = text
                plan.append((uid, day, start, end, off, station, break_minutes, break_text, blocks))
                stored_details[day] = _sanitize_detail({
                    "raw": detail.get("raw") or (orig_details.get(day) or {}).get("raw") or text,
                    "start": start, "end": end, "off": off, "empty": False, "station": station,
                    "break_minutes": break_minutes, "break_text": break_text,
                    "confidence": 1.0 if reviewed else _clamp(detail.get("confidence"), 0.5),
                    "unclear": False if reviewed else bool(detail.get("unclear")),
                    "station_unclear": False if reviewed else bool(detail.get("station_unclear")),
                    "reviewed": True, "blocks": blocks,
                })
            else:
                value = parse_cell(text)
                need(value, 400, f"Fix {o.get('name') or 'row'} on {day}: use 17:00-21:00, 17:00 (end not listed) or OFF.")
                plan.append((uid, day, value[0], value[1], value[2], None, None, None, []))
                cells[day] = text
        stored = {"name": clean_inline(o.get("name") or r.get("name"), 120), "user_id": uid, "cells": cells,
                  "source": "ai" if ai_row else "table"}
        if ai_row:
            stored["details"] = stored_details
            keep_hours = _printed_hours(o.get("printed_hours", r.get("printed_hours")))
            if keep_hours is not None:
                stored["printed_hours"] = keep_hours
            stored.update({
                "match_method": "exact" if o.get("match_method") == "exact" else "manual",
                "match_confirmed": True, "name_reviewed": True,
                "name_confidence": round(_clamp(o.get("name_confidence", r.get("name_confidence")), 1.0), 2),
            })
            if isinstance(o.get("match_candidates"), list):
                stored["match_candidates"] = o["match_candidates"]
        stored_rows.append(stored)

    need(bool(plan), 400, "Nothing to publish. Match at least one row with schedule entries.")

    added, updated = {}, {}
    for uid, day, start, end, off, station, break_minutes, break_text, blocks in plan:
        c.execute("DELETE FROM shift_blocks WHERE user_id=? AND day=?", (uid, day))
        if not off:
            for seq, b in enumerate(blocks):
                c.execute("INSERT INTO shift_blocks(user_id, day, seq, start, \"end\", station, station_name, "
                          "break_minutes, break_text) VALUES(?,?,?,?,?,?,?,?,?)",
                          (uid, day, seq, b.get("start"), b.get("end"), b.get("station"),
                           b.get("station_name"), b.get("break_minutes"), b.get("break_text")))
        old = c.execute('SELECT start, "end", off, station, break_minutes, break_text '
                        'FROM shifts WHERE user_id=? AND day=?', (uid, day)).fetchone()
        if old is None:
            c.execute('INSERT INTO shifts(user_id, day, start, "end", off, station, break_minutes, break_text) '
                      'VALUES(?,?,?,?,?,?,?,?)',
                      (uid, day, start, end, off, station, break_minutes, break_text))
            added.setdefault(uid, []).append(day)
        elif (old["start"], old["end"], old["off"], old["station"],
              old["break_minutes"], old["break_text"]) != (start, end, off, station, break_minutes, break_text):
            c.execute('UPDATE shifts SET start=?, "end"=?, off=?, station=?, break_minutes=?, break_text=?, '
                      'revision=revision+1, published_at=CURRENT_TIMESTAMP WHERE user_id=? AND day=?',
                      (start, end, off, station, break_minutes, break_text, uid, day))
            c.execute("INSERT INTO revisions(user_id, day, old_start, old_end, old_off, new_start, new_end, new_off, "
                      "old_station, new_station, old_break, new_break, changed_by) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (uid, day, old["start"], old["end"], old["off"], start, end, off,
                       old["station"], station, old["break_minutes"], break_minutes, user["id"]))
            updated.setdefault(uid, []).append(day)

    for uid, days in added.items():
        notify(c, uid, f"New schedule published for {_summarize_days(days)}.", "schedule_new")
    for uid, days in updated.items():
        notify(c, uid, f"Your schedule was updated for {_summarize_days(days)}.", "schedule_update")

    changed = _rows_changed(rows, original)
    c.execute(
        "UPDATE drafts SET rows=?, published=1, published_at=CURRENT_TIMESTAMP, published_by=?, "
        "reviewed_by=?, reviewed_at=CURRENT_TIMESTAMP"
        + (", edited_by=?, edited_at=CURRENT_TIMESTAMP" if changed else "") + " WHERE id=?",
        ([json.dumps(stored_rows), user["id"], user["id"]]
         + ([user["id"]] if changed else []) + [draft["id"]]))
    c.execute("INSERT INTO publications(draft_id, filename, published_by, employees, entries, updates) VALUES(?,?,?,?,?,?)",
              (draft["id"], draft["filename"], user["id"], len(seen), len(plan),
               sum(len(v) for v in updated.values())))
    c.execute(
        "UPDATE scan_uploads SET status='PUBLISHED', verification_status='VERIFIED', entries_count=?, "
        "needs_review=0 WHERE id=(SELECT id FROM scan_uploads WHERE uploader_role<>'employee' "
        "AND original_filename=? AND document_id IS ? ORDER BY id DESC LIMIT 1)",
        (len(plan), draft["filename"], draft["document_id"] if "document_id" in draft.keys() else None))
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
            "SELECT d.id, d.filename, d.published, d.created, d.published_at, d.document_id, d.rows, d.meta, "
            "d.reviewed_at, d.edited_at, "
            "COALESCE(uu.name,'-') AS uploaded_by_name, COALESCE(pu.name,'-') AS published_by_name, "
            "COALESCE(ru.name,'-') AS reviewed_by_name, COALESCE(eu.name,'-') AS edited_by_name "
            "FROM drafts d LEFT JOIN users uu ON uu.id=d.uploaded_by LEFT JOIN users pu ON pu.id=d.published_by "
            "LEFT JOIN users ru ON ru.id=d.reviewed_by LEFT JOIN users eu ON eu.id=d.edited_by "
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
                        "published_by": r["published_by_name"], "reviewed_by": r["reviewed_by_name"],
                        "edited_by": r["edited_by_name"], "reviewed_at": r["reviewed_at"],
                        "edited_at": r["edited_at"], "employees": len(parsed),
                        "days": len(parsed[0].get("cells", {})) if parsed else 0})
        return out

    if path == "/api/draft" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        draft = c.execute("SELECT * FROM drafts WHERE id=?", (body.get("id"),)).fetchone()
        need(draft, 404, "Draft not found.")
        return draft_detail(c, draft)

    if path == "/api/draft/save" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        draft = c.execute("SELECT * FROM drafts WHERE id=? AND published=0", (body.get("id"),)).fetchone()
        need(draft, 404, "Draft not found or already published.")
        employees = employee_list(c)
        original = json.loads(draft["rows"])
        rows = _safe_saved_rows(body.get("rows"), original, {e["id"] for e in employees}, need)
        c.execute("UPDATE drafts SET rows=?, edited_by=?, edited_at=CURRENT_TIMESTAMP WHERE id=?",
                  (json.dumps(rows), user["id"], draft["id"]))
        db.log(c, user["id"], "Edited schedule draft", f"draft #{draft['id']} ({draft['filename']})")
        row = c.execute("SELECT * FROM drafts WHERE id=?", (draft["id"],)).fetchone()
        return draft_detail(c, row, employees)

    if path == "/api/upload" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        filename = os.path.basename(str(body.get("filename", "schedule")).replace("\\", "/")).strip()[:120] or "schedule"
        try:
            raw = base64.b64decode(str(body.get("data", "")), validate=True)
        except (ValueError, binascii.Error):
            need(False, 400, "The file could not be read.")
        need(raw, 400, "The file is empty.")
        need(len(raw) <= MAX_UPLOAD, 413, "File is larger than 5 MB.")
        digest = hashlib.sha256(raw).hexdigest()
        duplicate = c.execute(
            "SELECT d.id, d.filename, d.published, d.created FROM documents doc JOIN drafts d ON d.document_id=doc.id "
            "WHERE doc.sha256=? AND doc.id=(SELECT MAX(id) FROM documents WHERE sha256=?) "
            "ORDER BY d.id ASC LIMIT 1", (digest, digest)).fetchone()
        if duplicate and not body.get("allow_duplicate"):
            created = str(duplicate["created"] or "")[:16]
            raise Fail(409,
                       f"This exact file was already uploaded as draft #{duplicate['id']} ({duplicate['filename']})"
                       + (f" on {created} UTC" if created else "")
                       + ". Open that draft to review it, or upload again as a new draft to revise the schedule.",
                       {"duplicate": {"draft_id": duplicate["id"], "filename": duplicate["filename"],
                                      "published": bool(duplicate["published"]), "created": duplicate["created"]}})
        employees = employee_list(c)
        try:
            payload, used_ocr = reader.read(raw, filename)
            if used_ocr:
                if not isinstance(payload, dict):
                    raise ValueError("The reading service returned an unreadable schedule result.")
                rows, meta = parse_ai_schedule(payload, employees, stations.load(c))
                text = json.dumps(payload, ensure_ascii=False)
            else:
                rows = parse_csv(payload, employees)
                text = payload
                dates = sorted({d for r in rows for d in (r.get("cells") or {})})
                meta = {"kind": "table", "layout": "date_columns" if dates else "unknown",
                        "dates": dates, "warnings": [], "model": ""}
        except ValueError as e:
            raise Fail(400, f"Could not read the file. {e}")
        ext = os.path.splitext(filename)[1].lower()
        if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".xlsx", ".csv"):
            ext = ".bin"
        stored = uuid.uuid4().hex + ext
        folder = os.path.join(db.STORAGE, "documents")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, stored), "wb") as f:
            f.write(raw)
        mime = MIME.get(ext) or mimetypes.guess_type("x" + ext)[0] or "application/octet-stream"
        doc = c.execute("INSERT INTO documents(filename, stored_name, mime, size, sha256, ocr_meta, uploaded_by) "
                        "VALUES(?,?,?,?,?,?,?)",
                        (filename, stored, mime, len(raw), digest, json.dumps(meta), user["id"]))
        draft = c.execute("INSERT INTO drafts(filename, rows, source, meta, document_id, uploaded_by) "
                          "VALUES(?,?,?,?,?,?)",
                          (filename, json.dumps(rows), text, json.dumps(meta), doc.lastrowid, user["id"]))
        draft_row = c.execute("SELECT * FROM drafts WHERE id=?", (draft.lastrowid,)).fetchone()
        db.log(c, user["id"], "Uploaded schedule",
               f"{filename} ({len(raw)} bytes, {'AI scan' if used_ocr else 'direct read'}); "
               f"draft #{draft_row['id']}, {len(rows)} employee row(s)")
        auto_pub = None
        if used_ocr:
            prepared = auto_publish_rows(rows, employees)
            if prepared is not None:
                try:
                    auto_pub = publish(c, draft_row, prepared, user, need)
                except Fail:
                    auto_pub = None
        try:
            from . import scan as scan_mod
            scan_mod._apply_official_upload(c, user, draft_row, rows, used_ocr, raw, filename, digest, meta, auto_pub)
        except Exception as exc:  # scanning history must not block an official upload
            print("Official scan history note:", repr(exc))
        row = c.execute("SELECT * FROM drafts WHERE id=?", (draft.lastrowid,)).fetchone()
        result = draft_detail(c, row, employees)
        result["ocr"] = used_ocr
        result["auto_published"] = bool(auto_pub)
        if auto_pub:
            result["auto_result"] = auto_pub
        return result

    if path == "/api/publish" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        draft = c.execute("SELECT * FROM drafts WHERE id=? AND published=0", (body.get("id"),)).fetchone()
        need(draft, 404, "Draft not found or already published.")
        return publish(c, draft, body.get("rows"), user, need)

    if path == "/api/draft/cancel" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        draft = c.execute("SELECT * FROM drafts WHERE id=?", (body.get("id"),)).fetchone()
        need(draft, 404, "Draft not found.")
        need(not draft["published"], 400, "A published schedule cannot be cancelled. Use Create revision instead.")
        c.execute("DELETE FROM drafts WHERE id=?", (draft["id"],))
        c.execute("UPDATE scan_uploads SET status='CANCELLED' WHERE id=(SELECT id FROM scan_uploads "
                  "WHERE uploader_role<>'employee' AND original_filename=? AND document_id IS ? "
                  "AND status='REVIEW' ORDER BY id DESC LIMIT 1)",
                  (draft["filename"], draft["document_id"] if "document_id" in draft.keys() else None))
        db.log(c, user["id"], "Cancelled schedule upload",
               f"draft #{draft['id']} ({draft['filename']})")
        return {"ok": True, "id": draft["id"]}

    if path == "/api/revise" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        old = c.execute("SELECT * FROM drafts WHERE id=?", (body.get("id"),)).fetchone()
        need(old, 404, "Schedule not found.")
        name = (old["filename"] or "schedule")
        if not name.lower().startswith("revision"):
            name = f"Revision of {name}"
        meta = old["meta"] if "meta" in old.keys() else None
        cur = c.execute("INSERT INTO drafts(filename, rows, source, meta, document_id, uploaded_by) VALUES(?,?,?,?,?,?)",
                        (name[:120], old["rows"], old["source"], meta, old["document_id"], user["id"]))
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
            "SELECT r.id, r.day, r.old_start, r.old_end, r.old_off, r.new_start, r.new_end, r.new_off, "
            "r.old_station, r.new_station, r.old_break, r.new_break, r.changed_at, "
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
