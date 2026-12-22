"""Hourly rates, cutoff periods and salary estimates.

The estimate uses published scheduled hours and approved overtime only.
Pending, rejected and cancelled requests are never counted as approved overtime.
No payroll premium is invented: overtime is priced only when the administrator sets an overtime rate.
"""
import calendar
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from . import db

EPS = Decimal("0.01")


def mins(t):
    return int(t[:2]) * 60 + int(t[3:])


def span(start, end):
    return (mins(end) - mins(start)) % 1440


def money(value):
    return str(Decimal(value).quantize(EPS, ROUND_HALF_UP))


def cutoff_bounds(month, half):
    """Return (first_day, last_day) for cutoff 1 (1-15) or 2 (16-last day)."""
    y, m = map(int, str(month).split("-"))
    half = int(half)
    if half not in (1, 2):
        raise ValueError("half")
    first = date(y, m, 1 if half == 1 else 16)
    last = date(y, m, 15 if half == 1 else calendar.monthrange(y, m)[1])
    return first, last


def _rate_at(rates, day):
    applicable = [r for r in rates if r["effective"] <= day]
    return applicable[-1] if applicable else (rates[0] if rates else None)


def salary(c, uid, month, half, need):
    try:
        first, last = cutoff_bounds(month, half)
    except (ValueError, TypeError, AttributeError):
        need(False, 400, "Choose a valid month and cutoff.")
    half = int(half)
    rates = c.execute("SELECT * FROM rates ORDER BY effective, id").fetchall()
    if not rates:
        need(False, 500, "No hourly rate is configured. Ask the administrator.")

    args = (uid, first.isoformat(), last.isoformat())
    lines, missing = [], []
    scheduled_hours = Decimal(0)
    scheduled_pay = Decimal(0)
    for s in c.execute('SELECT * FROM shifts WHERE user_id=? AND day BETWEEN ? AND ? AND off=0 ORDER BY day', args):
        if not s["end"] or not s["start"]:
            missing.append(s["day"])
            continue
        minutes = span(s["start"], s["end"])
        if minutes == 0:
            missing.append(s["day"])
            continue
        rate = Decimal(_rate_at(rates, s["day"])["hourly"])
        pay = Decimal(minutes) / 60 * rate
        scheduled_hours += Decimal(minutes)
        scheduled_pay += pay
        lines.append({"type": "Scheduled", "day": s["day"], "start": s["start"], "end": s["end"],
                      "hours": round(minutes / 60, 2), "rate": str(rate), "amount": money(pay)})

    approved_min = 0
    overtime_pay = Decimal(0)
    priced_hours = Decimal(0)
    unpriced = 0
    for o in c.execute("SELECT * FROM overtime WHERE user_id=? AND day BETWEEN ? AND ? AND status='approved' ORDER BY day", args):
        rate_row = _rate_at(rates, o["day"])
        ot_rate = rate_row["overtime"] if rate_row else None
        av = (Decimal(ot_rate) if ot_rate else None)
        if av is None:
            unpriced += o["minutes"] or 0
            amount = None
        else:
            amount = Decimal(o["minutes"] or 0) / 60 * av
            overtime_pay += amount
            priced_hours += Decimal(o["minutes"] or 0)
        approved_min += o["minutes"] or 0
        lines.append({"type": "Overtime", "day": o["day"], "start": o["ext_start"] or o["old_end"],
                      "end": o["new_end"], "hours": round((o["minutes"] or 0) / 60, 2),
                      "rate": str(av) if av is not None else None,
                      "amount": money(amount) if amount is not None else None,
                      "ref": o["ref"]})

    pending_min = c.execute(
        "SELECT COALESCE(SUM(minutes),0) FROM overtime WHERE user_id=? AND day BETWEEN ? AND ? AND status='pending'",
        args).fetchone()[0] or 0
    last_rate = _rate_at(rates, last.isoformat()) or rates[-1]

    return {
        "month": first.strftime("%Y-%m"),
        "half": half,
        "from": first.isoformat(),
        "to": last.isoformat(),
        "lines": lines,
        "total": money(scheduled_pay + overtime_pay),
        "missing": missing,
        "unpriced": round(unpriced / 60, 2),
        "scheduled_hours": round(float(scheduled_hours) / 60, 2),
        "scheduled_pay": money(scheduled_pay),
        "approved_overtime_hours": round(approved_min / 60, 2),
        "priced_overtime_hours": round(float(priced_hours) / 60, 2),
        "overtime_pay": money(overtime_pay),
        "pending_overtime_hours": round((pending_min or 0) / 60, 2),
        "has_overtime_rate": bool(last_rate and last_rate["overtime"]),
        "rate": {"hourly": last_rate["hourly"] if last_rate else None,
                 "overtime": last_rate["overtime"] if last_rate else None,
                 "effective": last_rate["effective"] if last_rate else None},
        "note": "Estimate only. Uses published scheduled hours and approved overtime. It is not attendance and not official payroll.",
    }


