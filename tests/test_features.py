"""Feature, security and transport tests for McShift.

Covers roles and CSRF, accounts and settings, the schedule upload/publish/revision
workflow, overtime rules and signed approvals, salary cutoffs and rates, report
exports (CSV/XLSX/PDF), the WSGI entry point and the live HTTP server.
"""
import base64
import hashlib
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.request
import zipfile
from decimal import Decimal, ROUND_HALF_UP
from http.server import ThreadingHTTPServer

os.environ.setdefault("SHIFTWISE_DB", os.path.join(tempfile.mkdtemp(), "features.db"))
os.environ.setdefault("SHIFTWISE_STORAGE", tempfile.mkdtemp())

from app import db, gateway, reader, salary, schedule
import server as app_server
import wsgi_app

DEMO_PW = "Demo-pass-2026"
SIG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
SIG_RAW = base64.b64decode(SIG.split(",", 1)[1])


def exec_db(sql, args=()):
    c = db.connect()
    with c:
        cur = c.execute(sql, args)
        rows = [dict(r) for r in cur.fetchall()]
        last = cur.lastrowid
    c.close()
    return rows, last


def user_id(username):
    rows, _ = exec_db("SELECT id FROM users WHERE username=?", (username,))
    return rows[0]["id"] if rows else None


def raw_call(method, path, body=b"", headers=None, ip="192.0.2.10"):
    return gateway.handle(method, path, headers or {}, body, ip)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init(demo=True)
        c = db.connect()
        with c:
            c.execute("UPDATE users SET active=1")
            for username, name, _role in db.DEMO_USERS:
                c.execute("UPDATE users SET name=?, pw=?, must_change=0 WHERE username=?",
                          (name, db.hash_pw(DEMO_PW), username))
        c.close()


