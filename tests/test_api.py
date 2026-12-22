import base64, io, zipfile, json, os, tempfile, unittest
os.environ["SHIFTWISE_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["SHIFTWISE_STORAGE"] = tempfile.mkdtemp()
from app import db, gateway
db.init(demo=True)
file = lambda t: {"data": base64.b64encode(t.encode()).decode()}

class Client:
    def __init__(self, user):
        self.h = {}
        _, headers, _ = gateway.handle("POST", "/api/login", {}, json.dumps({"username": user, "password": "Demo-pass-2026"}).encode(), "t")
        self.h["cookie"] = dict(headers)["Set-Cookie"].split(";")[0]
        self.h["x-csrf-token"] = self.req("/api/me")[1]["csrf"]
    def req(self, path, body=None):
        s, _, out = gateway.handle("GET" if body is None else "POST", path, self.h, b"" if body is None else json.dumps(body).encode(), "t")
        return s, json.loads(out)

class Flow(unittest.TestCase):
    def test_flow(self):
        a, e = Client("admin"), Client("employee")
        self.assertEqual(a.req("/api/employees")[0], 403)  # must change password
        for c in (a, e):
            self.assertEqual(c.req("/api/password", {"old": "Demo-pass-2026", "new": "New-pass-2026!"})[0], 200)
        self.assertEqual(e.req("/api/employees")[0], 403)
        s, d = a.req("/api/upload", file("Name,2026-12-21,2026-12-22\nana  demo,09:00-17:00,OFF\nUnknown,8am,10:00\n"))
        self.assertEqual((s, d["rows"][1]["user_id"]), (200, None))
        self.assertEqual(a.req("/api/publish", {"id": d["id"], "rows": d["rows"]})[0], 400)
        ben = [p for p in a.req("/api/employees")[1] if p["username"] == "employee2"][0]["id"]
        d["rows"][1]["user_id"] = ben
        d["rows"][1]["cells"]["2026-12-21"] = "08:00"
        self.assertEqual(a.req("/api/publish", {"id": d["id"], "rows": d["rows"]})[0], 200)
        self.assertEqual([(x["start"], x["off"]) for x in e.req("/api/shifts")[1]], [("09:00", 0), (None, 1)])
        d2 = a.req("/api/upload", file("Name,2026-12-21\nAna Demo,10:00-18:00\n"))[1]
        a.req("/api/publish", {"id": d2["id"], "rows": d2["rows"]})
        self.assertEqual(e.req("/api/shifts")[1][0]["revision"], 2)
        e.h["x-csrf-token"] = "bad"
        self.assertEqual(e.req("/api/logout", {})[0], 403)

class Overtime(unittest.TestCase):
    def test_overtime_and_salary(self):
        c = db.connect()
        with c:
            c.execute("UPDATE users SET must_change=0, pw=?", (db.hash_pw("Demo-pass-2026"),))
            uid = c.execute("SELECT id FROM users WHERE username='employee'").fetchone()[0]
            c.execute("INSERT OR REPLACE INTO shifts(user_id,day,start,\"end\",off) VALUES(?,'2027-02-16','09:00','17:00',0)", (uid,))
        c.close()
        e, m = Client("employee"), Client("manager")
        ask = {"day": "2027-02-16", "end": "19:00", "reason": "Rush"}
        self.assertEqual(e.req("/api/overtime", ask)[0], 200)
        self.assertEqual(e.req("/api/overtime", ask)[0], 409)
        oid = m.req("/api/overtime")[1][0]["id"]
        self.assertEqual(e.req("/api/decide", {"id": oid, "approve": True})[0], 403)
        sig = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUg=="
        self.assertEqual(m.req("/api/decide", {"id": oid, "approve": True, "password": "Demo-pass-2026", "signature": sig})[0], 200)
        pay = e.req("/api/salary", {"month": "2027-02", "half": 2})[1]
        self.assertEqual((pay["total"], pay["unpriced"]), ("755.00", 2.0))
        self.assertIn("approved", e.req("/api/notes")[1][0]["text"])

class Reader(unittest.TestCase):
    def test_xlsx_and_missing_key(self):
        from app import reader
        cell = lambda r, v: f'<c r="{r}" t="inlineStr"><is><t>{v}</t></is></c>'
        sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row>' + cell("A1", "Name")
                 + '<c r="B1"><v>46377</v></c></row><row>' + cell("A2", "Ana Demo") + '<c r="B2"><v>0.375</v></c></row></sheetData></worksheet>')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("xl/worksheets/sheet1.xml", sheet)
        self.assertEqual(reader.read(buf.getvalue())[0].split(), ["Name,2026-12-21", "Ana", "Demo,09:00"])
        os.environ.pop("ANTHROPIC_API_KEY", None)
        with self.assertRaisesRegex(ValueError, "not set up"):
            reader.read(b"%PDF-1.7")
