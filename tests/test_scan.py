"""Employee self-service AI schedule scanner, privacy and manager verification tests."""
import json
import os
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tests.test_features import Base, Client, DEMO_PW, exec_db, upload_body, user_id
from app import db

FAKE_KEY = "test-scan-key"
MODEL = "gemini-3.5-flash-lite"
SCAN_FILES = ("scan-ana.png", "scan-ben.png", "scan-ervin.png", "scan-charles.png",
              "scan-conflict.png", "scan-clean.png", "scan-p1.png", "scan-p2.png",
              "scan-big.png", "scan-official.csv", "scan-official.png", "scan-match.png", "scan-reject.png")


class FakeGemini:
    requests = []
    response = None
    lock = threading.Lock()


class FakeHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = {}
        headers = {k.lower(): v for k, v in self.headers.items()}
        with FakeGemini.lock:
            FakeGemini.requests.append({"path": self.path, "headers": headers, "body": body})
            status, payload = FakeGemini.response or (200, {})
        out = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, fmt, *args):
        pass


_server = None
_saved_env = {}


def setUpModule():
    global _server
    for key in ("GEMINI_API_KEY", "OCR_API_URL", "OCR_MODEL", "OCR_MAX_TOKENS", "OCR_THINKING_LEVEL"):
        _saved_env[key] = os.environ.get(key)
    _server = ThreadingHTTPServer(("127.0.0.1", 0), FakeHandler)
    threading.Thread(target=_server.serve_forever, daemon=True).start()
    os.environ["GEMINI_API_KEY"] = FAKE_KEY
    os.environ["OCR_API_URL"] = f"http://127.0.0.1:{_server.server_address[1]}/v1beta"
    os.environ["OCR_MODEL"] = MODEL
    os.environ.pop("OCR_THINKING_LEVEL", None)


def tearDownModule():
    global _server
    if _server:
        _server.shutdown()
        _server.server_close()
        _server = None
    marks = ",".join("?" for _ in SCAN_FILES)
    try:
        c = db.connect()
        with c:
            c.execute("DELETE FROM scan_audit WHERE scan_id IN (SELECT id FROM scan_uploads WHERE original_filename IN (%s))" % marks, SCAN_FILES)
            c.execute("DELETE FROM employee_scan_entries WHERE scan_id IN (SELECT id FROM scan_uploads WHERE original_filename IN (%s))" % marks, SCAN_FILES)
            c.execute("DELETE FROM scan_uploads WHERE original_filename IN (%s) OR document_id IN (SELECT id FROM documents WHERE filename IN (%s))" % (marks, marks), SCAN_FILES + SCAN_FILES)
            c.execute("DELETE FROM publications WHERE filename IN (%s)" % marks, SCAN_FILES)
            c.execute("DELETE FROM drafts WHERE filename IN (%s)" % marks, SCAN_FILES)
            c.execute("DELETE FROM documents WHERE filename IN (%s)" % marks, SCAN_FILES)
            c.execute("DELETE FROM revisions WHERE day LIKE '2032-%'")
            c.execute("DELETE FROM shifts WHERE day LIKE '2032-%'")
            c.execute("DELETE FROM shift_blocks WHERE day LIKE '2032-%'")
            c.execute("DELETE FROM notes WHERE text LIKE '%2032-%' OR type='schedule_scan' OR user_id IN (SELECT id FROM users WHERE username LIKE 'scan.%')")
            scan_users = "SELECT id FROM users WHERE username LIKE 'scan.%'"
            c.execute("DELETE FROM scan_audit WHERE actor_id IN (%s)" % scan_users)
            c.execute("DELETE FROM scan_uploads WHERE uploaded_by IN (%s) OR employee_id IN (%s)" % (scan_users, scan_users))
            c.execute("DELETE FROM documents WHERE uploaded_by IN (%s)" % scan_users)
            c.execute("DELETE FROM sessions WHERE user_id IN (%s)" % scan_users)
            c.execute("DELETE FROM logs WHERE user_id IN (%s)" % scan_users)
            c.execute("DELETE FROM users WHERE username LIKE 'scan.%'")
        c.close()
    except Exception as exc:
        print("scan test cleanup note:", repr(exc))
    for key, value in _saved_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def gemini(payload):
    text = json.dumps(payload)
    FakeGemini.response = (200, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]})