class Client:
    _count = 0

    def __init__(self, user, password=DEMO_PW, login=True):
        Client._count += 1
        self.ip = "10.20.%d.%d" % (Client._count // 200, Client._count % 200 + 1)
        self.h, self.me, self.status, self.body = {}, None, None, None
        if login:
            self.login(user, password)

    def login(self, user, password=DEMO_PW):
        s, h, out = gateway.handle("POST", "/api/login", {},
                                   json.dumps({"username": user, "password": password}).encode(), self.ip)
        self.status, self.body = s, json.loads(out)
        if s == 200:
            self.h = {"cookie": dict(h)["Set-Cookie"].split(";")[0]}
            self.me = self.req("/api/me")[1]
            self.h["x-csrf-token"] = self.me["csrf"]
        return s, self.body

    def req(self, path, body=None, raw=False):
        method = "GET" if body is None else "POST"
        s, h, out = gateway.handle(method, path, self.h,
                                   b"" if body is None else json.dumps(body).encode(), self.ip)
        if raw:
            return s, h, out
        try:
            return s, json.loads(out)
        except ValueError:
            return s, out


def upload_body(filename, raw):
    if isinstance(raw, str):
        raw = raw.encode()
    return {"filename": filename, "data": base64.b64encode(raw).decode()}


class TestSecurity(Base):
    def test_unauth_static_and_headers(self):
        s, h, out = raw_call("GET", "/")
        self.assertEqual(s, 200)
        hd = dict(h)
        self.assertIn("McShift", out.decode())
        self.assertIn("default-src 'self'", hd["Content-Security-Policy"])
        self.assertEqual(hd["X-Frame-Options"], "DENY")
        self.assertEqual(hd["X-Content-Type-Options"], "nosniff")
        self.assertEqual(hd["X-Referrer-Policy".replace("X-", "")], "no-referrer")
        self.assertEqual(hd["Cache-Control"], "no-store")
        self.assertIn("text/html", hd["Content-Type"])

        s, h, out = raw_call("GET", "/js/boot.js")
        self.assertEqual((s, dict(h)["Content-Type"]), (200, "text/javascript; charset=utf-8"))
        s, h, out = raw_call("GET", "/style.css")
        self.assertEqual(s, 200)
        self.assertIn("text/css", dict(h)["Content-Type"])
        s, h, out = raw_call("HEAD", "/")
        self.assertEqual((s, out), (200, b""))

        for bad in ("/../app/db.py", "/%2e%2e/app/db.py", "/js/../app/db.py", "/static/x", "/public/index.html"):
            self.assertEqual(raw_call("GET", bad)[0], 404, bad)
        self.assertEqual(raw_call("GET", "/api/me")[0], 401)
        self.assertEqual(raw_call("POST", "/api/decide", b"{}")[0], 401)
        self.assertEqual(raw_call("POST", "/api/health", b"{}")[0], 401)
        s, h, out = raw_call("GET", "/api/health")
        self.assertEqual(s, 200)
        health = json.loads(out)
        self.assertEqual((health["ok"], health["app"], health["demo"]), (True, "SHIFTWISE", True))
        self.assertIsInstance(health["ocr"], bool)

    def test_login_rate_limit(self):
        ip = "203.0.113.77"
        bad = json.dumps({"username": "employee", "password": "wrong-password"}).encode()
        for _ in range(5):
            self.assertEqual(gateway.handle("POST", "/api/login", {}, bad, ip)[0], 401)
        self.assertEqual(gateway.handle("POST", "/api/login", {}, bad, ip)[0], 429)
        good = json.dumps({"username": "employee", "password": DEMO_PW}).encode()
        self.assertEqual(gateway.handle("POST", "/api/login", {}, good, ip)[0], 429)
        self.assertEqual(gateway.handle("POST", "/api/login", {}, good, "203.0.113.78")[0], 200)

    def test_role_matrix(self):
        admin, manager = Client("admin"), Client("manager")
        emp, other = Client("employee"), Client("employee2")
        admin_only = [("GET", "/api/drafts"), ("POST", "/api/upload"), ("POST", "/api/publish"),
                      ("POST", "/api/revise"), ("GET", "/api/publications"), ("GET", "/api/revisions"),
                      ("GET", "/api/document?draft_id=1"), ("GET", "/api/salary/monitor"), ("POST", "/api/rate"),
                      ("GET", "/api/logs"), ("POST", "/api/settings"),
                      ("GET", "/api/report?type=schedules&format=csv"), ("POST", "/api/employees"),
                      ("POST", "/api/employees/update"), ("POST", "/api/employees/reset")]
        for client in (emp, manager):
            for method, path in admin_only:
                s, _ = client.req(path, None if method == "GET" else {})
                self.assertEqual(s, 403, f"{path} must be admin-only for {client.me['role']}")

        self.assertEqual(emp.req("/api/employees")[0], 403)
        s, staff = manager.req("/api/employees")
        self.assertEqual(s, 200)
        self.assertTrue(staff)
        for p in staff:
            self.assertEqual(sorted(p.keys()), ["active", "id", "name", "username"])
        self.assertNotIn(manager.me["username"], [p["username"] for p in staff])

        for client in (emp, manager):
            self.assertEqual(client.req("/api/rates")[0], 403 if client is emp else 200)
        for client in (manager, admin):
            self.assertEqual(client.req("/api/overtime", {"day": "2029-01-01"})[0], 403)
            self.assertEqual(client.req("/api/salary", {"month": "2029-01", "half": 1})[0], 403)
        self.assertEqual(emp.req("/api/decide", {"id": 1, "approve": True})[0], 403)
        self.assertEqual(admin.req("/api/decide", {"id": 1, "approve": True})[0], 403)
        self.assertEqual(manager.req("/api/decide", {"id": 999999, "approve": True})[0], 404)
        self.assertEqual(emp.req("/api/overtime", {"day": "2029-01-01"})[0], 400)  # employee role, invalid payload
        self.assertEqual(manager.req("/api/approvals")[0], 200)
        self.assertEqual(admin.req("/api/approvals")[0], 200)
        self.assertEqual(admin.req("/api/overtime")[0], 200)
        self.assertEqual(manager.req("/api/overtime")[0], 200)

        # An employee always sees only their own shifts, whatever user_id they send.
        self.assertEqual(emp.req(f"/api/shifts?user_id={other.me['id']}")[1], emp.req("/api/shifts")[1])
        self.assertEqual(manager.req("/api/shifts")[0], 400)
        self.assertEqual(manager.req("/api/shifts?user_id=999999")[0], 404)
        self.assertEqual(manager.req(f"/api/shifts?user_id={emp.me['id']}&from=bad")[0], 400)
        self.assertEqual(manager.req(f"/api/shifts?user_id={emp.me['id']}")[0], 200)
        own = emp.req("/api/overtime")[1]
        self.assertTrue(all(o["user_id"] == emp.me["id"] for o in own))

    def test_csrf_sessions_and_passwords(self):
        admin = Client("admin")
        s, made = admin.req("/api/employees", {"username": "sess.user", "name": "Session Tester",
                                               "password": "Temp-pass-2026", "role": "employee"})
        self.assertEqual(s, 200)

        first = Client("sess.user", "Temp-pass-2026")
        self.assertTrue(first.me["mustChange"])
        self.assertEqual(first.req("/api/notes")[0], 403)  # forced password change blocks the app
        second = Client("sess.user", "Temp-pass-2026")

        saved = first.h["x-csrf-token"]
        first.h["x-csrf-token"] = "wrong"
        self.assertEqual(first.req("/api/password", {"old": "Temp-pass-2026", "new": "New-pass-2026!"})[0], 403)
        first.h.pop("x-csrf-token")
        self.assertEqual(first.req("/api/password", {"old": "Temp-pass-2026", "new": "New-pass-2026!"})[0], 403)
        first.h["x-csrf-token"] = saved

        self.assertEqual(first.req("/api/password", {"old": "wrong-old", "new": "New-pass-2026!"})[0], 400)
        self.assertEqual(first.req("/api/password", {"old": "Temp-pass-2026", "new": "short"})[0], 400)
        self.assertEqual(first.req("/api/password", {"old": "Temp-pass-2026", "new": "Temp-pass-2026"})[0], 400)
        self.assertEqual(first.req("/api/password", {"old": "Temp-pass-2026", "new": "New-pass-2026!"})[0], 200)
        self.assertFalse(first.req("/api/me")[1]["mustChange"])
        self.assertEqual(second.req("/api/me")[0], 401)  # other sessions were ended
        self.assertEqual(second.login("sess.user", "Temp-pass-2026")[0], 401)
        self.assertEqual(Client("sess.user", "New-pass-2026!").me["username"], "sess.user")

        # Logout needs the CSRF token and ends the session.
        c = Client("sess.user", "New-pass-2026!")
        tok = c.h["x-csrf-token"]
        c.h["x-csrf-token"] = "wrong"
        self.assertEqual(c.req("/api/logout", {})[0], 403)
        c.h["x-csrf-token"] = tok
        self.assertEqual(c.req("/api/logout", {})[0], 200)
        self.assertEqual(c.req("/api/me")[0], 401)

        # Profile validation.
        anon = Client("sess.user", "New-pass-2026!")
        self.assertEqual(anon.req("/api/profile", {"name": "X"})[0], 400)
        self.assertEqual(anon.req("/api/profile", {"name": "  Session   Tester  "})[0], 200)
        self.assertEqual(anon.req("/api/me")[1]["name"], "Session Tester")
        self.assertEqual(anon.req("/api/profile", {"name": "Session Tester Two"})[0], 200)
        self.assertEqual(anon.req("/api/me")[1]["name"], "Session Tester Two")

        # Deactivation ends sessions and blocks sign-in.
        uid = made["id"]
        self.assertEqual(admin.req("/api/employees/update", {"id": uid, "active": False})[0], 200)
        self.assertEqual(anon.req("/api/me")[0], 401)
        gone = Client("sess.user", "New-pass-2026!")
        self.assertEqual((gone.status, "deactivated" in gone.body["error"]), (403, True))
        self.assertEqual(admin.req("/api/employees/update", {"id": uid, "active": True})[0], 200)
        self.assertEqual(Client("sess.user", "New-pass-2026!").status, 200)

    def test_bad_json_and_oversized_requests(self):
        c = Client("employee")
        h = dict(c.h)
        s, _, _ = gateway.handle("POST", "/api/notes", h, b"{not json", c.ip)
        self.assertEqual(s, 400)
        s, _, _ = gateway.handle("POST", "/api/notes", h, b"[]", c.ip)
        self.assertEqual(s, 400)
        s, _, _ = gateway.handle("POST", "/api/notes", h, b"x" * (gateway.MAX_JSON + 1), c.ip)
        self.assertEqual(s, 413)
        self.assertEqual(c.req("/api/does-not-exist")[0], 404)


class TestAccountsAndSettings(Base):
    def test_account_management(self):
        admin = Client("admin")
        s, created = admin.req("/api/employees", {"username": "acct.one", "name": "Account One",
                                                  "password": "Temp-pass-2026", "role": "employee"})
        self.assertEqual(s, 200)
        uid = created["id"]
        for body in (
            {"username": "ab", "name": "Short", "password": "Temp-pass-2026", "role": "employee"},
            {"username": "bad user", "name": "Space", "password": "Temp-pass-2026", "role": "employee"},
            {"username": "acct.two", "name": "A", "password": "Temp-pass-2026", "role": "employee"},
            {"username": "acct.two", "name": "Short Pw", "password": "short", "role": "employee"},
            {"username": "acct.two", "name": "Bad Role", "password": "Temp-pass-2026", "role": "admin"},
            {"username": "acct.two", "name": "Bad Role", "password": "Temp-pass-2026", "role": "owner"},
        ):
            self.assertEqual(admin.req("/api/employees", body)[0], 400, body)
        self.assertEqual(admin.req("/api/employees", {"username": "ACCT.ONE", "name": "Dup",
                                                      "password": "Temp-pass-2026", "role": "employee"})[0], 409)

        people = admin.req("/api/employees")[1]
        row = next(p for p in people if p["id"] == uid)
        self.assertEqual((row["username"], row["role"], row["active"], row["must_change"]),
                         ("acct.one", "employee", 1, 1))
        self.assertNotIn("pw", row)
        self.assertTrue(all("pw" not in p for p in people))

        self.assertEqual(admin.req("/api/employees/update", {"id": uid, "name": "Account One", "role": "manager"})[0], 200)
        row = next(p for p in admin.req("/api/employees")[1] if p["id"] == uid)
        self.assertEqual(row["role"], "manager")
        self.assertEqual(admin.req("/api/employees/update", {"id": admin.me["id"], "role": "employee"})[0], 400)
        self.assertEqual(admin.req("/api/employees/update", {"id": admin.me["id"], "active": False})[0], 400)
        self.assertEqual(admin.req("/api/employees/update", {"id": 999999, "name": "Nobody"})[0], 404)
        self.assertEqual(admin.req("/api/employees/update", {"id": uid, "role": "owner"})[0], 400)
        self.assertEqual(admin.req("/api/employees/update", {"id": uid, "name": "A"})[0], 400)
        self.assertEqual(admin.req("/api/employees/update", {"id": uid, "role": "employee"})[0], 200)

        self.assertEqual(admin.req("/api/employees/reset", {"id": uid, "password": "short"})[0], 400)
        self.assertEqual(admin.req("/api/employees/reset", {"id": 999999, "password": "Reset-pass-2026"})[0], 404)
        temp = Client("acct.one", "Temp-pass-2026")
        self.assertEqual(admin.req("/api/employees/reset", {"id": uid, "password": "Reset-pass-2026"})[0], 200)
        self.assertEqual(temp.req("/api/me")[0], 401)
        self.assertEqual(Client("acct.one", "Temp-pass-2026").status, 401)
        reset = Client("acct.one", "Reset-pass-2026")
        self.assertEqual(reset.status, 200)
        self.assertTrue(reset.me["mustChange"])

    def test_profile_settings_logs_and_notes(self):
        admin, emp = Client("admin"), Client("employee")
        self.assertEqual(emp.req("/api/profile", {"name": "Ana Demo Updated"})[0], 200)
        self.assertEqual(emp.req("/api/me")[1]["name"], "Ana Demo Updated")
        self.assertEqual(emp.req("/api/profile", {"name": "Ana Demo"})[0], 200)

        s, settings = emp.req("/api/settings")
        self.assertEqual(s, 200)
        self.assertIn("ocr_configured", settings)
        self.assertEqual(emp.req("/api/settings", {"org_name": "Hacked"})[0], 403)
        for hours in (0, 169, "abc", -5):
            self.assertEqual(admin.req("/api/settings", {"reminder_hours": hours})[0], 400, hours)

        try:
            os.environ.pop("ANTHROPIC_API_KEY", None)
            self.assertFalse(admin.req("/api/settings")[1]["ocr_configured"])
            s, out = admin.req("/api/settings", {"org_name": "SHIFTWISE Test Kitchen", "reminder_hours": 48,
                                                  "announcement": "Team meeting at 3 PM"})
            self.assertEqual(s, 200)
            self.assertEqual((out["settings"]["org_name"], out["settings"]["reminder_hours"],
                              out["settings"]["announcement"]), ("SHIFTWISE Test Kitchen", "48", "Team meeting at 3 PM"))
            notes = emp.req("/api/notes")[1]
            self.assertTrue(notes and notes[0]["type"] == "announcement")
            self.assertIn("Team meeting at 3 PM", notes[0]["text"])
            count = len(notes)
            self.assertEqual(admin.req("/api/settings", {"announcement": "Team meeting at 3 PM"})[0], 200)
            self.assertEqual(len(emp.req("/api/notes")[1]), count)  # unchanged announcement is not re-sent
            self.assertEqual(admin.req("/api/settings", {"announcement": ""})[0], 200)
            self.assertEqual(admin.req("/api/settings")[1]["announcement"], "")
        finally:
            admin.req("/api/settings", {"org_name": "SHIFTWISE", "reminder_hours": 24, "announcement": ""})

        logs = admin.req("/api/logs")[1]
        self.assertTrue(logs and any(l["action"] == "Created account" for l in logs))
        self.assertTrue(all("pw" not in l for l in logs))
        self.assertEqual(len(admin.req("/api/logs?limit=2")[1]), 2)
        self.assertEqual(emp.req("/api/logs")[0], 403)

        unread_before = emp.req("/api/me")[1]["unread"]
        notes = emp.req("/api/notes")[1]
        self.assertIsInstance(notes, list)
        if unread_before:
            target = next(n for n in notes if not n["read"])
            s, res = emp.req("/api/notes", {"id": target["id"]})
            self.assertEqual((s, res["unread"]), (200, unread_before - 1))
        s, res = emp.req("/api/notes", {"id": 999999})
        self.assertEqual(s, 200)
        s, res = emp.req("/api/notes", {})
        self.assertEqual((s, res["unread"], emp.req("/api/me")[1]["unread"]), (200, 0, 0))

    def test_dashboards_per_role(self):
        admin, manager, emp = Client("admin"), Client("manager"), Client("employee")
        d = emp.req("/api/dashboard")[1]
        self.assertEqual(d["role"], "employee")
        self.assertEqual(d["cutoff"]["half"], 1 if int(d["today"][8:10]) <= 15 else 2)
        for key in ("scheduled_hours", "scheduled_pay", "approved_overtime_hours", "pending_overtime_hours", "total", "note"):
            self.assertIn(key, d["salary"])
        reminders = [n for n in emp.req("/api/notes")[1] if n["type"] == "reminder"]
        emp.req("/api/dashboard")
        self.assertEqual(len([n for n in emp.req("/api/notes")[1] if n["type"] == "reminder"]), len(reminders))

        m = manager.req("/api/dashboard")[1]
        self.assertEqual(m["role"], "manager")
        for key in ("pending_count", "approved_count", "rejected_count", "employees", "recent_approvals", "pending"):
            self.assertIn(key, m)
        a = admin.req("/api/dashboard")[1]
        self.assertEqual(a["role"], "admin")
        for key in ("employees_total", "employees_active", "published_schedules", "pending_reviews",
                    "pending_overtime", "approved_overtime", "rejected_overtime", "pending_drafts", "recent_logs"):
            self.assertIn(key, a)


class TestAdminBootstrap(unittest.TestCase):
    def test_first_admin_from_environment(self):
        import sqlite3
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(db.SCHEMA)
        saved = {k: os.environ.get(k) for k in ("SHIFTWISE_ADMIN_USER", "SHIFTWISE_ADMIN_PASSWORD")}
        try:
            for k in saved:
                os.environ.pop(k, None)
            self.assertFalse(db.ensure_admin(conn))
            os.environ["SHIFTWISE_ADMIN_USER"] = "x"
            os.environ["SHIFTWISE_ADMIN_PASSWORD"] = "Bootstrap-pass-2026"
            with self.assertRaises(ValueError):
                db.ensure_admin(conn)
            os.environ["SHIFTWISE_ADMIN_USER"] = "owner"
            os.environ["SHIFTWISE_ADMIN_PASSWORD"] = "short"
            with self.assertRaises(ValueError):
                db.ensure_admin(conn)
            os.environ["SHIFTWISE_ADMIN_PASSWORD"] = "Bootstrap-pass-2026"
            self.assertTrue(db.ensure_admin(conn))
            row = conn.execute("SELECT * FROM users").fetchone()
            self.assertEqual((row["username"], row["role"], row["must_change"]), ("owner", "admin", 1))
            self.assertTrue(db.check_pw("Bootstrap-pass-2026", row["pw"]))
            self.assertFalse(db.ensure_admin(conn))  # never overwrites an existing database
            with self.assertRaises(sqlite3.IntegrityError):
                db.add_user(conn, "OWNER", "Duplicate", "employee", "Another-pass-2026")
        finally:
            conn.close()
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


class TestScheduleWorkflow(Base):
    def test_parse_units(self):
        pc = schedule.parse_cell
        self.assertEqual(pc("09:00-17:00"), ("09:00", "17:00", 0))
        self.assertEqual(pc("9:00 to 17:00"), ("09:00", "17:00", 0))
        self.assertEqual(pc("0600-1400"), ("06:00", "14:00", 0))
        self.assertEqual(pc("22:00-06:00"), ("22:00", "06:00", 0))
        self.assertEqual(pc("14:00"), ("14:00", None, 0))
        for rest in ("OFF", "off", "RD", "Rest", "Rest Day", "day off"):
            self.assertEqual(pc(rest), (None, None, 1), rest)
        for bad in ("", "   ", "8am", "25:00-26:00", "09:00-17:00-18:00", "TBD", "?"):
            self.assertIsNone(pc(bad), bad)
        self.assertEqual(schedule.normalize_time("9:05"), "09:05")
        self.assertEqual(schedule.span("22:00", "06:00"), 480)
        self.assertEqual(schedule.normalize_day("2026-12-21"), "2026-12-21")
        self.assertEqual(schedule.normalize_day("12/21/2026"), "2026-12-21")
        self.assertEqual(schedule.normalize_day("2026/12/21"), "2026-12-21")
        self.assertEqual(schedule.normalize_day("21/12/2026"), "2026-12-21")
        self.assertIsNone(schedule.normalize_day("next week"))
        self.assertIsNone(schedule.normalize_day("1899-01-01"))

        people = [{"id": 1, "name": "Ana Demo", "username": "employee", "role": "employee", "active": 1}]
        rows = schedule.flag_rows([
            {"name": "Ana Demo", "user_id": 1, "cells": {"2029-01-01": "09:00-17:00"}},
            {"name": "Ana Demo", "user_id": 1, "cells": {"2029-01-01": "9am"}},
        ], people)
        self.assertIn("Name appears more than once in this document", rows[0]["issues"])
        self.assertIn("This account is matched more than once", rows[0]["issues"])
        self.assertIn("Invalid value on 2029-01-01: 9am", rows[1]["issues"])
        self.assertTrue(rows[1]["low_confidence"])

        for bad in ("", "Name,2029-01-01\n", "Name,next week\nAna Demo,OFF\n",
                    "Name,2029-01-01,2029-01-01\nAna Demo,OFF,OFF\n"):
            with self.assertRaises(ValueError):
                schedule.parse_csv(bad, people)

    def test_upload_publish_revise(self):
        admin = Client("admin")
        ana, ben, cara = user_id("employee"), user_id("employee2"), user_id("employee3")
        csv1 = ("Name,2029-05-01,2029-05-02,2029-05-03\n"
                "Ana Demo,09:00-17:00,OFF,14:00\n"
                "Ben Demo,22:00-06:00,,08:00-16:00\n"
                "Unknown,8am,?,10:00-18:00\n")
        s, d = admin.req("/api/upload", upload_body("../../evil.csv", csv1))
        self.assertEqual(s, 200)
        self.assertEqual(d["filename"], "evil.csv")
        self.assertFalse(d["ocr"])
        rows = d["rows"]
        self.assertEqual([r["user_id"] for r in rows], [ana, ben, None])
        self.assertEqual(rows[0]["issues"], [])
        self.assertEqual(rows[1]["issues"], ["Blank entry on 2029-05-02"])
        self.assertEqual(rows[2]["issues"], ["No matching employee account",
                                             "Invalid value on 2029-05-01: 8am",
                                             "Unclear value on 2029-05-02"])
        self.assertEqual([r["low_confidence"] for r in rows], [False, True, True])

        # Publishing refuses unmatched, duplicated and invalid rows.
        rows[1]["cells"]["2029-05-02"] = "OFF"
        s, err = admin.req("/api/publish", {"id": d["id"], "rows": rows})
        self.assertEqual((s, "Match Unknown" in err["error"]), (400, True))
        rows[2]["user_id"] = cara
        rows[2]["cells"].update({"2029-05-01": "OFF", "2029-05-02": "OFF"})
        rows[0]["cells"]["2029-05-02"] = "8am"
        dup = [dict(r, cells=dict(r["cells"])) for r in rows]
        dup[1]["user_id"] = ana
        self.assertEqual(admin.req("/api/publish", {"id": d["id"], "rows": dup})[0], 400)
        s, err = admin.req("/api/publish", {"id": d["id"], "rows": rows})
        self.assertEqual((s, "Fix Ana Demo on 2029-05-02" in err["error"]), (400, True))
        rows[0]["cells"]["2029-05-02"] = "OFF"
        s, pub = admin.req("/api/publish", {"id": d["id"], "rows": rows})
        self.assertEqual((s, pub), (200, {"published": 9, "employees": 3, "added": 9, "updated": 0}))
        self.assertEqual(admin.req("/api/publish", {"id": d["id"], "rows": rows})[0], 404)

        def ana_may():
            shifts = Client("employee").req("/api/shifts")[1]
            return [x for x in shifts if x["day"].startswith("2029-05")]

        shifts = ana_may()
        self.assertEqual([(x["day"], x["start"], x["end"], x["off"], x["revision"]) for x in shifts], [
            ("2029-05-01", "09:00", "17:00", 0, 1),
            ("2029-05-02", None, None, 1, 1),
            ("2029-05-03", "14:00", None, 0, 1),
        ])
        ben_shift = next(x for x in admin.req(f"/api/shifts?user_id={ben}")[1] if x["day"] == "2029-05-01")
        self.assertEqual((ben_shift["start"], ben_shift["end"]), ("22:00", "06:00"))

        notes = Client("employee").req("/api/notes")[1]
        self.assertEqual(notes[0]["text"], "New schedule published for 2029-05-01 to 2029-05-03 (3 days).")
        self.assertEqual(notes[0]["type"], "schedule_new")

        drafts = admin.req("/api/drafts")[1]
        self.assertEqual((drafts[0]["id"], drafts[0]["published"], drafts[0]["employees"], drafts[0]["days"]),
                         (d["id"], True, 3, 3))
        pubs = admin.req("/api/publications")[1]
        self.assertEqual((pubs[0]["filename"], pubs[0]["employees"], pubs[0]["entries"], pubs[0]["updates"]),
                         ("evil.csv", 3, 9, 0))

        s, h, raw = admin.req(f"/api/document?draft_id={d['id']}", raw=True)
        self.assertEqual((s, raw), (200, csv1.encode()))
        self.assertTrue(dict(h)["Content-Disposition"].startswith("inline; filename=\"evil.csv\""))
        self.assertIn("text/csv", dict(h)["Content-Type"])
        self.assertEqual(admin.req("/api/document?draft_id=999999")[0], 404)

        # New upload changes one day: revision counter, history and notification.
        csv2 = "Name,2029-05-01,2029-05-02,2029-05-03\nAna Demo,09:00-17:00,10:00-14:00,14:00\n"
        d2 = admin.req("/api/upload", upload_body("update.csv", csv2))[1]
        s, pub = admin.req("/api/publish", {"id": d2["id"], "rows": d2["rows"]})
        self.assertEqual((s, pub), (200, {"published": 3, "employees": 1, "added": 0, "updated": 1}))
        shifts = ana_may()
        self.assertEqual([(x["day"], x["start"], x["end"], x["off"], x["revision"]) for x in shifts], [
            ("2029-05-01", "09:00", "17:00", 0, 1),
            ("2029-05-02", "10:00", "14:00", 0, 2),
            ("2029-05-03", "14:00", None, 0, 1),
        ])
        notes = Client("employee").req("/api/notes")[1]
        self.assertEqual((notes[0]["text"], notes[0]["type"]),
                         ("Your schedule was updated for 2029-05-02.", "schedule_update"))
        rev = admin.req("/api/revisions")[1][0]
        self.assertEqual((rev["day"], rev["old_off"], rev["new_start"], rev["new_end"],
                          rev["employee_name"], rev["changed_by_name"]),
                         ("2029-05-02", 1, "10:00", "14:00", "Ana Demo", "Demo Admin"))
        self.assertEqual((pubs and admin.req("/api/publications")[1][0]["updates"]), 1)

        # Revise a published draft, change a cell, publish again.
        s, rev_draft = admin.req("/api/revise", {"id": d["id"]})
        self.assertEqual((s, rev_draft["filename"], rev_draft["published"]), (200, "Revision of evil.csv", False))
        self.assertEqual(len(rev_draft["rows"]), 3)
        rev_rows = rev_draft["rows"]
        rev_rows[0]["cells"]["2029-05-03"] = "14:00-22:00"
        s, pub = admin.req("/api/publish", {"id": rev_draft["id"], "rows": rev_rows})
        # The revision comes from draft #1, so it also restores 2029-05-02 to the value in that draft.
        self.assertEqual((s, pub), (200, {"published": 9, "employees": 3, "added": 0, "updated": 2}))
        shifts = ana_may()
        self.assertEqual([(x["start"], x["end"], x["off"], x["revision"]) for x in shifts], [
            ("09:00", "17:00", 0, 1), (None, None, 1, 3), ("14:00", "22:00", 0, 2)])
        notes = Client("employee").req("/api/notes")[1]
        self.assertEqual((notes[0]["text"], notes[0]["type"]),
                         ("Your schedule was updated for 2029-05-02 to 2029-05-03 (2 days).", "schedule_update"))
        self.assertEqual(admin.req("/api/revise", {"id": 999999})[0], 404)

    def test_upload_validation(self):
        admin = Client("admin")
        saved_key = os.environ.pop("ANTHROPIC_API_KEY", None)
        try:
            self.assertEqual(admin.req("/api/upload", {"filename": "x.csv", "data": ""})[0], 400)
            self.assertEqual(admin.req("/api/upload", {"filename": "x.csv", "data": "!!!"})[0], 400)
            s, big = admin.req("/api/upload", upload_body("big.csv", b"a" * (schedule.MAX_UPLOAD + 1)))
            self.assertEqual((s, "5 MB" in big["error"]), (413, True))
            for name, raw, message in (
                ("bad-header.csv", "Name,next week\nAna Demo,OFF\n", "Date columns must look like"),
                ("dup-date.csv", "Name,2029-01-01,2029-01-01\nAna Demo,OFF,OFF\n", "appears twice"),
                ("empty.csv", "Name,2029-01-01\n", "at least one employee row"),
                ("photo.csv", b"%PDF-1.4 fake", "not set up"),
                ("photo.png", b"\x89PNG\r\n\x1a\n" + b"0" * 40, "not set up"),
                ("photo.jpg", b"\xff\xd8\xff\xe0" + b"0" * 40, "not set up"),
                ("broken.xlsx", b"PK\x03\x04broken", "not a readable .xlsx workbook"),
                ("binary.csv", b"\x89\xff\x00\xfe", "Unsupported file type"),
            ):
                s, err = admin.req("/api/upload", upload_body(name, raw))
                self.assertEqual(s, 400, (name, err))
                self.assertIn(message, err["error"], name)
        finally:
            if saved_key is not None:
                os.environ["ANTHROPIC_API_KEY"] = saved_key

        # A real XLSX file is read without OCR.
        cell = lambda ref, val: f'<c r="{ref}" t="inlineStr"><is><t>{val}</t></is></c>'
        sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row>'
                 + cell("A1", "Name") + '<c r="B1"><v>46377</v></c></row><row>'
                 + cell("A2", "Ana Demo") + '<c r="B2"><v>0.375</v></c></row></sheetData></worksheet>')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("xl/worksheets/sheet1.xml", sheet)
        s, d = admin.req("/api/upload", upload_body("book.xlsx", buf.getvalue()))
        self.assertEqual((s, d["ocr"], d["rows"][0]["user_id"], d["rows"][0]["cells"]),
                         (200, False, user_id("employee"), {"2026-12-21": "09:00"}))


