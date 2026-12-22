"""Report data and downloadable exports (CSV, XLSX and PDF) built with the standard library."""
import io
import zipfile
from datetime import date, datetime
from xml.sax.saxutils import escape as xml_escape
from . import db, salary
from .http_util import Reply

TYPES = ("schedules", "overtime", "approved_overtime", "salary", "publications", "activity")
TITLES = {
    "schedules": "Employee Schedules",
    "overtime": "Overtime Requests",
    "approved_overtime": "Approved Overtime Records",
    "salary": "Cutoff Salary Estimates",
    "publications": "Schedule Publication History",
    "activity": "Activity Log",
}


def _data(c, rtype, query):
    if rtype == "schedules":
        cols = ["Employee", "Username", "Date", "Start", "End", "Status", "Revision", "Published"]
        rows = []
        for r in c.execute('SELECT u.name, u.username, s.day, s.start, s."end", s.off, s.revision, s.published_at '
                           'FROM shifts s JOIN users u ON u.id=s.user_id ORDER BY s.day, u.name COLLATE NOCASE'):
            status = "Rest day" if r["off"] else ("Duty" if r["end"] else "End not listed")
            rows.append([r["name"], r["username"], r["day"], r["start"] or "", r["end"] or "", status,
                         r["revision"], r["published_at"] or ""])
    elif rtype in ("overtime", "approved_overtime"):
        where = "WHERE o.status='approved' " if rtype == "approved_overtime" else ""
        cols = ["Reference", "Employee", "Date", "Original shift", "Requested extension", "Additional hours",
                "Reason", "Status", "Submitted", "Manager", "Decided", "Remarks"]
        rows = []
        for r in c.execute(
                "SELECT o.*, u.name AS employee_name, u.username, m.name AS manager_name FROM overtime o "
                "JOIN users u ON u.id=o.user_id LEFT JOIN users m ON m.id=o.manager_id " + where + "ORDER BY o.id DESC"):
            orig = f"{r['start'] or ''}-{r['old_end'] or ''}"
            ext = f"{r['ext_start'] or r['old_end'] or ''}-{r['new_end'] or ''}"
            rows.append([r["ref"] or f"#{r['id']}", r["employee_name"], r["day"], orig, ext,
                         round((r["minutes"] or 0) / 60, 2), r["reason"] or "", r["status"],
                         r["created"] or "", r["manager_name"] or "", r["decided"] or "", r["remarks"] or ""])
    elif rtype == "salary":
        month = query.get("month") or date.today().strftime("%Y-%m")
        half = query.get("half") or (1 if date.today().day <= 15 else 2)
        try:
            first, last = salary.cutoff_bounds(month, half)
        except (ValueError, TypeError):
            raise ValueError("Choose a valid month and cutoff.")
        cols = ["Employee", "Username", "Cutoff", "Scheduled hours", "Scheduled pay (PHP)",
                "Approved OT hours", "Overtime pay (PHP)", "Unpriced OT hours",
                "Pending OT hours (not counted)", "Total estimate (PHP)", "Note"]
        rows = []

        def _need(cond, code, msg):
            if not cond:
                raise ValueError(msg)

        for p in c.execute("SELECT id, name, username FROM users WHERE role='employee' AND active=1 ORDER BY name COLLATE NOCASE"):
            s = salary.salary(c, p["id"], month, int(half), _need)
            rows.append([p["name"], p["username"], f"{first.isoformat()} to {last.isoformat()}",
                         s["scheduled_hours"], s["scheduled_pay"], s["approved_overtime_hours"],
                         s["overtime_pay"] if s["has_overtime_rate"] else "No overtime rate set",
                         s["unpriced"], s["pending_overtime_hours"], s["total"],
                         "Estimate only, not official payroll"])
    elif rtype == "publications":
        cols = ["ID", "Document", "Published by", "Employees", "Entries", "Updated entries", "Published at"]
        rows = [[r["id"], r["filename"] or "", r["published_by_name"], r["employees"], r["entries"] or 0,
                 r["updates"] or 0, r["created"]] for r in c.execute(
            "SELECT p.*, COALESCE(u.name,'-') AS published_by_name FROM publications p "
            "LEFT JOIN users u ON u.id=p.published_by ORDER BY p.id DESC")]
    else:
        cols = ["ID", "Time (UTC)", "User", "Action", "Details"]
        rows = [[r["id"], r["created"], r["username"], r["action"], r["details"] or ""] for r in c.execute(
            "SELECT l.id, l.created, l.action, l.details, COALESCE(u.username,'system') AS username "
            "FROM logs l LEFT JOIN users u ON u.id=l.user_id ORDER BY l.id DESC LIMIT 1000")]
    return cols, [[str(x) if x is not None else "" for x in row] for row in rows]


def _csv_cell(value):
    """Stop spreadsheet apps from treating free-text cells as formulas."""
    text = str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def to_csv(columns, rows):
    out = io.StringIO()
    import csv
    w = csv.writer(out)
    w.writerow(columns)
    w.writerows([[_csv_cell(value) for value in row] for row in rows])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def _col_name(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def to_xlsx(sheet_title, columns, rows):
    def xml_text(value):
        cleaned = "".join(ch for ch in str(value) if ch in "\t\n\r" or ord(ch) >= 32)
        return xml_escape(cleaned)

    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
    for ri, row in enumerate([columns] + rows, start=1):
        out.append(f'<row r="{ri}">')
        for ci, value in enumerate(row, start=1):
            ref = f"{_col_name(ci)}{ri}"
            out.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{xml_text(value)}</t></is></c>')
        out.append("</row>")
    out.append("</sheetData></worksheet>")

    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '</Types>'),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>'),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{xml_escape(sheet_title[:28])}" sheetId="1" r:id="rId1"/></sheets></workbook>'),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '</Relationships>'),
        "xl/worksheets/sheet1.xml": "".join(out),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text.encode("utf-8"))
    return buf.getvalue()


