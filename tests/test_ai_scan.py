"""AI schedule scanning, matching, review, distribution and protection tests.

A local HTTP server stands in for the Google Gemini generateContent API. It
records the real request sent by app/reader.py (inline base64 image or PDF part,
prompt, response schema and system instruction) and returns structured JSON in
the Gemini candidate format. This exercises the full upload -> AI parsing ->
matching -> review -> publish -> employee distribution path without exposing or
needing a live API key.
"""
import json
import os
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tests.test_features import Base, Client, DEMO_PW, exec_db, upload_body, user_id
from app import db, reader, schedule

TEST_FILENAMES = ("printed-schedule.png", "Revision of printed-schedule.png",
                  "scanned-pages.pdf", "today.png", "photo.webp",
                  "charles.png", "ervin.png", "cancelled.png", "dict.png",
                  "auto.png", "later.png")

TODAY = date.today().isoformat()
FAKE_KEY = "test-gemini-key"
MODEL = "gemini-3.5-flash-lite"


class FakeGemini:
    requests = []
    response = None
    queue = []
    get_response = None
    lock = threading.Lock()


class FakeHandler(BaseHTTPRequestHandler):
    def _send(self, status, payload):
        out = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = {}
        headers = {k.lower(): v for k, v in self.headers.items()}
        with FakeGemini.lock:
            FakeGemini.requests.append({"method": "POST", "path": self.path, "headers": headers, "body": body})
            if FakeGemini.queue:
                status, payload = FakeGemini.queue.pop(0)
            else:
                status, payload = FakeGemini.response or (200, {})
        self._send(status, payload)

    def do_GET(self):
        headers = {k.lower(): v for k, v in self.headers.items()}
        with FakeGemini.lock:
            FakeGemini.requests.append({"method": "GET", "path": self.path, "headers": headers, "body": {}})
            status, payload = FakeGemini.get_response or (200, {})
        self._send(status, payload)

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
    # Remove test records so shared-database tests start from demo data.
    try:
        c = db.connect()
        with c:
            marks = ",".join("?" for _ in TEST_FILENAMES)
            c.execute("DELETE FROM scan_audit WHERE scan_id IN (SELECT id FROM scan_uploads WHERE original_filename IN (%s))" % marks, TEST_FILENAMES)
            c.execute("DELETE FROM employee_scan_entries WHERE scan_id IN (SELECT id FROM scan_uploads WHERE original_filename IN (%s))" % marks, TEST_FILENAMES)
            c.execute("DELETE FROM scan_uploads WHERE original_filename IN (%s)" % marks, TEST_FILENAMES)
            c.execute("DELETE FROM publications WHERE filename IN (%s) OR draft_id IN "
                      "(SELECT id FROM drafts WHERE filename IN (%s))" % (marks, marks), TEST_FILENAMES + TEST_FILENAMES)
            c.execute("DELETE FROM revisions WHERE day LIKE '2031-%' OR day=?", (TODAY,))
            c.execute("DELETE FROM drafts WHERE filename IN (%s)" % marks, TEST_FILENAMES)
            c.execute("DELETE FROM documents WHERE filename IN (%s)" % marks, TEST_FILENAMES)
            c.execute("DELETE FROM shifts WHERE day LIKE '2031-%' OR day=?", (TODAY,))
            c.execute("DELETE FROM shift_blocks WHERE day LIKE '2031-%' OR day=?", (TODAY,))
            c.execute("DELETE FROM stations WHERE code='ZZTEST'")
            c.execute("DELETE FROM notes WHERE text LIKE '%2031-%' OR text LIKE ?", ("%" + TODAY + "%",))
            c.execute("DELETE FROM users WHERE username LIKE 'ai.%'")
            # Base.reset demo users for the tests that run after this module.
            marks_demo = ",".join("?" for _ in ("admin", "manager", "employee", "employee2", "employee3"))
            c.execute("UPDATE users SET must_change=1 WHERE username IN (%s)" % marks_demo,
                      ("admin", "manager", "employee", "employee2", "employee3"))
        c.close()
    except Exception as exc:  # cleanup must not hide test results
        print("test cleanup note:", repr(exc))
    for key, value in _saved_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def set_reply(status, payload):
    with FakeGemini.lock:
        FakeGemini.response = (status, payload)


def set_get_reply(status, payload):
    with FakeGemini.lock:
        FakeGemini.get_response = (status, payload)


def gemini_reply(payload, finish_reason="STOP"):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return 200, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish_reason}]}


def api_error(code, status, message):
    return code, {"error": {"code": code, "status": status, "message": message}}


def cell(day, start=None, end=None, off=False, empty=False, station=None, break_minutes=None,
         break_text=None, raw="", confidence=0.95, unclear=False, station_unclear=False, blocks=None):
    return {"date": day, "start": start, "end": end, "off": off, "empty": empty, "station": station,
            "break_minutes": break_minutes, "break_text": break_text, "raw": raw or (station or ""),
            "confidence": confidence, "unclear": unclear, "station_unclear": station_unclear,
            "blocks": blocks if blocks is not None else []}


def last_request():
    with FakeGemini.lock:
        return FakeGemini.requests[-1]


def request_count():
    with FakeGemini.lock:
        return len(FakeGemini.requests)


def ensure_staff(admin, accounts):
    """Create test employee accounts if needed and return username -> id."""
    for username, name in accounts:
        s, res = admin.req("/api/employees", {"username": username, "name": name,
                                              "password": "Temp-pass-2026", "role": "employee"})
        assert s in (200, 409), (username, s, res)
    return {username: user_id(username) for username, _ in accounts}