class TestOvertimeRules(Base):
    def test_overtime_validation_and_signed_approval(self):
        cara = user_id("employee3")
        exec_db("DELETE FROM overtime_approvals WHERE overtime_id IN (SELECT id FROM overtime WHERE user_id=?)", (cara,))
        exec_db("DELETE FROM overtime WHERE user_id=?", (cara,))
        exec_db("DELETE FROM shifts WHERE user_id=? AND day LIKE '2029-06-%'", (cara,))
        exec_db("DELETE FROM rates WHERE effective >= '2029-06-01'")
        for day in range(1, 5):
            exec_db('INSERT OR REPLACE INTO shifts(user_id, day, start, "end", off) VALUES(?,?,?,?,0)',
                    (cara, f"2029-06-0{day}", "09:00", "17:00"))
        exec_db('INSERT OR REPLACE INTO shifts(user_id, day, start, "end", off) VALUES(?,?,?,?,0)',
                (cara, "2029-06-05", "09:00", None))
        try:
            worker, manager, admin, other = (Client("employee3"), Client("manager"),
                                             Client("admin"), Client("employee"))

            def ask(day, **kw):
                body = {"day": day, "end": "19:00", "reason": "Rush coverage"}
                body.update(kw)
                return worker.req("/api/overtime", body)

            self.assertEqual(ask("not-a-date")[0], 400)
            self.assertEqual(ask("2029-06-30")[0], 400)
            self.assertEqual(ask("2029-06-05")[0], 400)
            self.assertEqual(ask("2029-06-01", reason="  ")[0], 400)
            self.assertEqual(worker.req("/api/overtime", {"day": "2029-06-01", "end": "19:00"})[0], 400)
            self.assertEqual(ask("2029-06-01", ext_start="90:00")[0], 400)
            self.assertEqual(ask("2029-06-01", ext_start="17:00", end="17:00")[0], 400)
            self.assertEqual(ask("2029-06-01", ext_start="17:00", end="01:30")[0], 400)
            self.assertEqual(ask("2029-06-01", ext_start="02:00", end="03:00")[0], 400)
            self.assertEqual(ask("2029-06-01", ext_start="16:00", end="18:00")[0], 400)

            s, first = ask("2029-06-01")
            self.assertEqual(s, 200)
            self.assertRegex(first["ref"], r"^OT-\d{4}-\d{5}$")
            oid = first["id"]
            self.assertEqual(ask("2029-06-01")[0], 409)

            second = ask("2029-06-02", end="18:00")[1]
            self.assertEqual(other.req("/api/cancel", {"id": second["id"]})[0], 404)
            self.assertEqual(worker.req("/api/cancel", {"id": second["id"]})[0], 200)
            self.assertEqual(worker.req("/api/cancel", {"id": second["id"]})[0], 404)
            third = ask("2029-06-02", end="18:00")[1]

            # Rejecting needs remarks; rejected or cancelled requests do not block a new request.
            self.assertEqual(manager.req("/api/decide", {"id": third["id"], "approve": False})[0], 400)
            self.assertEqual(manager.req("/api/decide", {"id": third["id"], "approve": False, "remarks": " "})[0], 400)
            s, rej = manager.req("/api/decide", {"id": third["id"], "approve": False, "remarks": "No labor need"})
            self.assertEqual((s, rej["status"]), (200, "rejected"))
            self.assertEqual(manager.req("/api/decide", {"id": third["id"], "approve": False, "remarks": "x"})[0], 404)
            fourth = ask("2029-06-02", end="18:00")[1]
            self.assertEqual(worker.req("/api/cancel", {"id": fourth["id"]})[0], 200)

            # Approval needs the manager's password and a real drawn PNG signature.
            self.assertEqual(manager.req("/api/decide", {"id": oid, "approve": True})[0], 400)
            self.assertEqual(manager.req("/api/decide", {"id": oid, "approve": True,
                                                         "password": "wrong-password", "signature": SIG})[0], 400)
            self.assertEqual(manager.req("/api/decide", {"id": oid, "approve": True,
                                                         "password": DEMO_PW})[0], 400)
            for bad_sig in ("hello", "data:image/png;base64,aGVsbG8=", "data:image/jpeg;base64," + SIG.split(",", 1)[1],
                            "data:image/png;base64,!!!", "data:image/png;base64," + "A" * 400_000):
                self.assertEqual(manager.req("/api/decide", {"id": oid, "approve": True,
                                                             "password": DEMO_PW, "signature": bad_sig})[0], 400)
            s, ok = manager.req("/api/decide", {"id": oid, "approve": True, "password": DEMO_PW,
                                                "signature": SIG, "remarks": "Approved for rush"})
            self.assertEqual((s, ok["status"], ok["ref"]), (200, "approved", first["ref"]))
            self.assertEqual(manager.req("/api/decide", {"id": oid, "approve": True, "password": DEMO_PW,
                                                         "signature": SIG})[0], 404)

            rec, _ = exec_db("SELECT * FROM overtime_approvals WHERE overtime_id=?", (oid,))
            self.assertEqual(len(rec), 1)
            a = rec[0]
            self.assertEqual((a["decision"], a["manager_name"], a["ext_minutes"], a["remarks"], a["ref"]),
                             ("approved", "Demo Manager / MIC", 120, "Approved for rush", first["ref"]))
            self.assertEqual(a["signature_sha"], hashlib.sha256(SIG_RAW).hexdigest())
            sig_file = os.path.join(db.STORAGE, "signatures", a["signature_path"])
            self.assertTrue(os.path.isfile(sig_file))
            with open(sig_file, "rb") as f:
                self.assertEqual(f.read(), SIG_RAW)
            ot, _ = exec_db("SELECT signature, status FROM overtime WHERE id=?", (oid,))
            self.assertEqual(ot[0]["signature"], SIG)
            row = next(x for x in manager.req("/api/approvals")[1] if x["overtime_id"] == oid)
            self.assertEqual((row["decision"], row["signature_sha"], row["ext_minutes"]),
                             ("approved", a["signature_sha"], 120))
            self.assertEqual(worker.req("/api/approvals")[0], 403)

            # A schedule change after the request makes approval unsafe.
            conflict = ask("2029-06-03", end="18:00")[1]
            exec_db('UPDATE shifts SET start=?, "end"=? WHERE user_id=? AND day=?', ("10:00", "18:00", cara, "2029-06-03"))
            self.assertEqual(manager.req("/api/decide", {"id": conflict["id"], "approve": True, "password": DEMO_PW,
                                                         "signature": SIG})[0], 409)
            self.assertEqual(manager.req("/api/decide", {"id": conflict["id"], "approve": False,
                                                         "remarks": "Shift changed"})[0], 200)

            ask("2029-06-04", end="18:00")  # one pending hour, never counted in the estimate

            pay = worker.req("/api/salary", {"month": "2029-06", "half": 1})[1]
            self.assertEqual(pay["from"], "2029-06-01")
            self.assertEqual(pay["to"], "2029-06-15")
            self.assertEqual(pay["missing"], ["2029-06-05"])
            self.assertEqual((pay["scheduled_hours"], pay["scheduled_pay"]), (32.0, "3020.00"))
            self.assertEqual((pay["approved_overtime_hours"], pay["unpriced"], pay["priced_overtime_hours"]),
                             (2.0, 2.0, 0.0))
            self.assertEqual((pay["pending_overtime_hours"], pay["overtime_pay"], pay["total"], pay["has_overtime_rate"]),
                             (1.0, "0.00", "3020.00", False))
            self.assertEqual(len(pay["lines"]), 5)
            ot_line = next(l for l in pay["lines"] if l["type"] == "Overtime")
            self.assertEqual((ot_line["start"], ot_line["end"], ot_line["hours"], ot_line["rate"], ot_line["amount"]),
                             ("17:00", "19:00", 2.0, None, None))
            self.assertEqual(ot_line["ref"], first["ref"])
            self.assertEqual([l["type"] for l in pay["lines"]].count("Scheduled"), 4)

            # An administrator-set overtime rate prices only approved overtime.
            s, res = admin.req("/api/rate", {"effective": "2029-06-01", "hourly": "94.375", "overtime": "141.5625"})
            self.assertEqual(s, 200)
            self.assertEqual((res["rates"][0]["effective"], res["rates"][0]["hourly"], res["rates"][0]["overtime"]),
                             ("2029-06-01", "94.375", "141.5625"))
            pay = worker.req("/api/salary", {"month": "2029-06", "half": 1})[1]
            self.assertEqual((pay["approved_overtime_hours"], pay["priced_overtime_hours"], pay["unpriced"]),
                             (2.0, 2.0, 0.0))
            self.assertEqual((pay["overtime_pay"], pay["total"], pay["has_overtime_rate"]), ("283.13", "3303.13", True))
            ot_line = next(l for l in pay["lines"] if l["type"] == "Overtime")
            self.assertEqual((ot_line["rate"], ot_line["amount"]), ("141.5625", "283.13"))
        finally:
            exec_db("DELETE FROM rates WHERE effective >= '2029-06-01'")
            exec_db("DELETE FROM overtime_approvals WHERE overtime_id IN (SELECT id FROM overtime WHERE user_id=?)", (cara,))
            exec_db("DELETE FROM overtime WHERE user_id=?", (cara,))
            exec_db("DELETE FROM shifts WHERE user_id=? AND day LIKE '2029-06-%'", (cara,))