def cell(day, start=None, end=None, off=False, empty=False, station=None, raw="", confidence=0.95,
         unclear=False, blocks=None):
    return {"date": day, "start": start, "end": end, "off": off, "empty": empty, "station": station,
            "raw": raw or (station or ""), "confidence": confidence, "unclear": unclear,
            "station_unclear": False, "blocks": blocks or []}


def blk(start, end, station, raw="", confidence=0.95):
    return {"start": start, "end": end, "station": station, "raw": raw or station,
            "confidence": confidence, "unclear": False, "station_unclear": False}


def payload(days, employees):
    return {"layout": "hour_timeline", "year": 2032, "dates": days, "warnings": [], "employees": employees}


def emp(name, cells, hours=None, conf=0.97, page=1):
    return {"name": name, "name_confidence": conf, "hours": hours, "page": page, "cells": cells}


PNG = b"\x89PNG\r\n\x1a\n" + b"scan-schedule-photo" * 12


def make_staff(admin, accounts):
    for username, name in accounts:
        s, res = admin.req("/api/employees", {"username": username, "name": name,
                                              "password": "Temp-pass-2026", "role": "employee"})
        assert s in (200, 409), (username, s, res)
        exec_db("UPDATE users SET pw=?, must_change=0, active=1 WHERE username=?",
                (db.hash_pw(DEMO_PW), username))