class TestAIScan(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        admin = Client("admin")
        cls.ids = ensure_staff(admin, [
            ("ai.josh", "JOSH"), ("ai.joshua", "JOSHUA"), ("ai.myca", "Myca"),
            ("ai.dana", "Dana Low"),
        ])
        cls.ana = user_id("employee")
        cls.ben = user_id("employee2")
        cls.cara = user_id("employee3")
        cls.admin = admin

    def test_hour_timeline_scan_review_publish_revise_duplicate(self):
        admin = self.admin
        day = "2031-12-14"
        payload = {
            "layout": "hour_timeline", "year": 2031, "dates": [day],
            "warnings": ["Photo slightly tilted; check the first row."],
            "employees": [
                {"name": "Ana Demo", "name_confidence": 0.99, "page": 1,
                 "cells": [cell(day, "07:00", "13:00", station="TS", break_minutes=30,
                                break_text="30 min break", raw="TS 7-13 (30 min break)", confidence=0.97)]},
                {"name": "Bem Demo", "name_confidence": 0.90, "page": 1,
                 "cells": [cell(day, "09:00", "17:00", station="MDA", raw="MDA 9-17", confidence=0.90)]},
                {"name": "JOSH", "name_confidence": 0.95, "page": 1,
                 "cells": [cell(day, "00:00", "06:00", station="MDC", raw="MDC 0-6", confidence=0.95)]},
                {"name": "JOSHUA", "name_confidence": 0.96, "page": 1,
                 "cells": [cell(day, "14:00", "22:00", station="FCR", raw="FCR 14-22", confidence=0.96)]},
                {"name": "JOS", "name_confidence": 0.82, "page": 1,
                 "cells": [cell(day, "06:00", "12:00", station="GR", raw="GR 6-12", confidence=0.85)]},
                {"name": "MYCA 06/10", "name_confidence": 0.90, "page": 1,
                 "cells": [cell(day, "07:00", "13:00", station="FCOT", raw="FCOT 7-13", confidence=0.91)]},
                {"name": "UNKNOWN CREW", "name_confidence": 0.93, "page": 1,
                 "cells": [cell(day, "07:00", "13:00", station="GRAS", raw="GRAS 7-13", confidence=0.90)]},
                {"name": "Cara Demo", "name_confidence": 0.99, "page": 1,
                 "cells": [cell(day, off=True, raw="RD", confidence=0.99)]},
                {"name": "Dana Low", "name_confidence": 0.98, "page": 1,
                 "cells": [cell(day, "10:00", "16:00", station="GEL", raw="GEL 10-16", confidence=0.42)]},
            ],
        }
        set_reply(*gemini_reply(payload))
        raw = b"\x89PNG\r\n\x1a\n" + b"timeline-schedule-photo-2031-12-14" * 8
        s, d = admin.req("/api/upload", upload_body("printed-schedule.png", raw))
        self.assertEqual(s, 200, d)
        self.assertTrue(d["ocr"])
        self.assertEqual(d["meta"]["layout"], "hour_timeline")
        self.assertEqual(d["meta"]["dates"], [day])
        self.assertEqual(len(d["meta"]["warnings"]), 1)
        self.assertEqual(d["uploaded_by"], "Demo Admin")

        req = last_request()
        self.assertTrue(req["path"].endswith(f"/v1beta/models/{MODEL}:generateContent"), req["path"])
        self.assertEqual(req["headers"].get("x-goog-api-key"), FAKE_KEY)
        self.assertNotIn(FAKE_KEY, json.dumps(d))
        self.assertNotIn("x-goog-api-key", json.dumps(d))
        body = req["body"]
        gen = body["generationConfig"]
        self.assertEqual((gen["responseMimeType"], gen["temperature"]), ("application/json", 0))
        self.assertEqual(gen["responseSchema"]["required"], ["layout", "dates", "employees"])
        self.assertIn("systemInstruction", body)
        parts = body["contents"][0]["parts"]
        self.assertEqual(parts[0]["inlineData"]["mimeType"], "image/png")
        self.assertTrue(parts[0]["inlineData"]["data"])
        self.assertIn("Hour-timeline", parts[1]["text"])
        self.assertIn(str(date.today().year), parts[1]["text"])

        rows = {r["name"]: r for r in d["rows"]}
        ana = rows["Ana Demo"]
        self.assertEqual((ana["user_id"], ana["status"], ana["match_method"]), (self.ana, "VERIFIED", "exact"))
        self.assertEqual(ana["cells"][day], "07:00-13:00")
        self.assertEqual((ana["details"][day]["station"], ana["details"][day]["break_minutes"]), ("TS", 30))
        self.assertEqual(ana["details"][day]["break_text"], "30 min break")
        self.assertEqual(ana["issues"], [])

        # Close matches are suggestions only, never automatic.
        bem = rows["Bem Demo"]
        self.assertEqual((bem["user_id"], bem["status"]), (None, "NEEDS REVIEW"))
        self.assertEqual(bem["match_candidates"][0]["user_id"], self.ben)
        self.assertTrue(any("Close name match needs review" in i for i in bem["issues"]))
        # MDA is not in the supplied station guide: keep the printed code, flag UNKNOWN STATION.
        self.assertTrue(any("MDA is not in the station guide (UNKNOWN STATION)" in i for i in bem["issues"]), bem["issues"])
        self.assertEqual(bem["details"][day]["station"], "MDA")
        self.assertEqual(bem["details"][day]["blocks"][0]["station_name"], "UNKNOWN STATION")
        jos = rows["JOS"]
        self.assertEqual((jos["user_id"], jos["status"]), (None, "NEEDS REVIEW"))
        self.assertEqual([c["user_id"] for c in jos["match_candidates"]], [self.ids["ai.josh"]])
        self.assertNotIn(self.ids["ai.joshua"], [c["user_id"] for c in jos["match_candidates"]])

        # Similar names never merge: JOSH and JOSHUA match their own accounts.
        self.assertEqual(rows["JOSH"]["user_id"], self.ids["ai.josh"])
        self.assertEqual(rows["JOSHUA"]["user_id"], self.ids["ai.joshua"])
        self.assertNotEqual(rows["JOSH"]["user_id"], rows["JOSHUA"]["user_id"])
        # Guide code: the official station name is filled in from the dictionary.
        self.assertEqual(rows["Ana Demo"]["details"][day]["station_name"], "Table Service")
        self.assertEqual(rows["JOSH"]["status"], "NEEDS REVIEW")
        self.assertTrue(any("MDC is not in the station guide" in i for i in rows["JOSH"]["issues"]))
        self.assertEqual(rows["JOSHUA"]["status"], "VERIFIED")
        # Printed date codes are removed; the unique real account matches and is ready.
        myca = rows["MYCA 06/10"]
        self.assertEqual((myca["user_id"], myca["status"], myca["match_method"]),
                         (self.ids["ai.myca"], "VERIFIED", "exact"))
        self.assertEqual(myca["match_candidates"], [])
        # Any flagged or unmatched row keeps the whole file in review, not auto-published.
        self.assertFalse(d["auto_published"])
        self.assertFalse(d["published"])

        # Unknown employees are unmatched and no account is created.
        unknown = rows["UNKNOWN CREW"]
        self.assertEqual((unknown["user_id"], unknown["status"], unknown["match_candidates"]),
                         (None, "UNMATCHED", []))
        self.assertIn("No matching employee account", unknown["issues"])
        names = [e["name"] for e in admin.req("/api/employees")[1]]
        self.assertNotIn("UNKNOWN CREW", names)

        # RD is preserved; low confidence is highlighted, not silently accepted.
        cara = rows["Cara Demo"]
        self.assertEqual((cara["status"], cara["cells"][day], cara["details"][day]["off"]), ("VERIFIED", "RD", 1))
        dana = rows["Dana Low"]
        self.assertEqual((dana["user_id"], dana["status"]), (self.ids["ai.dana"], "NEEDS REVIEW"))
        self.assertTrue(any("Low confidence" in i for i in dana["issues"]))

        # Nothing is published before the admin fixes and confirms the draft.
        before = request_count()
        s, err = admin.req("/api/publish", {"id": d["id"], "rows": d["rows"]})
        self.assertEqual(s, 400)
        self.assertIn("Match", err["error"])
        self.assertEqual(admin.req(f"/api/shifts?user_id={self.ana}&from={day}&to={day}")[1], [])

        # Authorized revision: fix matches, confirm the low-confidence row, skip unknown/non-employees.
        fixed = d["rows"]
        by_name = {r["name"]: r for r in fixed}
        for name, target in (("Bem Demo", self.ben),):
            r = by_name[name]
            r["user_id"] = target
            r["match_method"] = "manual"
            r["match_confirmed"] = True
            r["name_reviewed"] = True
        for name in ("JOS", "UNKNOWN CREW"):
            by_name[name]["skip"] = True
        dana_row = by_name["Dana Low"]
        dana_row["details"][day]["reviewed"] = True
        dana_row["details"][day]["confidence"] = 1
        dana_row["details"][day]["unclear"] = False

        # Unreviewed station codes outside the guide block publishing until the manager confirms them.
        s, blocked = admin.req("/api/publish", {"id": d["id"], "rows": fixed})
        self.assertEqual(s, 400)
        self.assertIn("not in the station guide", blocked["error"])
        for name in ("Bem Demo", "JOSH"):
            by_name[name]["details"][day]["reviewed"] = True
            by_name[name]["details"][day]["blocks"][0]["reviewed"] = True

        s, saved = admin.req("/api/draft/save", {"id": d["id"], "rows": fixed})
        self.assertEqual(s, 200, saved)
        self.assertEqual((saved["uploaded_by"], saved["edited_by"]), ("Demo Admin", "Demo Admin"))
        saved_by_name = {r["name"]: r for r in saved["rows"]}
        self.assertEqual(saved_by_name["Bem Demo"]["status"], "VERIFIED")
        self.assertEqual(saved_by_name["Bem Demo"]["details"][day]["station_name"], "UNKNOWN STATION")
        self.assertEqual(saved_by_name["Dana Low"]["status"], "VERIFIED")
        self.assertEqual(saved_by_name["JOS"]["skip"], True)

        s, pub = admin.req("/api/publish", {"id": d["id"], "rows": saved["rows"]})
        self.assertEqual(s, 200, pub)
        self.assertEqual(pub, {"published": 7, "employees": 7, "added": 7, "updated": 0})

        def shifts_for(uid):
            return admin.req(f"/api/shifts?user_id={uid}&from={day}&to={day}")[1]

        ana_shift = shifts_for(self.ana)[0]
        self.assertEqual((ana_shift["day"], ana_shift["start"], ana_shift["end"], ana_shift["off"],
                          ana_shift["station"], ana_shift["break_minutes"], ana_shift["break_text"]),
                         (day, "07:00", "13:00", 0, "TS", 30, "30 min break"))
        bem_shift = shifts_for(self.ben)[0]
        self.assertEqual((bem_shift["start"], bem_shift["end"], bem_shift["station"]), ("09:00", "17:00", "MDA"))
        self.assertEqual(bem_shift["blocks"], [{"seq": 0, "start": "09:00", "end": "17:00", "station": "MDA",
                                                "station_name": "UNKNOWN STATION", "break_minutes": None, "break_text": None}])
        self.assertEqual(ana_shift["blocks"], [{"seq": 0, "start": "07:00", "end": "13:00", "station": "TS",
                                                "station_name": "Table Service", "break_minutes": 30, "break_text": "30 min break"}])
        josh_shift = shifts_for(self.ids["ai.josh"])
        joshua_shift = shifts_for(self.ids["ai.joshua"])
        self.assertEqual([(x["start"], x["end"], x["station"]) for x in josh_shift], [("00:00", "06:00", "MDC")])
        self.assertEqual([(x["start"], x["end"], x["station"]) for x in joshua_shift], [("14:00", "22:00", "FCR")])
        self.assertEqual(shifts_for(self.ids["ai.myca"])[0]["station"], "FCOT")
        self.assertEqual(shifts_for(self.ids["ai.dana"])[0]["station"], "GEL")
        cara_shift = shifts_for(self.cara)[0]
        self.assertEqual((cara_shift["start"], cara_shift["end"], cara_shift["off"]), (None, None, 1))

        # Employee receives the schedule, station and notification; other employees stay private.
        emp = Client("employee")
        own = emp.req("/api/shifts")[1]
        mine = [x for x in own if x["day"] == day]
        self.assertEqual(len(mine), 1)
        self.assertEqual((mine[0]["station"], mine[0]["break_minutes"]), ("TS", 30))
        self.assertTrue(all(x["user_id"] if "user_id" in x else True for x in own))
        other = emp.req(f"/api/shifts?user_id={self.ben}")[1]
        self.assertEqual(other, own)
        notes = emp.req("/api/notes")[1]
        self.assertEqual((notes[0]["type"], notes[0]["text"]), ("schedule_new", f"New schedule published for {day}."))

        pubs = admin.req("/api/publications")[1]
        self.assertEqual((pubs[0]["filename"], pubs[0]["employees"], pubs[0]["entries"], pubs[0]["updates"]),
                         ("printed-schedule.png", 7, 7, 0))
        detail = admin.req("/api/draft", {"id": d["id"]})[1]
        self.assertEqual((detail["published"], detail["reviewed_by"], detail["edited_by"]),
                         (True, "Demo Admin", "Demo Admin"))
        self.assertTrue(detail["ocr"])

        # Revision: change time and station; history, revision counter and employee notice update.
        s, rev = admin.req("/api/revise", {"id": d["id"]})
        self.assertEqual(s, 200, rev)
        self.assertTrue(rev["ocr"])
        self.assertEqual(rev["filename"], "Revision of printed-schedule.png")
        rev_ana = next(r for r in rev["rows"] if r["name"] == "Ana Demo")
        rev_ana["cells"][day] = "08:00-14:00"
        rev_ana["details"][day]["start"] = "08:00"
        rev_ana["details"][day]["end"] = "14:00"
        rev_ana["details"][day]["station"] = "FCR"
        s, repub = admin.req("/api/publish", {"id": rev["id"], "rows": rev["rows"]})
        self.assertEqual((s, repub), (200, {"published": 7, "employees": 7, "added": 0, "updated": 1}))
        updated = shifts_for(self.ana)
        self.assertEqual(len(updated), 1)
        self.assertEqual((updated[0]["start"], updated[0]["end"], updated[0]["station"], updated[0]["revision"]),
                         ("08:00", "14:00", "FCR", 2))
        revision = admin.req("/api/revisions")[1][0]
        self.assertEqual((revision["day"], revision["old_start"], revision["new_start"],
                          revision["old_station"], revision["new_station"], revision["changed_by_name"]),
                         (day, "07:00", "08:00", "TS", "FCR", "Demo Admin"))
        notes = emp.req("/api/notes")[1]
        self.assertEqual((notes[0]["type"], notes[0]["text"]),
                         ("schedule_update", f"Your schedule was updated for {day}."))

        # Duplicate upload warning: same bytes are detected without calling the AI again.
        calls = request_count()
        s, dup = admin.req("/api/upload", upload_body("printed-schedule.png", raw))
        self.assertEqual(s, 409, dup)
        self.assertIn("already uploaded", dup["error"])
        self.assertEqual(dup["duplicate"]["draft_id"], d["id"])
        self.assertTrue(dup["duplicate"]["published"])
        self.assertEqual(request_count(), calls)
        again_body = upload_body("printed-schedule.png", raw)
        again_body["allow_duplicate"] = True
        s, again = admin.req("/api/upload", again_body)
        self.assertEqual(s, 200, again)
        self.assertNotEqual(again["id"], d["id"])
        self.assertEqual(request_count(), calls + 1)

        # Restricted endpoints stay admin-only.
        for client in (Client("manager"), Client("employee")):
            self.assertEqual(client.req("/api/upload", upload_body("x.png", raw))[0], 403)
            self.assertEqual(client.req("/api/draft/save", {"id": 1, "rows": []})[0], 403)
            self.assertEqual(client.req("/api/publish", {"id": 1, "rows": []})[0], 403)

    def test_pdf_date_columns_empty_overnight_and_multipage_merge(self):
        admin = self.admin
        dates = ["2031-06-01", "2031-06-02", "2031-06-03"]
        payload = {
            "layout": "date_columns", "year": 2031, "dates": dates, "warnings": [],
            "employees": [
                {"name": "Ana Demo", "name_confidence": 0.98, "page": 1, "cells": [
                    cell(dates[0], "07:00", "13:00", station="TS", confidence=0.96),
                    cell(dates[1], empty=True, raw="", confidence=0.99),
                    cell(dates[2], off=True, raw="OFF", confidence=0.99),
                ]},
                {"name": "Cara Demo", "name_confidence": 0.98, "page": 1, "cells": [
                    cell(dates[0], off=True, raw="RD", confidence=0.99),
                    cell(dates[1], "22:00", "06:00", station="GRFINI / GR", confidence=0.93),
                ]},
                {"name": "Cara Demo", "name_confidence": 0.98, "page": 2, "cells": [
                    cell(dates[2], "09:00", "17:00", station="GREG", confidence=0.95),
                ]},
            ],
        }
        set_reply(*gemini_reply(payload))
        raw = b"%PDF-1.4\n" + b"fake multi-page scanned schedule 2031-06" * 5 + b"\n%%EOF\n"
        s, d = admin.req("/api/upload", upload_body("scanned-pages.pdf", raw))
        self.assertEqual(s, 200, d)
        # Every row matches a real account and is clear, so the file publishes at once.
        self.assertTrue(d["auto_published"])
        self.assertTrue(d["published"])
        self.assertEqual(d["auto_result"], {"published": 5, "employees": 2, "added": 5, "updated": 0})
        req = last_request()
        part = req["body"]["contents"][0]["parts"][0]
        self.assertEqual(part["inlineData"]["mimeType"], "application/pdf")
        self.assertTrue(part["inlineData"]["data"])
        self.assertEqual(len(d["rows"]), 2)  # Cara's pages merge into one employee row
        rows = {r["name"]: r for r in d["rows"]}
        ana = rows["Ana Demo"]
        self.assertEqual(ana["status"], "VERIFIED")
        self.assertEqual(ana["issues"], [])
        self.assertEqual(ana["cells"], {dates[0]: "07:00-13:00", dates[1]: "", dates[2]: "OFF"})
        self.assertTrue(ana["details"][dates[1]]["empty"])
        cara = rows["Cara Demo"]
        self.assertEqual(cara["status"], "VERIFIED")
        self.assertEqual(cara["cells"], {dates[0]: "RD", dates[1]: "22:00-06:00", dates[2]: "09:00-17:00"})
        self.assertEqual(cara["details"][dates[1]]["station"], "GRFINI / GR")
        self.assertEqual(cara["details"][dates[1]]["station_name"], "Grill Initiator / Grill")
        self.assertEqual(cara["details"][dates[2]]["station_name"], "Grill Eggs")
        self.assertEqual(cara["issues"], [])

        ana_shifts = admin.req(f"/api/shifts?user_id={self.ana}&from={dates[0]}&to={dates[2]}")[1]
        # Empty cell on 2031-06-02 is recognized as no shift and skipped; no shift is invented.
        self.assertEqual([(x["day"], x["start"], x["end"], x["off"]) for x in ana_shifts], [
            (dates[0], "07:00", "13:00", 0), (dates[2], None, None, 1)])
        cara_shifts = admin.req(f"/api/shifts?user_id={self.cara}&from={dates[0]}&to={dates[2]}")[1]
        self.assertEqual([(x["day"], x["start"], x["end"], x["station"]) for x in cara_shifts], [
            (dates[0], None, None, None),
            (dates[1], "22:00", "06:00", "GRFINI / GR"),
            (dates[2], "09:00", "17:00", "GREG"),
        ])

    def test_dashboard_shows_station_and_break_for_today(self):
        admin = self.admin
        payload = {
            "layout": "hour_timeline", "year": date.today().year, "dates": [TODAY], "warnings": [],
            "employees": [
                {"name": "Ana Demo", "name_confidence": 0.99,
                 "cells": [cell(TODAY, "07:00", "13:00", station="TS", break_minutes=30,
                                break_text="30 min break", confidence=0.97)]},
            ],
        }
        set_reply(*gemini_reply(payload))
        raw = b"\x89PNG\r\n\x1a\n" + b"today-dashboard-station-test" * 6
        s, d = admin.req("/api/upload", upload_body("today.png", raw))
        self.assertEqual(s, 200, d)
        self.assertTrue(d["auto_published"])
        self.assertTrue(d["published"])
        emp = Client("employee")
        dash = emp.req("/api/dashboard")[1]
        today = dash["today_shift"]
        self.assertEqual((today["day"], today["start"], today["end"], today["station"],
                          today["break_minutes"], today["break_text"]),
                         (TODAY, "07:00", "13:00", "TS", 30, "30 min break"))
        mine = next(x for x in dash["upcoming"] if x["day"] == TODAY)
        self.assertEqual((mine["station"], mine["break_minutes"]), ("TS", 30))
        self.assertEqual(dash["next"]["station"], "TS")

    def test_auto_publish_real_accounts_skip_unregistered_and_rematch(self):
        admin = self.admin
        day = "2031-11-03"
        payload = {
            "layout": "hour_timeline", "year": 2031, "dates": [day], "warnings": [],
            "employees": [
                {"name": "ANA", "name_confidence": 0.98,
                 "cells": [cell(day, "07:00", "13:00", station="TS", confidence=0.95)]},
                {"name": "NOT REGISTERED", "name_confidence": 0.98,
                 "cells": [cell(day, "09:00", "15:00", station="FCR", confidence=0.95)]},
            ],
        }
        set_reply(*gemini_reply(payload))
        raw = b"\x89PNG\r\n\x1a\n" + b"auto-publish-registered-crew-photo" * 6
        s, d = admin.req("/api/upload", upload_body("auto.png", raw))
        self.assertEqual(s, 200, d)
        # ANA is the registered account 'Ana'; the unregistered name is skipped.
        self.assertTrue(d["auto_published"])
        self.assertEqual(d["auto_result"], {"published": 1, "employees": 1, "added": 1, "updated": 0})
        rows = {r["name"]: r for r in d["rows"]}
        self.assertEqual(rows["ANA"]["user_id"], self.ana)
        self.assertEqual(rows["ANA"]["status"], "VERIFIED")
        self.assertTrue(rows["NOT REGISTERED"]["skip"])
        own = [x for x in admin.req(f"/api/shifts?user_id={self.ana}&from={day}&to={day}")[1]]
        self.assertEqual([(x["start"], x["end"], x["station"]) for x in own], [("07:00", "13:00", "TS")])

        # Account registered after the upload: opening the draft matches it again.
        later = {
            "layout": "hour_timeline", "year": 2031, "dates": [day], "warnings": [],
            "employees": [{"name": "NEWBIE", "name_confidence": 0.98,
                           "cells": [cell(day, "08:00", "14:00", station="GR", confidence=0.95)]}],
        }
        set_reply(*gemini_reply(later))
        raw2 = b"\x89PNG\r\n\x1a\n" + b"new-account-registers-later-photo" * 6
        s, d2 = admin.req("/api/upload", upload_body("later.png", raw2))
        self.assertEqual(s, 200, d2)
        self.assertFalse(d2["auto_published"])
        self.assertEqual((d2["rows"][0]["user_id"], d2["rows"][0]["status"]), (None, "UNMATCHED"))
        ids = ensure_staff(admin, [("ai.newbie", "Newbie")])
        s, refreshed = admin.req("/api/draft", {"id": d2["id"]})
        self.assertEqual(s, 200, refreshed)
        self.assertEqual((refreshed["rows"][0]["user_id"], refreshed["rows"][0]["status"]),
                         (ids["ai.newbie"], "VERIFIED"))
        s, pub = admin.req("/api/publish", {"id": d2["id"], "rows": refreshed["rows"]})
        self.assertEqual(s, 200, pub)
        self.assertEqual(pub, {"published": 1, "employees": 1, "added": 1, "updated": 0})

    def test_webp_upload_and_printed_hours_mismatch(self):
        admin = self.admin
        day = "2031-08-05"
        payload = {
            "layout": "hour_timeline", "year": 2031, "dates": [day], "warnings": [],
            "employees": [
                {"name": "Ana Demo", "name_confidence": 0.99, "hours": 7.5,
                 "cells": [cell(day, "07:00", "13:00", station="TS", raw="TS 7-13 (7.5 Hrs)", confidence=0.95)]},
            ],
        }
        set_reply(*gemini_reply(payload))
        raw = b"RIFF\x00\x00\x00\x00WEBPVP8X" + b"webp schedule photo test" * 6
        s, d = admin.req("/api/upload", upload_body("photo.webp", raw))
        self.assertEqual(s, 200, d)
        self.assertTrue(d["ocr"])
        row = d["rows"][0]
        self.assertEqual((row["printed_hours"], row["status"]), (7.5, "NEEDS REVIEW"))
        self.assertTrue(any("Declared hours (7.5) do not match calculated hours (6.0)" in i for i in row["issues"]), row["issues"])
        self.assertEqual(row["details"][day]["calculated_hours"], 6.0)
        self.assertEqual(row["details"][day]["station_name"], "Table Service")
        part = last_request()["body"]["contents"][0]["parts"][0]
        self.assertEqual(part["inlineData"]["mimeType"], "image/webp")
        # Confirming the cell clears the mismatch and keeps the printed Hrs value on the draft.
        row["details"][day]["reviewed"] = True
        s, saved = admin.req("/api/draft/save", {"id": d["id"], "rows": d["rows"]})
        self.assertEqual(s, 200, saved)
        self.assertEqual((saved["rows"][0]["status"], saved["rows"][0]["printed_hours"]), ("VERIFIED", 7.5))

    def test_errors_do_not_create_partial_drafts(self):
        admin = self.admin
        before = len(admin.req("/api/drafts")[1])
        png = b"\x89PNG\r\n\x1a\n" + b"error-case-image" * 10

        set_reply(*api_error(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key."))
        s, out = admin.req("/api/upload", upload_body("bad-key.png", png))
        self.assertEqual(s, 400)
        self.assertIn("refused the API key", out["error"])
        self.assertEqual(len(admin.req("/api/drafts")[1]), before)

        set_reply(*api_error(429, "RESOURCE_EXHAUSTED", "Quota exceeded. Please retry later."))
        s, out = admin.req("/api/upload", upload_body("busy.png", png))
        self.assertEqual(s, 400)
        self.assertIn("busy", out["error"])

        set_reply(*api_error(500, "INTERNAL", "Internal error encountered."))
        s, out = admin.req("/api/upload", upload_body("oops.png", png))
        self.assertEqual(s, 400)
        self.assertIn("HTTP 500", out["error"])

        # Truncated AI output is an error, not a partial draft.
        set_reply(*gemini_reply({"layout": "date_columns", "dates": [], "employees": []}, finish_reason="MAX_TOKENS"))
        s, out = admin.req("/api/upload", upload_body("too-big.png", png))
        self.assertEqual(s, 400)
        self.assertIn("too large", out["error"])
        self.assertEqual(len(admin.req("/api/drafts")[1]), before)

        # Unreadable AI result.
        set_reply(*gemini_reply("I cannot read this."))
        s, out = admin.req("/api/upload", upload_body("unreadable.png", png))
        self.assertEqual(s, 400)
        self.assertIn("no schedule data", out["error"])

        # Empty structure is rejected.
        set_reply(*gemini_reply({"layout": "unknown", "dates": [], "employees": [], "warnings": ["blurred"]}))
        s, out = admin.req("/api/upload", upload_body("empty.png", png))
        self.assertEqual(s, 400)
        self.assertIn("No employee rows", out["error"])
        self.assertEqual(len(admin.req("/api/drafts")[1]), before)

        # Service unreachable.
        base = os.environ["OCR_API_URL"]
        os.environ["OCR_API_URL"] = "http://127.0.0.1:1/v1beta"
        try:
            s, out = admin.req("/api/upload", upload_body("offline.png", png))
            self.assertEqual(s, 400)
            self.assertIn("could not be reached", out["error"])
        finally:
            os.environ["OCR_API_URL"] = base

    def test_ai_connection_check_and_retry(self):
        admin, employee = self.admin, Client("employee")
        s, _ = employee.req("/api/ocr/test", {})
        self.assertEqual(s, 403)

        s, settings = admin.req("/api/settings")
        self.assertTrue(settings["ocr_configured"])
        self.assertEqual(settings["ocr_model"], MODEL)
        self.assertEqual(settings["ocr_key_state"], "unusual")  # fake key does not start with AIza

        set_get_reply(200, {"name": f"models/{MODEL}", "supportedGenerationMethods": ["generateContent"]})
        s, out = admin.req("/api/ocr/test", {})
        self.assertEqual(s, 200, out)
        self.assertTrue(out["ok"])
        self.assertTrue(out["model_listed"])
        self.assertEqual(out["model"], MODEL)
        self.assertIn("accepted the key", out["message"])
        req = last_request()
        self.assertEqual((req["method"], req["path"]), ("GET", f"/v1beta/models/{MODEL}"))
        self.assertEqual(req["headers"].get("x-goog-api-key"), FAKE_KEY)
        self.assertNotIn(FAKE_KEY, json.dumps(out))

        # Model not available for this key -> clear error.
        set_get_reply(*api_error(404, "NOT_FOUND", f"models/{MODEL} is not found"))
        s, out = admin.req("/api/ocr/test", {})
        self.assertEqual(s, 400)
        self.assertIn("not available", out["error"])

        set_get_reply(*api_error(401, "UNAUTHENTICATED", "Request had invalid authentication credentials. Invalid API key."))
        s, out = admin.req("/api/ocr/test", {})
        self.assertEqual(s, 400)
        self.assertIn("refused the key", out["error"])
        self.assertNotIn(FAKE_KEY, out["error"])
        set_get_reply(200, {"name": f"models/{MODEL}", "supportedGenerationMethods": ["generateContent"]})

        saved = os.environ.pop("GEMINI_API_KEY", None)
        try:
            s, out = admin.req("/api/ocr/test", {})
            self.assertEqual(s, 400)
            self.assertIn("not set", out["error"])
        finally:
            if saved is not None:
                os.environ["GEMINI_API_KEY"] = saved

        # A temporary service error is retried once and can succeed.
        with FakeGemini.lock:
            FakeGemini.requests.clear()
            FakeGemini.queue = [api_error(503, "UNAVAILABLE", "temporary"), (200, {"ok": True})]
        try:
            self.assertEqual(reader._call_api({"contents": []}), {"ok": True})
            self.assertEqual(request_count(), 2)
        finally:
            with FakeGemini.lock:
                FakeGemini.queue = []

    def test_hundred_employee_rows_and_matching_rules(self):
        # 100 employee rows in one schedule, direct structured parsing (fast, no HTTP).
        employees = [{"id": i + 1, "name": f"Crew Member {i + 1:03d}", "username": f"crew{i + 1}",
                      "role": "employee", "active": 1} for i in range(100)]
        dates = ["2031-08-01", "2031-08-02"]
        payload = {"layout": "date_columns", "year": 2031, "dates": dates, "warnings": [], "employees": [
            {"name": e["name"], "name_confidence": 0.98, "cells": [
                cell(dates[0], "07:00", "13:00", station="TS", confidence=0.95),
                cell(dates[1], off=True, raw="OFF", confidence=0.99),
            ]} for e in employees]}
        rows, meta = schedule.parse_ai_schedule(payload, employees)
        self.assertEqual((len(rows), len(meta["dates"])), (100, 2))
        self.assertTrue(all(r["user_id"] == i + 1 for i, r in enumerate(rows)))
        self.assertTrue(all(r["status"] == "VERIFIED" and not r["issues"] for r in rows))
        self.assertEqual(rows[99]["cells"][dates[0]], "07:00-13:00")
        self.assertEqual(rows[99]["details"][dates[0]]["station"], "TS")
        self.assertEqual(meta["model"], MODEL)

        # Similar names and duplicate registered names are never auto-merged.
        people = [{"id": 1, "name": "JOSH", "username": "j1", "role": "employee", "active": 1},
                  {"id": 2, "name": "JOSHUA", "username": "j2", "role": "employee", "active": 1},
                  {"id": 3, "name": "Alex", "username": "a1", "role": "employee", "active": 1},
                  {"id": 4, "name": "Alex", "username": "a2", "role": "employee", "active": 1},
                  {"id": 5, "name": "Myca", "username": "m1", "role": "employee", "active": 1}]
        self.assertEqual(schedule.match_employee("JOSH", people)["user_id"], 1)
        self.assertEqual(schedule.match_employee("JOSHUA", people)["user_id"], 2)
        jos = schedule.match_employee("JOS", people)
        self.assertIsNone(jos["user_id"])
        self.assertEqual(jos["match_method"], "suggested")
        self.assertIn(1, [c["user_id"] for c in jos["match_candidates"]])
        dup = schedule.match_employee("Alex", people)
        self.assertIsNone(dup["user_id"])
        self.assertEqual(sorted(c["user_id"] for c in dup["match_candidates"]), [3, 4])
        myca = schedule.match_employee("MYCA 06/10", people)
        self.assertEqual((myca["user_id"], myca["match_method"]), (5, "exact"))

        # First names and usernames match a real active account only when unique.
        team = [{"id": 10, "name": "Michael Santos", "username": "michael123", "role": "employee", "active": 1},
                {"id": 11, "name": "Miralyne Ladeza", "username": "miralyne06", "role": "employee", "active": 1},
                {"id": 12, "name": "Gone", "username": "gone", "role": "employee", "active": 0}]
        self.assertEqual(schedule.match_employee("MICHAEL", team)["user_id"], 10)
        self.assertEqual(schedule.match_employee("miralyne06", team)["user_id"], 11)
        self.assertEqual(schedule.match_employee("MIRALYNE 23/10", team)["user_id"], 11)
        self.assertEqual(schedule.match_employee("GONE", team)["user_id"], None)
        twins = team + [{"id": 13, "name": "Michael Reyes", "username": "mike", "role": "employee", "active": 1}]
        amb = schedule.match_employee("MICHAEL", twins)
        self.assertIsNone(amb["user_id"])
        self.assertEqual(sorted(c["user_id"] for c in amb["match_candidates"]), [10, 13])

        # Unreadable time/station and missing names produce clear review flags.
        bad = {"layout": "date_columns", "dates": ["2031-08-01"], "employees": [
            {"name": "JOSH", "name_confidence": 0.9, "cells": [
                cell("2031-08-01", start="25:99", end=None, station="TS", raw="TS ??", confidence=0.3, unclear=True)]},
            {"name": "JOSHUA", "name_confidence": 0.9, "cells": [
                cell("2031-08-01", "07:00", "13:00", station="TS", confidence=0.9, station_unclear=True)]},
            {"name": "", "name_confidence": 0.1, "cells": [
                cell("2031-08-01", "07:00", "13:00", station="TS", confidence=0.9)]},
        ]}
        rows2, _ = schedule.parse_ai_schedule(bad, people)
        by = {r["name"]: r for r in rows2}
        self.assertEqual(by["JOSH"]["status"], "INVALID")
        self.assertEqual(by["JOSH"]["cells"]["2031-08-01"], "?")
        self.assertEqual(by["JOSHUA"]["status"], "NEEDS REVIEW")
        self.assertTrue(any("Station unclear" in i for i in by["JOSHUA"]["issues"]))
        self.assertEqual(by[""]["status"], "INVALID")
        self.assertIn("Employee name is missing", by[""]["issues"])

    def test_charles_case_station_guide_blocks_cancel_and_dictionary(self):
        admin = self.admin
        ids = ensure_staff(admin, [("ai.charles", "CHARLES"), ("ai.ervin", "ERVIN")])
        day = "2031-12-22"

        # Station guide is a database dictionary seeded from the supplied PDF.
        s, guide = admin.req("/api/stations")
        self.assertEqual(s, 200, guide)
        self.assertIn("Combined", guide["source"])
        codes = {x["code"]: x for x in guide["stations"]}
        self.assertEqual(codes["GRFINI"]["name"], "Grill Initiator")
        self.assertEqual(codes["GRINIV"]["name"], "Ground Floor Initiator")
        self.assertNotIn("GRINI", codes)  # never auto-mapped to GRINIV/GRFINI
        self.assertEqual(admin.req("/api/stations")[0], 200)
        self.assertEqual(Client("manager").req("/api/stations")[0], 200)
        self.assertEqual(Client("employee").req("/api/stations")[0], 403)
        for cl in (Client("manager"), Client("employee")):
            self.assertEqual(cl.req("/api/stations", {"code": "ZZTEST", "name": "Nope"})[0], 403)

        payload = {
            "layout": "hour_timeline", "year": 2031, "dates": [day], "warnings": [],
            "employees": [
                {"name": "ERVIN", "name_confidence": 0.97, "hours": 9.0,
                 "cells": [cell(day, "06:00", "23:00", station="TS / FCP", confidence=0.95, blocks=[
                     {"start": "06:00", "end": "10:00", "station": "TS", "raw": "TS", "confidence": 0.95, "unclear": False},
                     {"start": "18:00", "end": "23:00", "station": "FCP", "raw": "FCP", "confidence": 0.95, "unclear": False},
                 ])]},
                {"name": "CHARLES", "name_confidence": 0.97, "hours": 6.0,
                 "cells": [cell(day, "18:00", "23:00", station="GRINI", confidence=0.95, blocks=[
                     {"start": "18:00", "end": "23:00", "station": "GRINI", "raw": "GRINI", "confidence": 0.95, "unclear": False},
                 ])]},
            ],
        }
        set_reply(*gemini_reply(payload))
        raw = b"\x89PNG\r\n\x1a\n" + b"daily-crew-schedule-december-22-2031" * 6
        s, d = admin.req("/api/upload", upload_body("charles.png", raw))
        self.assertEqual(s, 200, d)
        rows = {r["name"]: r for r in d["rows"]}

        # CHARLES acceptance case: printed values are kept, the discrepancies are flagged.
        ch = rows["CHARLES"]
        self.assertEqual((ch["user_id"], ch["status"], ch["cells"][day], ch["printed_hours"]),
                         (ids["ai.charles"], "NEEDS REVIEW", "18:00-23:00", 6.0))
        det = ch["details"][day]
        self.assertEqual((det["station"], det["station_name"], det["calculated_hours"]), ("GRINI", "UNKNOWN STATION", 5.0))
        self.assertEqual([(b["start"], b["end"], b["station"], b["station_name"]) for b in det["blocks"]],
                         [("18:00", "23:00", "GRINI", "UNKNOWN STATION")])
        self.assertTrue(any("GRINI is not in the station guide (UNKNOWN STATION)" in i for i in ch["issues"]), ch["issues"])
        self.assertTrue(any("Declared hours (6) do not match calculated hours (5.0)" in i for i in ch["issues"]), ch["issues"])

        # Multiple station blocks stay separate; each has its own time, code and guide name.
        er = rows["ERVIN"]
        self.assertEqual((er["status"], er["issues"]), ("VERIFIED", []))
        edet = er["details"][day]
        self.assertEqual((edet["station"], edet["calculated_hours"]), ("TS / FCP", 9.0))
        self.assertEqual([(b["start"], b["end"], b["station"], b["station_name"]) for b in edet["blocks"]],
                         [("06:00", "10:00", "TS", "Table Service"),
                          ("18:00", "23:00", "FCP", "Front Counter Presenter")])

        # Nothing is published while CHARLES is unreviewed.
        s, blocked = admin.req("/api/publish", {"id": d["id"], "rows": d["rows"]})
        self.assertEqual(s, 400, blocked)
        self.assertIn("station guide", blocked["error"])
        self.assertEqual(admin.req(f"/api/shifts?user_id={ids['ai.charles']}&from={day}&to={day}")[1], [])

        # Manager confirms the row, then publish saves both employees and the blocks.
        ch["details"][day]["reviewed"] = True
        ch["details"][day]["blocks"][0]["reviewed"] = True
        s, pub = admin.req("/api/publish", {"id": d["id"], "rows": d["rows"]})
        self.assertEqual(s, 200, pub)
        self.assertEqual(pub, {"published": 2, "employees": 2, "added": 2, "updated": 0})
        cs = admin.req(f"/api/shifts?user_id={ids['ai.charles']}&from={day}&to={day}")[1][0]
        self.assertEqual((cs["start"], cs["end"], cs["station"], cs["off"]), ("18:00", "23:00", "GRINI", 0))
        self.assertEqual([(b["start"], b["end"], b["station"], b["station_name"]) for b in cs["blocks"]],
                         [("18:00", "23:00", "GRINI", "UNKNOWN STATION")])
        es = admin.req(f"/api/shifts?user_id={ids['ai.ervin']}&from={day}&to={day}")[1][0]
        self.assertEqual((es["start"], es["end"], es["station"]), ("06:00", "23:00", "TS / FCP"))
        self.assertEqual([(b["start"], b["end"], b["station"], b["station_name"]) for b in es["blocks"]],
                         [("06:00", "10:00", "TS", "Table Service"),
                          ("18:00", "23:00", "FCP", "Front Counter Presenter")])
        # The published draft detail carries the blocks as well.
        detail = admin.req("/api/draft", {"id": d["id"]})[1]
        self.assertIn("GRFINI", detail["stations"])
        saved_ervin = next(r for r in detail["rows"] if r["name"] == "ERVIN")
        self.assertEqual(len(saved_ervin["details"][day]["blocks"]), 2)

        # Station dictionary can be extended by the administrator without code changes.
        s, upd = admin.req("/api/stations", {"code": "ZZTEST", "name": "Test Station"})
        self.assertEqual(s, 200, upd)
        self.assertIn("ZZTEST", {x["code"] for x in upd["stations"]})
        payload2 = {"layout": "hour_timeline", "year": 2031, "dates": [day], "warnings": [], "employees": [
            {"name": "CHARLES", "name_confidence": 0.97, "hours": 8.0,
             "cells": [cell(day, "07:00", "15:00", station="ZZTEST", confidence=0.95)]},
        ]}
        set_reply(*gemini_reply(payload2))
        raw2 = b"\x89PNG\r\n\x1a\n" + b"station-dictionary-test-photo" * 6
        s, d2 = admin.req("/api/upload", upload_body("dict.png", raw2))
        self.assertEqual(s, 200, d2)
        rr = d2["rows"][0]
        self.assertEqual((rr["status"], rr["issues"]), ("VERIFIED", []))
        self.assertEqual(rr["details"][day]["station_name"], "Test Station")

        self.assertTrue(d2["auto_published"])

        # Cancel upload removes an unpublished draft and publishes nothing.
        set_reply(*gemini_reply({"layout": "date_columns", "year": 2031, "dates": [day], "warnings": [], "employees": [
            {"name": "NOBODY HERE", "name_confidence": 0.95,
             "cells": [cell(day, "07:00", "13:00", station="TS", confidence=0.95)]},
        ]}))
        raw3 = b"\x89PNG\r\n\x1a\n" + b"schedule-to-cancel-photo" * 6
        s, d3 = admin.req("/api/upload", upload_body("cancelled.png", raw3))
        self.assertEqual(s, 200, d3)
        self.assertFalse(d3["auto_published"])
        s, out = admin.req("/api/draft/cancel", {"id": d3["id"]})
        self.assertEqual(s, 200, out)
        self.assertEqual(admin.req("/api/draft", {"id": d3["id"]})[0], 404)
        s, out = admin.req("/api/draft/cancel", {"id": d["id"]})
        self.assertEqual(s, 400, out)  # a published schedule is not cancelled; use a revision
        for cl in (Client("manager"), Client("employee")):
            self.assertEqual(cl.req("/api/draft/cancel", {"id": 1})[0], 403)