class TestSalary(Base):
    def test_cutoff_boundaries(self):
        cb = salary.cutoff_bounds
        self.assertEqual(tuple(d.isoformat() for d in cb("2029-07", 1)), ("2029-07-01", "2029-07-15"))
        self.assertEqual(tuple(d.isoformat() for d in cb("2029-07", 2)), ("2029-07-16", "2029-07-31"))
        self.assertEqual(cb("2028-02", 2)[1].day, 29)  # leap year
        self.assertEqual(cb("2029-02", 2)[1].day, 28)
        self.assertEqual(cb("2029-04", 2)[1].day, 30)
        self.assertEqual(cb("2029-12", 2)[1].day, 31)
        self.assertEqual(cb("2028-02", 1)[1].isoformat(), "2028-02-15")
        for month, half in (("2029-07", 0), ("2029-07", 3), ("2029-13", 1), ("bad", 1)):
            with self.assertRaises((ValueError, TypeError)):
                cb(month, half)
        self.assertEqual(salary.money(Decimal("94.375")), "94.38")
        self.assertEqual(salary.money(Decimal("755")), "755.00")
        self.assertEqual(salary.span("22:00", "06:00"), 480)

    def test_salary_estimates_rates_and_monitor(self):
        ben, ana, manager, admin = user_id("employee2"), user_id("employee"), Client("manager"), Client("admin")
        worker = Client("employee2")
        exec_db("DELETE FROM overtime WHERE user_id=? AND day LIKE '2029-07-%'", (ben,))
        exec_db("DELETE FROM shifts WHERE user_id=? AND (day LIKE '2029-07-%' OR day LIKE '2028-02-%')", (ben,))
        exec_db("DELETE FROM rates WHERE effective >= '2029-01-01'")
        try:
            for day, start, end, off in (
                ("2029-07-01", "09:00", "17:00", 0),
                ("2029-07-14", "09:00", None, 0),
                ("2029-07-15", "22:00", "06:00", 0),
                ("2029-07-16", "09:00", "17:00", 0),
                ("2029-07-17", None, None, 1),
                ("2029-07-20", "09:00", "13:00", 0),
                ("2029-07-31", "08:00", "12:30", 0),
                ("2029-08-01", "09:00", "17:00", 0),
                ("2028-02-29", "08:00", "12:00", 0),
            ):
                exec_db('INSERT OR REPLACE INTO shifts(user_id, day, start, "end", off) VALUES(?,?,?,?,?)',
                        (ben, day, start, end, off))
            for day, minutes, status in (("2029-07-21", 60, "approved"), ("2029-07-18", 90, "pending"),
                                         ("2029-07-19", 60, "rejected"), ("2029-07-16", 60, "cancelled")):
                exec_db("INSERT INTO overtime(user_id, day, start, old_end, ext_start, new_end, minutes, reason, status) "
                        'VALUES(?,?,?,?,?,?,?,?,?)', (ben, day, "09:00", "17:00", "17:00", "18:00", minutes, "Test", status))

            # Rate change from 2029-07-20: hourly 100 and overtime 150.
            s, res = admin.req("/api/rate", {"effective": "2029-07-20", "hourly": "100", "overtime": "150"})
            self.assertEqual(s, 200)
            self.assertEqual([(r["effective"], r["hourly"], r["overtime"], r["set_by_name"])
                              for r in res["rates"]], [("2029-07-20", "100", "150", "Demo Admin"),
                                                       ("2000-01-01", "94.375", None, "-")])

            first = worker.req("/api/salary", {"month": "2029-07", "half": 1})[1]
            self.assertEqual((first["from"], first["to"]), ("2029-07-01", "2029-07-15"))
            self.assertEqual((first["scheduled_hours"], first["scheduled_pay"], first["total"]),
                             (16.0, "1510.00", "1510.00"))
            self.assertEqual(first["missing"], ["2029-07-14"])
            self.assertEqual((first["approved_overtime_hours"], first["pending_overtime_hours"], first["unpriced"]),
                             (0.0, 0.0, 0.0))
            self.assertEqual(len(first["lines"]), 2)
            night = next(l for l in first["lines"] if l["day"] == "2029-07-15")
            self.assertEqual((night["start"], night["end"], night["hours"], night["rate"], night["amount"]),
                             ("22:00", "06:00", 8.0, "94.375", "755.00"))

            second = worker.req("/api/salary", {"month": "2029-07", "half": 2})[1]
            self.assertEqual((second["from"], second["to"], second["missing"]), ("2029-07-16", "2029-07-31", []))
            self.assertEqual((second["scheduled_hours"], second["scheduled_pay"]), (16.5, "1605.00"))
            self.assertEqual((second["approved_overtime_hours"], second["priced_overtime_hours"], second["unpriced"]),
                             (1.0, 1.0, 0.0))
            self.assertEqual((second["pending_overtime_hours"], second["overtime_pay"], second["total"],
                              second["has_overtime_rate"]), (1.5, "150.00", "1755.00", True))
            by_day = {l["day"]: l for l in second["lines"] if l["type"] == "Scheduled"}
            self.assertEqual(sorted(by_day), ["2029-07-16", "2029-07-20", "2029-07-31"])
            self.assertEqual((by_day["2029-07-16"]["rate"], by_day["2029-07-16"]["amount"]), ("94.375", "755.00"))
            self.assertEqual((by_day["2029-07-20"]["rate"], by_day["2029-07-20"]["amount"]), ("100", "400.00"))
            self.assertEqual((by_day["2029-07-31"]["hours"], by_day["2029-07-31"]["amount"]), (4.5, "450.00"))
            ot_line = next(l for l in second["lines"] if l["type"] == "Overtime")
            self.assertEqual((ot_line["hours"], ot_line["rate"], ot_line["amount"]), (1.0, "150", "150.00"))

            leap_second = worker.req("/api/salary", {"month": "2028-02", "half": 2})[1]
            self.assertEqual((leap_second["to"], leap_second["scheduled_hours"], leap_second["total"]),
                             ("2028-02-29", 4.0, "377.50"))
            leap_first = worker.req("/api/salary", {"month": "2028-02", "half": 1})[1]
            self.assertEqual((leap_first["to"], leap_first["scheduled_hours"]), ("2028-02-15", 0.0))

            for body in ({"month": "2029-13", "half": 1}, {"month": "2029-07", "half": 0},
                         {"month": "2029-07", "half": 3}, {"month": "2029-07", "half": "x"}, {}):
                self.assertEqual(worker.req("/api/salary", body)[0], 400, body)
            self.assertEqual(manager.req("/api/salary", {"month": "2029-07", "half": 1})[0], 403)

            # Rate validation and replacement.
            for body in ({"effective": "2029-07-20", "hourly": "0"}, {"effective": "2029-07-20", "hourly": "-5"},
                         {"effective": "2029-07-20", "hourly": "abc"}, {"effective": "bad", "hourly": "100"},
                         {"hourly": "100"}, {"effective": "2029-07-20", "hourly": "100", "overtime": "0"},
                         {"effective": "2029-07-20", "hourly": "100", "overtime": "nope"}):
                self.assertEqual(admin.req("/api/rate", body)[0], 400, body)
            self.assertEqual(manager.req("/api/rate", {"effective": "2029-07-20", "hourly": "100"})[0], 403)
            s, res = admin.req("/api/rate", {"effective": "2029-07-20", "hourly": "101", "overtime": ""})
            self.assertEqual(s, 200)
            same_day = [r for r in res["rates"] if r["effective"] == "2029-07-20"]
            self.assertEqual(len(same_day), 1)
            self.assertEqual((same_day[0]["hourly"], same_day[0]["overtime"]), ("101", None))
            updated = worker.req("/api/salary", {"month": "2029-07", "half": 2})[1]
            self.assertEqual((updated["unpriced"], updated["total"], updated["has_overtime_rate"]),
                             (1.0, "1613.50", False))
            self.assertEqual(next(l for l in updated["lines"] if l["day"] == "2029-07-20")["amount"], "404.00")

            # Admin monitor shows every active employee and a consistent total.
            s, mon = admin.req("/api/salary/monitor?month=2029-07&half=2")
            self.assertEqual((s, mon["from"], mon["to"], mon["half"]), (200, "2029-07-16", "2029-07-31", 2))
            entry = next(e for e in mon["employees"] if e["id"] == ben)
            self.assertEqual(entry["salary"], updated)
            expected = sum(Decimal(e["salary"]["total"]) for e in mon["employees"]).quantize(
                Decimal("0.01"), ROUND_HALF_UP)
            self.assertEqual(mon["totals"]["total"], str(expected))
            self.assertEqual(mon["totals"]["scheduled_hours"],
                             round(sum(e["salary"]["scheduled_hours"] for e in mon["employees"]), 2))
            self.assertEqual(mon["rates"][0]["effective"], "2029-07-20")
            self.assertTrue(any(e["id"] == ana for e in mon["employees"]))
            self.assertEqual(manager.req("/api/salary/monitor?month=2029-07&half=2")[0], 403)
            self.assertEqual(admin.req("/api/salary/monitor?month=bad&half=2")[0], 400)
        finally:
            exec_db("DELETE FROM rates WHERE effective >= '2029-01-01'")
            exec_db("DELETE FROM overtime WHERE user_id=? AND day LIKE '2029-07-%'", (ben,))
            exec_db("DELETE FROM shifts WHERE user_id=? AND (day LIKE '2029-07-%' OR day LIKE '2028-02-%')", (ben,))