class ScanTests(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        admin = Client("admin")
        make_staff(admin, [("scan.joshua", "Joshua Concepcion"), ("scan.ervin", "Ervin Dela Cruz"),
                           ("scan.charles", "Charles Santos")])
        # Make sure demo accounts use the demo password and are active.
        for username in ("employee", "employee2"):
            exec_db("UPDATE users SET pw=?, must_change=0, active=1 WHERE username=?", (db.hash_pw(DEMO_PW), username))
        cls.admin = admin
        cls.manager = Client("manager")
        cls.ana_client = Client("employee")
        cls.ana_id = user_id("employee")
        cls.ben_id = user_id("employee2")

    def _scan(self, client, filename, raw, **extra):
        # Same filename + same bytes = duplicate; different filenames get different digests.
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raw = raw + b"|" + filename.encode()
        body = upload_body(filename, raw)
        body.update(extra)
        return client.req("/api/scan", body)

    def test_employee_scan_private_preview_confirm_history_and_duplicate(self):
        day = "2032-01-05"
        gemini(payload([day], [
            emp("Ana Demo", [cell(day, "07:00", "12:00", station="TS", raw="TS 7-12", blocks=[blk("07:00", "12:00", "TS")])], hours=6.0),
            emp("Ben Demo", [cell(day, "08:00", "14:00", station="GRAS", raw="GRAS 8-14", blocks=[blk("08:00", "14:00", "GRAS")])], hours=6.0),
            emp("Cara Demo", [cell(day, "09:00", "15:00", station="FCOT", raw="FCOT 9-15", blocks=[blk("09:00", "15:00", "FCOT")])], hours=6.0),
        ]))
        s, r = self._scan(self.ana_client, "scan-ana.png", PNG)
        self.assertEqual(s, 200, r)
        self.assertEqual(r["employee"]["id"], self.ana_id)
        self.assertEqual(r["matched_name"], "Ana Demo")
        self.assertEqual(r["status"], "PREVIEW")
        self.assertEqual(len(r["entries"]), 1)
        e = r["entries"][0]
        self.assertEqual((e["day"], e["start"], e["end"], e["station"], e["station_name"]),
                         (day, "07:00", "12:00", "TS", "Table Service"))
        self.assertEqual((e["declared_hours"], e["calculated_hours"]), (6.0, 5.0))
        self.assertEqual(e["validation_status"], "NEEDS REVIEW")
        self.assertTrue(any("Declared hours" in i for i in e["issues"]))
        self.assertEqual(e["comparison_status"], "NO_OFFICIAL_SCHEDULE")
        # Never expose the full extracted schedule or counts to the employee API.
        text = json.dumps(r)
        self.assertNotIn("Ben Demo", text)
        self.assertNotIn("Cara Demo", text)
        self.assertNotIn("detected_count", text)
        self.assertNotIn("rows", r)
        scan_id = r["id"]
        # Official schedule and salary are untouched before manager approval.
        self.assertFalse([o for o in self.ana_client.req("/api/shifts")[1] if o["day"] == day])
        s, sal = self.ana_client.req("/api/salary", {"month": "2032-01", "half": 1})
        self.assertEqual(s, 200)
        self.assertEqual(sal["scheduled_hours"], 0)
        # Duplicate upload detection.
        s, dup = self._scan(self.ana_client, "scan-ana.png", PNG)
        self.assertEqual(s, 409)
        self.assertEqual(dup["duplicate"]["scan_id"], scan_id)
        # Cancel a preview: record is removed and history does not show it.
        s, out = self.ana_client.req("/api/scan/cancel", {"id": scan_id})
        self.assertEqual(s, 200, out)
        self.assertEqual(self.ana_client.req("/api/scan/history")[1], [])
        # Scan again and confirm without changes.
        s, r = self._scan(self.ana_client, "scan-ana.png", PNG, allow_duplicate=True)
        self.assertEqual(s, 200, r)
        scan_id = r["id"]
        s, confirmed = self.ana_client.req("/api/scan/confirm", {"id": scan_id})
        self.assertEqual(s, 200, confirmed)
        self.assertEqual(confirmed["status"], "SUBMITTED")
        self.assertEqual(confirmed["verification_status"], "PENDING_VERIFICATION")
        self.assertFalse([o for o in self.ana_client.req("/api/shifts")[1] if o["day"] == day])
        # History is private to the authenticated employee.
        s, r2 = self._scan(self.ana_client, "scan-ana.png", PNG, allow_duplicate=True)
        self.assertEqual(s, 200, r2)
        ben_client = Client("employee2")
        gemini(payload([day], [emp("Ben Demo", [cell(day, "08:00", "14:00", station="GRAS", blocks=[blk("08:00", "14:00", "GRAS")])])]))
        s, ben_scan = self._scan(ben_client, "scan-ben.png", PNG)
        self.assertEqual(s, 200, ben_scan)
        s, ben_conf = ben_client.req("/api/scan/confirm", {"id": ben_scan["id"]})
        self.assertEqual(s, 200, ben_conf)
        hist = self.ana_client.req("/api/scan/history")[1]
        self.assertTrue(all(h["id"] != ben_scan["id"] for h in hist))
        self.assertIn(scan_id, [h["id"] for h in hist])
        # Ana cannot view, confirm or cancel Ben's scan even with the scan id.
        self.assertEqual(self.ana_client.req(f"/api/scan/preview?id={ben_scan['id']}")[0], 404)
        self.assertEqual(self.ana_client.req("/api/scan/confirm", {"id": ben_scan["id"]})[0], 404)
        self.assertEqual(self.ana_client.req("/api/scan/cancel", {"id": ben_scan["id"]})[0], 404)
        # Employees cannot use manager review endpoints.
        self.assertEqual(self.ana_client.req("/api/scan/reviews")[0], 403)
        self.assertEqual(self.ana_client.req(f"/api/scan/review?id={scan_id}")[0], 403)
        self.assertEqual(self.ana_client.req("/api/scan/review", {"id": scan_id, "action": "approve"})[0], 403)

    def test_identity_matching_similar_names_missing_and_ambiguous(self):
        day = "2032-01-10"
        josh = Client("scan.joshua")
        # Exact full name only: accepted.
        gemini(payload([day], [
            emp("Joshua Concepcion", [cell(day, "06:00", "12:00", station="BC", blocks=[blk("06:00", "12:00", "BC")])], hours=6.0),
            emp("Ana Demo", [cell(day, "06:00", "12:00", station="TS", blocks=[blk("06:00", "12:00", "TS")])], hours=6.0),
        ]))
        s, r = self._scan(josh, "scan-clean.png", PNG)
        self.assertEqual(s, 200, r)
        self.assertEqual(r["matched_name"], "Joshua Concepcion")
        self.assertEqual(r["entries"][0]["validation_status"], "VERIFIED")
        self.assertNotIn("Ana Demo", json.dumps(r))
        # No matching name: clear error, no scan record.
        gemini(payload([day], [emp("Ana Demo", [cell(day, "06:00", "12:00", station="TS", blocks=[blk("06:00", "12:00", "TS")])])]))
        s, err = self._scan(josh, "scan-ana.png", PNG)
        self.assertEqual(s, 404)
        self.assertIn("name was not found", err["error"].lower())
        # Similar names together: do not auto-assign the wrong row.
        gemini(payload([day], [
            emp("JOSHUA CONCEPCION", [cell(day, "06:00", "12:00", station="BC", blocks=[blk("06:00", "12:00", "BC")])], hours=6.0),
            emp("JOSH CONCEPCION", [cell(day, "13:00", "17:00", station="TS", blocks=[blk("13:00", "17:00", "TS")])], hours=4.0),
        ]))
        s, err = self._scan(josh, "scan-conflict.png", PNG)
        self.assertEqual(s, 409, err)
        self.assertIn("more than one name", err["error"].lower())
        # A short form alone (JOSH) is similar, not exact: do not auto-assign.
        gemini(payload([day], [emp("JOSH CONCEPCION", [cell(day, "13:00", "17:00", station="TS", blocks=[blk("13:00", "17:00", "TS")])], hours=4.0)]))
        s, err = self._scan(josh, "scan-big.png", PNG)
        self.assertEqual(s, 409, err)

    def test_multiple_station_blocks_and_unknown_station_hours(self):
        day = "2032-01-06"
        ervin = Client("scan.ervin")
        gemini(payload([day], [emp("Ervin", [
            cell(day, "07:00", "15:00", station="TS / FCR", raw="TS 7-11 FCR 11-15", blocks=[
                blk("07:00", "11:00", "TS"), blk("11:00", "15:00", "FCR")])], hours=8.0)]))
        s, r = self._scan(ervin, "scan-ervin.png", PNG)
        self.assertEqual(s, 200, r)
        e = r["entries"][0]
        self.assertEqual(len(e["blocks"]), 2)
        self.assertEqual([(b["station"], b["station_name"], b["start"], b["end"], b["duration_hours"]) for b in e["blocks"]],
                         [("TS", "Table Service", "07:00", "11:00", 4.0),
                          ("FCR", "Front Counter Runner", "11:00", "15:00", 4.0)])
        self.assertEqual((e["station"], e["station_name"]), ("TS / FCR", "Table Service / Front Counter Runner"))
        self.assertEqual((e["declared_hours"], e["calculated_hours"]), (8.0, 8.0))
        # Printed first name only is accepted for this unique account but still needs review.
        self.assertEqual(e["validation_status"], "NEEDS REVIEW")
        self.assertIn("Multiple", e["shift_type"])
        # Charles acceptance: declared 6, block 18:00-23:00 GRINI -> flagged, never auto-corrected.
        day2 = "2032-01-07"
        charles = Client("scan.charles")
        gemini(payload([day2], [emp("CHARLES", [
            cell(day2, "18:00", "23:00", station="GRINI", raw="GRINI 18-23", blocks=[blk("18:00", "23:00", "GRINI")])], hours=6.0)]))
        s, r = self._scan(charles, "scan-charles.png", PNG)
        self.assertEqual(s, 200, r)
        self.assertEqual(r["matching_status"], "PARTIAL_NAME")
        e = r["entries"][0]
        self.assertEqual((e["day"], e["start"], e["end"], e["declared_hours"], e["calculated_hours"]),
                         (day2, "18:00", "23:00", 6.0, 5.0))
        self.assertEqual(e["station"], "GRINI")
        self.assertEqual(e["station_name"], "UNKNOWN STATION")
        self.assertEqual(e["validation_status"], "NEEDS REVIEW")
        self.assertTrue(any("UNKNOWN STATION" in i for i in e["issues"]))
        self.assertTrue(any("Declared hours" in i for i in e["issues"]))
        self.assertTrue(any("printed name" in i.lower() for i in e["issues"]))

    def test_official_match_conflict_payroll_and_manager_approval_audit(self):
        day, day2 = "2032-02-01", "2032-02-03"
        # Admin publishes the official schedule (AI official upload with station TS) for Ana.
        gemini(payload([day], [emp("Ana Demo", [cell(day, "07:00", "13:00", station="TS", blocks=[blk("07:00", "13:00", "TS")])], hours=6.0)]))
        body = upload_body("scan-official.png", PNG + b"official")
        s, draft = self.admin.req("/api/upload", body)
        self.assertEqual(s, 200, draft)
        self.assertTrue(draft.get("auto_published"), draft)
        official = self.ana_client.req("/api/shifts")[1]
        self.assertEqual([(o["day"], o["start"], o["end"]) for o in official if o["day"] == day], [(day, "07:00", "13:00")])
        # Matching scan -> MATCHED.
        gemini(payload([day], [emp("Ana Demo", [cell(day, "07:00", "13:00", station="TS", blocks=[blk("07:00", "13:00", "TS")])], hours=6.0)]))
        s, r = self._scan(self.ana_client, "scan-match.png", PNG)
        self.assertEqual(s, 200, r)
        self.assertEqual(r["entries"][0]["comparison_status"], "MATCHED")
        s, conf = self.ana_client.req("/api/scan/confirm", {"id": r["id"]})
        self.assertEqual(s, 200, conf)
        self.assertEqual(conf["verification_status"], "MATCHED")
        # Conflicting scan (shorter time) -> CONFLICT; official and payroll stay unchanged.
        gemini(payload([day], [emp("Ana Demo", [cell(day, "08:00", "12:00", station="TS", blocks=[blk("08:00", "12:00", "TS")])], hours=4.0)]))
        s, r = self._scan(self.ana_client, "scan-conflict.png", PNG)
        self.assertEqual(s, 200, r)
        self.assertEqual(r["entries"][0]["comparison_status"], "CONFLICT")
        self.assertTrue(any("Time differs" in d for d in r["entries"][0]["official_diff"]))
        s, conf = self.ana_client.req("/api/scan/confirm", {"id": r["id"]})
        self.assertEqual(s, 200, conf)
        self.assertEqual(conf["verification_status"], "CONFLICT")
        official = {o["day"]: o for o in self.ana_client.req("/api/shifts")[1]}
        self.assertEqual((official[day]["start"], official[day]["end"]), ("07:00", "13:00"))
        s, sal = self.ana_client.req("/api/salary", {"month": "2032-02", "half": 1})
        self.assertEqual(sal["scheduled_hours"], 6.0)
        conflict_scan = r["id"]
        # Manager sees the pending scan and approves with a corrected time (09:00-15:00).
        s, pending = self.manager.req("/api/scan/reviews")
        self.assertEqual(s, 200)
        self.assertIn(conflict_scan, [p["id"] for p in pending])
        self.assertEqual(self.manager.req(f"/api/scan/review?id={conflict_scan}")[0], 200)
        entries = [{"day": day, "off": False, "start": "09:00", "end": "15:00", "station": "TS",
                    "blocks": [{"station": "TS", "start": "09:00", "end": "15:00"}]}]
        s, approved = self.manager.req("/api/scan/review", {"id": conflict_scan, "action": "approve",
                                                            "entries": entries, "note": "Checked with printed copy"})
        self.assertEqual(s, 200, approved)
        self.assertEqual(approved["status"], "APPROVED")
        self.assertEqual(approved["verification_status"], "VERIFIED_EMPLOYEE_SCAN")
        official = {o["day"]: o for o in self.ana_client.req("/api/shifts")[1]}
        self.assertEqual((official[day]["start"], official[day]["end"], official[day]["revision"]), ("09:00", "15:00", 2))
        s, sal = self.ana_client.req("/api/salary", {"month": "2032-02", "half": 1})
        self.assertEqual(sal["scheduled_hours"], 6.0)
        revs, _ = exec_db("SELECT * FROM revisions WHERE user_id=? AND day=?", (self.ana_id, day))
        self.assertEqual(len(revs), 1)
        audits, _ = exec_db("SELECT action FROM scan_audit WHERE scan_id=? ORDER BY id", (conflict_scan,))
        self.assertEqual([a["action"] for a in audits], ["UPLOADED", "SUBMITTED", "CORRECTED", "APPROVED"])
        # A scan with no official day stays pending until approved; reject leaves official untouched.
        gemini(payload([day2], [emp("Ana Demo", [cell(day2, "10:00", "16:00", station="FCR", blocks=[blk("10:00", "16:00", "FCR")])], hours=6.0)]))
        s, no_off = self._scan(self.ana_client, "scan-p1.png", PNG)
        self.assertEqual(s, 200, no_off)
        s, conf = self.ana_client.req("/api/scan/confirm", {"id": no_off["id"]})
        self.assertEqual(conf["verification_status"], "PENDING_VERIFICATION")
        self.assertEqual(conf["comparison_status"], "NO_OFFICIAL_SCHEDULE")
        s, rej = self.manager.req("/api/scan/review", {"id": no_off["id"], "action": "reject", "note": "Not in printed copy"})
        self.assertEqual(s, 200, rej)
        self.assertEqual(rej["verification_status"], "REJECTED")
        self.assertNotIn(day2, {o["day"] for o in self.ana_client.req("/api/shifts")[1]})
        # Rescan and approve the no-official day: it becomes official.
        gemini(payload([day2], [emp("Ana Demo", [cell(day2, "10:00", "16:00", station="FCR", blocks=[blk("10:00", "16:00", "FCR")])], hours=6.0)]))
        s, again = self._scan(self.ana_client, "scan-p2.png", PNG)
        self.assertEqual(s, 200, again)
        s, conf = self.ana_client.req("/api/scan/confirm", {"id": again["id"]})
        s, appr = self.admin.req("/api/scan/review", {"id": again["id"], "action": "approve"})
        self.assertEqual(s, 200, appr)
        official = {o["day"]: o for o in self.ana_client.req("/api/shifts")[1]}
        self.assertEqual((official[day2]["start"], official[day2]["end"], official[day2]["station"]), ("10:00", "16:00", "FCR"))
        s, sal = self.ana_client.req("/api/salary", {"month": "2032-02", "half": 1})
        self.assertEqual(sal["scheduled_hours"], 12.0)

    def test_multiple_pages_employee_id_ignored_and_file_validation(self):
        d1, d2 = "2032-03-01", "2032-03-02"
        gemini(payload([d1], [emp("Ana Demo", [cell(d1, "07:00", "13:00", station="TS", blocks=[blk("07:00", "13:00", "TS")])], hours=6.0)]))
        # Queue a second Gemini response for the second page.
        orig = FakeGemini.response
        gemini(payload([d2], [emp("Ana Demo", [cell(d2, "14:00", "20:00", station="BC", blocks=[blk("14:00", "20:00", "BC")])], hours=6.0)]))
        second = FakeGemini.response
        FakeGemini.response = None
        # Use a simple queue handler by swapping response inside a custom wrapper.
        # FakeHandler returns one response per call; monkeypatch a queue via list.
        responses = [orig, second]
        real_do_post = FakeHandler.do_POST

        def queued(self):
            FakeGemini.response = responses.pop(0)
            real_do_post(self)
        FakeHandler.do_POST = queued
        try:
            body = {"files": [
                {"filename": "scan-p1.png", "data": __import__("base64").b64encode(PNG).decode()},
                {"filename": "scan-p2.png", "data": __import__("base64").b64encode(PNG + b"2").decode()},
            ], "employee_id": self.ben_id, "allow_duplicate": True}
            s, r = self.ana_client.req("/api/scan", body)
            self.assertEqual(s, 200, r)
            self.assertEqual(sorted(e["day"] for e in r["entries"]), [d1, d2])
            self.assertEqual(r["employee"]["id"], self.ana_id)
            rows, _ = exec_db("SELECT employee_id FROM employee_scan_entries WHERE scan_id=?", (r["id"],))
            self.assertTrue(rows and all(row["employee_id"] == self.ana_id for row in rows))
        finally:
            FakeHandler.do_POST = real_do_post
        # Invalid file type and too-large file.
        s, err = self._scan(self.ana_client, "scan-big.png", b"plain text not a schedule")
        self.assertEqual(s, 415, err)
        s, err = self._scan(self.ana_client, "scan-big.png", b"\x89PNG\r\n\x1a\n" + b"x" * (5_000_001))
        self.assertEqual(s, 413, err)

    def test_hundred_employee_schedule_returns_only_own_row(self):
        day = "2032-04-01"
        employees = [emp("Ana Demo", [cell(day, "07:00", "13:00", station="TS", blocks=[blk("07:00", "13:00", "TS")])], hours=6.0)]
        other_names = []
        for i in range(99):
            name = f"CREW MEMBER {i:03d}"
            other_names.append(name)
            employees.append(emp(name, [cell(day, f"{(i % 12) + 6:02d}:00", f"{(i % 12) + 12:02d}:00",
                                            station="TS", blocks=[blk(f"{(i % 12) + 6:02d}:00", f"{(i % 12) + 12:02d}:00", "TS")])], hours=6.0))
        gemini(payload([day], employees))
        s, r = self._scan(self.ana_client, "scan-big.png", PNG, allow_duplicate=True)
        self.assertEqual(s, 200, r)
        text = json.dumps(r)
        self.assertEqual(len(r["entries"]), 1)
        self.assertEqual(r["entries"][0]["day"], day)
        self.assertNotIn("CREW MEMBER 000", text)
        self.assertNotIn("CREW MEMBER 098", text)
        self.assertNotIn("detected_count", text)
        self.assertEqual(len(text) < 6000, True)