def _rates(c):
    rows = c.execute(
        "SELECT r.id, r.effective, r.hourly, r.overtime, r.created, COALESCE(u.name,'-') AS set_by_name "
        "FROM rates r LEFT JOIN users u ON u.id=r.set_by ORDER BY r.effective DESC, r.id DESC").fetchall()
    return [dict(r) for r in rows]


def route(c, method, path, query, body, user, need):
    if path == "/api/salary" and method == "POST":
        need(user["role"] == "employee", 403, "Employees only.")
        return salary(c, user["id"], body.get("month"), body.get("half"), need)

    if path == "/api/salary/monitor" and method == "GET":
        need(user["role"] == "admin", 403, "Administrators only.")
        month = query.get("month") or date.today().strftime("%Y-%m")
        half = query.get("half") or (1 if date.today().day <= 15 else 2)
        try:
            first, last = cutoff_bounds(month, half)
        except (ValueError, TypeError):
            need(False, 400, "Choose a valid month and cutoff.")
        people = c.execute(
            "SELECT id, name, username FROM users WHERE role='employee' AND active=1 ORDER BY name COLLATE NOCASE").fetchall()
        results, totals = [], {"scheduled_hours": 0.0, "approved_overtime_hours": 0.0, "total": Decimal(0)}
        for p in people:
            s = salary(c, p["id"], month, int(half), need)
            results.append({"id": p["id"], "name": p["name"], "username": p["username"], "salary": s})
            totals["scheduled_hours"] += s["scheduled_hours"]
            totals["approved_overtime_hours"] += s["approved_overtime_hours"]
            totals["total"] += Decimal(s["total"])
        return {
            "month": first.strftime("%Y-%m"), "half": int(half),
            "from": first.isoformat(), "to": last.isoformat(),
            "employees": results,
            "totals": {"scheduled_hours": round(totals["scheduled_hours"], 2),
                       "approved_overtime_hours": round(totals["approved_overtime_hours"], 2),
                       "total": money(totals["total"])},
            "rates": _rates(c),
        }

    if path == "/api/rates" and method == "GET":
        need(user["role"] in ("admin", "manager"), 403, "Administrators only.")
        return _rates(c)

    if path == "/api/rate" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        try:
            day = date.fromisoformat(str(body.get("effective"))).isoformat()
            hourly = Decimal(str(body.get("hourly")))
            overtime = Decimal(str(body.get("overtime"))) if str(body.get("overtime") or "").strip() else None
            if not (Decimal(0) < hourly < Decimal(10000)):
                raise InvalidOperation
            if overtime is not None and not (Decimal(0) < overtime < Decimal(10000)):
                raise InvalidOperation
        except (ValueError, InvalidOperation, TypeError, AttributeError):
            need(False, 400, "Enter an effective date and valid rates (greater than 0).")
        old = c.execute("SELECT hourly, overtime FROM rates WHERE effective=?", (day,)).fetchone()
        c.execute("DELETE FROM rates WHERE effective=?", (day,))
        c.execute("INSERT INTO rates(effective, hourly, overtime, set_by) VALUES(?,?,?,?)",
                  (day, str(hourly), str(overtime) if overtime is not None else None, user["id"]))
        detail = f"effective {day}: hourly {old['hourly'] if old else '-'} -> {hourly}; overtime {old['overtime'] if old else '-'} -> {overtime if overtime is not None else 'not set'}"
        db.log(c, user["id"], "Changed hourly rate", detail)
        return {"ok": True, "rates": _rates(c)}

    return None