# ---- Minimal PDF writer (A4 landscape, Helvetica) ----

def _latin(text):
    s = str(text)
    for a, b in (("₱", "PHP "), ("–", "-"), ("—", "-"), ("→", "->"), ("’", "'"), ("‘", "'"),
                 ("“", '"'), ("”", '"'), ("…", "..."), ("•", "-")):
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


def _esc(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _fit(text, width, size):
    text = _latin(text).replace("\r", " ").replace("\n", " ")
    maxchars = max(1, int((width - 3) / (size * 0.5)))
    if len(text) > maxchars:
        text = text[:max(1, maxchars - 3)] + "..."
    return _esc(text)


def to_pdf(title, subtitle, columns, rows):
    W, H = 842, 595
    left, right = 28, 28
    top, bottom = H - 34, 34
    lh, fs = 11.5, 7.5
    ncols = max(1, len(columns))
    weights = []
    for i in range(ncols):
        longest = max([len(str(columns[i]))] + [len(str(r[i])) for r in rows[:300]]) if rows else len(str(columns[i]))
        weights.append(max(5, min(longest, 34)))
    total = float(sum(weights)) or 1.0
    avail = W - left - right
    widths = [w / total * avail for w in weights]
    xs = [left]
    for w in widths[:-1]:
        xs.append(xs[-1] + w)

    y_title, y_sub, y_head, y_first = H - 34, H - 48, H - 66, H - 82
    per_page = max(5, int((y_first - 30) / lh))
    chunks = [rows[i:i + per_page] for i in range(0, len(rows), per_page)] or [[]]
    streams = []
    for chunk in chunks:
        parts = [f"BT /F2 14 Tf {left} {y_title} Td ({_fit(title, avail, 14)}) Tj ET\n",
                 f"BT /F1 8 Tf {left} {y_sub} Td ({_fit(subtitle, avail, 8)}) Tj ET\n",
                 f"0.6 w {left} {y_head - 10} m {W - right} {y_head - 10} l S\n"]
        for i, col in enumerate(columns):
            parts.append(f"BT /F2 {fs} Tf {xs[i]:.1f} {y_head} Td ({_fit(col, widths[i], fs)}) Tj ET\n")
        y = y_first
        for row in chunk:
            for i in range(ncols):
                value = row[i] if i < len(row) else ""
                parts.append(f"BT /F1 {fs} Tf {xs[i]:.1f} {y:.1f} Td ({_fit(value, widths[i], fs)}) Tj ET\n")
            y -= lh
        if not chunk:
            parts.append(f"BT /F1 9 Tf {left} {y_first} Td (No records found.) Tj ET\n")
        streams.append("".join(parts))

    objects = [None, None]

    def add(obj):
        objects.append(obj)
        return len(objects)

    f1 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    f2 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    page_ids = []
    pages_total = len(streams)
    for idx, stream in enumerate(streams):
        footer = f"BT /F1 7 Tf {left} 20 Td ({_esc(_latin(title + ' - McShift'))} - page {idx + 1} of {pages_total}) Tj ET\n"
        data = (stream + footer).encode("latin-1", "replace")
        cid = add(b"<< /Length " + str(len(data)).encode() + b" >>\nstream\n" + data + b"\nendstream")
        pid = add((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] "
                   f"/Resources << /Font << /F1 {f1} 0 R /F2 {f2} 0 R >> >> /Contents {cid} 0 R >>").encode("latin-1"))
        page_ids.append(pid)
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = (f"<< /Type /Pages /Kids [{' '.join(f'{i} 0 R' for i in page_ids)}] /Count {len(page_ids)} >>").encode()

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)


def route(c, method, path, query, body, user, need):
    if path != "/api/report" or method != "GET":
        return None
    need(user["role"] == "admin", 403, "Administrators only.")
    rtype = query.get("type", "")
    fmt = query.get("format", "csv")
    need(rtype in TYPES, 400, "Choose a report.")
    need(fmt in ("csv", "xlsx", "pdf"), 400, "Choose CSV, Excel or PDF.")
    try:
        columns, rows = _data(c, rtype, query)
    except ValueError as e:
        need(False, 400, str(e))
    title = TITLES[rtype]
    org = db.brand_name(c)
    subtitle = f"{org} - {title} - generated {datetime.now().strftime('%Y-%m-%d %H:%M')} - {len(rows)} record(s)"
    stamp = date.today().isoformat()
    name = f"mcshift-{rtype.replace('_', '-')}-{stamp}.{fmt}"
    if fmt == "csv":
        return Reply(to_csv(columns, rows), "text/csv; charset=utf-8", name)
    if fmt == "xlsx":
        return Reply(to_xlsx(title[:28], columns, rows),
                     "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", name)
    return Reply(to_pdf(f"{org} - {title}", subtitle, columns, rows), "application/pdf", name)