class TestReportsWsgi(Base):
    def test_reports_all_types_and_formats(self):
        admin, emp, manager = Client("admin"), Client("employee"), Client("manager")
        types = ("schedules", "overtime", "approved_overtime", "salary", "publications", "activity")
        header_hint = {"schedules": "Employee", "overtime": "Reference", "approved_overtime": "Reference",
                       "salary": "Employee"}
        for rtype in types:
            for fmt in ("csv", "xlsx", "pdf"):
                s, h, out = admin.req(f"/api/report?type={rtype}&format={fmt}&month=2029-07&half=2", raw=True)
                hd = dict(h)
                self.assertEqual(s, 200, (rtype, fmt, out[:200]))
                self.assertTrue(hd["Content-Disposition"].startswith("attachment; filename=\"mcshift-"), hd)
                self.assertIn(f".{fmt}\"", hd["Content-Disposition"])
                if fmt == "csv":
                    self.assertIn("text/csv", hd["Content-Type"])
                    text = out.decode("utf-8-sig")
                    self.assertTrue(text.strip(), (rtype, fmt))
                    if rtype in header_hint:
                        self.assertIn(header_hint[rtype], text.splitlines()[0])
                elif fmt == "xlsx":
                    self.assertIn("spreadsheetml", hd["Content-Type"])
                    self.assertTrue(out.startswith(b"PK"))
                    with zipfile.ZipFile(io.BytesIO(out)) as z:
                        self.assertIn("xl/worksheets/sheet1.xml", z.namelist())
                    if rtype in header_hint:
                        self.assertIn(header_hint[rtype], reader.xlsx(out).splitlines()[0])
                else:
                    self.assertEqual(hd["Content-Type"], "application/pdf")
                    self.assertTrue(out.startswith(b"%PDF-1.4"))
                    self.assertTrue(out.rstrip().endswith(b"%%EOF"))
                    self.assertIn(b"McShift", out)

        for client in (emp, manager):
            self.assertEqual(client.req("/api/report?type=schedules&format=csv", raw=True)[0], 403)
        self.assertEqual(raw_call("GET", "/api/report?type=schedules&format=csv")[0], 401)
        for query in ("type=nope&format=csv", "type=schedules&format=html", "type=salary&format=csv&month=bad&half=1",
                      "type=salary&format=csv&month=2029-07&half=9"):
            self.assertEqual(admin.req("/api/report?" + query, raw=True)[0], 400, query)
        s, h, out = admin.req("/api/report?type=schedules&format=csv", raw=True)
        self.assertEqual(s, 200)

    def _wsgi(self, method, path, body=b"", headers=None, qs=""):
        env = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": qs,
               "CONTENT_LENGTH": str(len(body)), "CONTENT_TYPE": "application/json",
               "REMOTE_ADDR": "127.0.0.1", "wsgi.input": io.BytesIO(body)}
        for key, value in (headers or {}).items():
            env["HTTP_" + key.upper().replace("-", "_")] = value
        seen = {}

        def start_response(status, response_headers, exc_info=None):
            seen["status"], seen["headers"] = status, {k.lower(): v for k, v in response_headers}

        out = b"".join(wsgi_app.application(env, start_response))
        return seen["status"], seen["headers"], out

    def test_wsgi_entry_point(self):
        status, headers, out = self._wsgi("GET", "/api/health")
        self.assertEqual(status, "200 OK")
        self.assertTrue(json.loads(out)["ok"])
        self.assertIn("application/json", headers["content-type"])
        self.assertEqual(int(headers["content-length"]), len(out))

        status, headers, out = self._wsgi("GET", "/")
        self.assertEqual(status, "200 OK")
        self.assertIn("text/html", headers["content-type"])
        self.assertIn(b"McShift", out)
        self.assertEqual(headers["x-frame-options"], "DENY")

        bad = json.dumps({"username": "admin", "password": "wrong-password"}).encode()
        status, headers, out = self._wsgi("POST", "/api/login", bad)
        self.assertEqual(status, "401 Unauthorized")
        self.assertIn("error", json.loads(out))

        good = json.dumps({"username": "admin", "password": DEMO_PW}).encode()
        status, headers, out = self._wsgi("POST", "/api/login", good)
        self.assertEqual(status, "200 OK")
        cookie = headers["set-cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertIn("Secure", cookie)
        self.assertEqual(json.loads(out), {"ok": True, "role": "admin"})

        sid = cookie.split(";")[0]
        status, headers, out = self._wsgi("GET", "/api/me", headers={"Cookie": sid})
        me = json.loads(out)
        self.assertEqual((status, me["username"], me["role"]), ("200 OK", "admin", "admin"))

        status, headers, out = self._wsgi("GET", "/api/me")
        self.assertEqual(status, "401 Unauthorized")
        status, headers, out = self._wsgi("GET", "/api/nope", headers={"Cookie": sid})
        self.assertEqual(status, "404 Not Found")

    def test_live_http_server(self):
        class Quiet(app_server.Handler):
            def log_message(self, *args):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=10) as r:
                self.assertEqual(r.status, 200)
                self.assertTrue(json.loads(r.read())["ok"])
                self.assertEqual(r.headers["X-Frame-Options"], "DENY")
            with urllib.request.urlopen(base + "/", timeout=10) as r:
                self.assertIn(b"McShift", r.read())
            with urllib.request.urlopen(base + "/js/core.js", timeout=10) as r:
                self.assertIn(b"function call", r.read())

            data = json.dumps({"username": "admin", "password": DEMO_PW}).encode()
            req = urllib.request.Request(base + "/api/login", data=data,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                cookie = r.headers["Set-Cookie"]
                self.assertEqual(json.loads(r.read())["role"], "admin")
            self.assertIn("HttpOnly", cookie)
            self.assertIn("SameSite=Strict", cookie)
            sid = cookie.split(";")[0]
            req = urllib.request.Request(base + "/api/me", headers={"Cookie": sid})
            with urllib.request.urlopen(req, timeout=10) as r:
                me = json.loads(r.read())
                self.assertEqual((me["username"], me["role"]), ("admin", "admin"))

            try:
                urllib.request.urlopen(base + "/api/me", timeout=10)
                self.fail("unauthenticated request should fail")
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code, 401)
                self.assertIn("error", json.loads(e.read()))
        finally:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
