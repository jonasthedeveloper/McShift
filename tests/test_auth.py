"""Tests for Create Account (registration) and Forgot Password (password reset).

Covers server-side validation, role safety, SQL-injection attempts, rate limits,
hashed single-use reset tokens, expiry, email delivery over SMTP, generic
recovery responses, old-password invalidation, and migration of existing databases.
"""
import email
import email.policy
import hashlib
import json
import os
import re
import socket
import socketserver
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.parse

os.environ.setdefault("SHIFTWISE_DB", os.path.join(tempfile.mkdtemp(), "auth.db"))
os.environ.setdefault("SHIFTWISE_STORAGE", tempfile.mkdtemp())

from app import auth, db, gateway

DEMO_PW = "Demo-pass-2026"
GOOD_PW = "Rita-Strong-2026"
MAIL_KEYS = ("SMTP_HOST", "SMTP_PORT", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM",
             "SMTP_TLS", "SMTP_SSL", "APP_BASE_URL", "SHIFTWISE_DEV_MAIL")
_counter = [0]


def next_ip():
    _counter[0] += 1
    return "198.51.%d.%d" % (_counter[0] // 200, _counter[0] % 200 + 1)


def tag():
    _counter[0] += 1
    return "%dx%d" % (_counter[0], int(time.time() * 1000) % 100000)


def exec_db(sql, args=()):
    c = db.connect()
    with c:
        cur = c.execute(sql, args)
        rows = [dict(r) for r in cur.fetchall()]
        last = cur.lastrowid
    c.close()
    return rows, last


def raw(method, path, body=None, ip=None, headers=None):
    data = b"" if body is None else json.dumps(body).encode()
    s, h, out = gateway.handle(method, path, headers or {}, data, ip or next_ip())
    try:
        parsed = json.loads(out)
    except ValueError:
        parsed = out
    return s, parsed, h


def login(username, password, ip=None):
    s, h, out = gateway.handle("POST", "/api/login", {},
                               json.dumps({"username": username, "password": password}).encode(),
                               ip or next_ip())
    return s, json.loads(out), h


def register_user(password=GOOD_PW, ip=None, **extra):
    t = tag()
    payload = {"name": "Rita Reyes", "username": "rita." + t, "email": "rita." + t + "@example.com",
               "password": password, "confirm": password}
    payload.update(extra)
    s, body, _ = raw("POST", "/api/register", payload, ip=ip)
    return s, body, payload


def api(cookie, csrf, method, path, body=None):
    hdrs = {"cookie": cookie, "x-csrf-token": csrf}
    s, _, out = gateway.handle(method, path, hdrs,
                               b"" if body is None else json.dumps(body).encode(), next_ip())
    return s, json.loads(out)


def reset_token(email_address):
    s, body, _ = raw("POST", "/api/forgot", {"email": email_address})
    assert s == 200, body
    return body["devResetUrl"].split("token=", 1)[1]


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init(demo=True)
        c = db.connect()
        with c:
            for username, name, _role in db.DEMO_USERS:
                email_address = db.DEMO_EMAILS.get(username)
                c.execute(
                    "UPDATE users SET name=?, pw=?, must_change=0, active=1, "
                    "email=CASE WHEN email IS NULL OR email='' THEN ? ELSE email END WHERE username=?",
                    (name, db.hash_pw(DEMO_PW), email_address, username))
            db.set_setting(c, "demo", "1")
        c.close()


class EnvMixin:
    def clean_mail_env(self):
        self._saved_env = {k: os.environ.get(k) for k in MAIL_KEYS}
        for k in MAIL_KEYS:
            os.environ.pop(k, None)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        for k, v in self._saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class TestRegistration(Base):
    def test_valid_registration_login_and_database(self):
        s, body, data = register_user()
        self.assertEqual(s, 200, body)
        self.assertTrue(body["ok"])
        self.assertEqual((body["role"], body["username"]), ("employee", data["username"]))
        self.assertNotIn("pw", body)
        self.assertNotIn("password", body)
        self.assertNotIn(GOOD_PW, json.dumps(body))

        rows, _ = exec_db("SELECT * FROM users WHERE id=?", (body["id"],))
        row = rows[0]
        self.assertEqual((row["username"], row["email"], row["role"], row["active"], row["must_change"]),
                         (data["username"], data["email"], "employee", 1, 0))
        self.assertNotEqual(row["pw"], GOOD_PW)
        self.assertNotIn(GOOD_PW, row["pw"])
        self.assertTrue(db.check_pw(GOOD_PW, row["pw"]))
        self.assertEqual(len(row["pw"].split("$")), 2)

        # Duplicate username (case-insensitive) and duplicate email (case-insensitive) are rejected.
        s, b, _ = raw("POST", "/api/register", {
            "name": "Other Person", "username": data["username"].upper(),
            "email": "other." + data["email"], "password": GOOD_PW, "confirm": GOOD_PW})
        self.assertEqual(s, 409, b)
        s, b, _ = raw("POST", "/api/register", {
            "name": "Other Person", "username": "other." + data["username"],
            "email": data["email"].upper(), "password": GOOD_PW, "confirm": GOOD_PW})
        self.assertEqual(s, 409, b)
        rows, _ = exec_db("SELECT COUNT(*) AS n FROM users WHERE email=? OR username=?", (data["email"], data["username"]))
        self.assertEqual(rows[0]["n"], 1)

        # The new account can sign in and is a normal employee with no privileged access.
        s, lb, lh = login(data["username"], GOOD_PW)
        self.assertEqual((s, lb.get("role")), (200, "employee"), lb)
        cookie = dict(lh)["Set-Cookie"].split(";")[0]
        s, me = api(cookie, "", "GET", "/api/me")
        self.assertEqual(s, 200)
        self.assertEqual((me["username"], me["role"], me["mustChange"], me["email"]),
                         (data["username"], "employee", 0, data["email"]))
        csrf = me["csrf"]
        self.assertNotIn("pw", me)
        for method, path, payload, expected in (
            ("GET", "/api/notes", None, 200),
            ("GET", "/api/dashboard", None, 200),
            ("GET", "/api/shifts", None, 200),
            ("GET", "/api/overtime", None, 200),
            ("GET", "/api/employees", None, 403),
            ("GET", "/api/logs", None, 403),
            ("GET", "/api/salary/monitor", None, 403),
            ("POST", "/api/upload", {}, 403),
            ("POST", "/api/employees", {"username": "x.y.z", "name": "X Y", "password": GOOD_PW, "role": "admin"}, 403),
        ):
            self.assertEqual(api(cookie, csrf, method, path, payload)[0], expected, path)

        # Registration is logged, without any password.
        logs, _ = exec_db("SELECT action, details FROM logs WHERE user_id=? ORDER BY id", (body["id"],))
        self.assertTrue(any(l["action"] == "Registered account" for l in logs))
        self.assertFalse(any(GOOD_PW in (l["details"] or "") for l in logs))

    def test_registration_validation_and_role_safety(self):
        before = exec_db("SELECT COUNT(*) AS n FROM users")[0][0]["n"]

        def base(**kw):
            t = tag()
            payload = {"name": "Rita Reyes", "username": "rita." + t, "email": "rita." + t + "@example.com",
                       "password": GOOD_PW, "confirm": GOOD_PW}
            payload.update(kw)
            return payload

        bad_cases = [
            ("empty required", {"name": "", "username": "", "email": "", "password": "", "confirm": ""}),
            ("blank name", {"name": "   "}),
            ("short name", {"name": "R"}),
            ("bad name chars", {"name": "<script>alert(1)</script>"}),
            ("name sql", {"name": "Robert'); DROP TABLE users;--"}),
            ("short username", {"username": "ab"}),
            ("bad username", {"username": "bad user!"}),
            ("username injection", {"username": "' OR 1=1 --"}),
            ("missing email", {"email": ""}),
            ("invalid email", {"email": "not-an-email"}),
            ("email no tld", {"email": "rita@example"}),
            ("email one letter tld", {"email": "rita@example.c"}),
            ("email spaces", {"email": "rita reyes@example.com"}),
            ("email double dots", {"email": "rita..reyes@example.com"}),
            ("email header injection", {"email": "rita@example.com\r\nBcc: victim@example.com"}),
            ("different passwords", {"confirm": GOOD_PW + "x"}),
            ("empty confirm", {"confirm": ""}),
            ("weak short", {"password": "Ab1short", "confirm": "Ab1short"}),
            ("weak no uppercase", {"password": "alllowercase1", "confirm": "alllowercase1"}),
            ("weak no lowercase", {"password": "ALLUPPERCASE1", "confirm": "ALLUPPERCASE1"}),
            ("weak no digit", {"password": "NoDigitsHere!", "confirm": "NoDigitsHere!"}),
            ("common password", {"password": "Password123", "confirm": "Password123"}),
            ("password equals username", {"username": "Abcdefghij1", "password": "Abcdefghij1", "confirm": "Abcdefghij1"}),
        ]
        for label, override in bad_cases:
            s, b, _ = raw("POST", "/api/register", base(**override))
            self.assertEqual(s, 400, "%s -> %s %s" % (label, s, b))
            self.assertIn("error", b, label)
            self.assertNotIn("Traceback", json.dumps(b))

        # Nobody can choose a privileged role during public registration.
        for role in ("admin", "manager", "superadmin", ["admin"], None):
            s, b, _ = raw("POST", "/api/register", base(role=role))
            self.assertEqual(s, 400, "%r -> %s %s" % (role, s, b))

        # Malformed JSON bodies are rejected safely.
        for raw_body in (b"{not json", b"[]"):
            s, _, _ = gateway.handle("POST", "/api/register", {}, raw_body, next_ip())
            self.assertEqual(s, 400)

        # SQL injection in sign-in cannot bypass authentication.
        self.assertEqual(login("' OR '1'='1", "whatever")[0], 401)
        self.assertEqual(login("admin' --", DEMO_PW)[0], 401)
        self.assertEqual(exec_db("SELECT COUNT(*) AS n FROM users")[0][0]["n"], before)

        # Explicit default role is accepted and stored as employee.
        s, body, _ = register_user(role="employee")
        self.assertEqual((s, body["role"]), (200, "employee"))
        rows, _ = exec_db("SELECT role FROM users WHERE id=?", (body["id"],))
        self.assertEqual(rows[0]["role"], "employee")

    def test_admin_can_assign_and_change_email_for_recovery(self):
        s, h, out = gateway.handle("POST", "/api/login", {},
                                   json.dumps({"username": "admin", "password": DEMO_PW}).encode(), next_ip())
        self.assertEqual(s, 200, out)
        cookie = dict(h)["Set-Cookie"].split(";")[0]
        s, me = api(cookie, "", "GET", "/api/me")
        csrf = me["csrf"]
        t = tag()
        email_address = "staff." + t + "@example.com"
        s, made = api(cookie, csrf, "POST", "/api/employees", {
            "username": "staff." + t, "name": "Staff Member", "password": "Temp-pass-2026",
            "role": "employee", "email": email_address.upper()})
        self.assertEqual(s, 200, made)
        rows, _ = exec_db("SELECT email FROM users WHERE id=?", (made["id"],))
        self.assertEqual(rows[0]["email"], email_address)
        people = api(cookie, csrf, "GET", "/api/employees")[1]
        row = next(p for p in people if p["id"] == made["id"])
        self.assertEqual((row["email"], "pw" in row), (email_address, False))

        s, b = api(cookie, csrf, "POST", "/api/employees", {
            "username": "staff.bad" + t, "name": "Bad Email", "password": "Temp-pass-2026",
            "role": "employee", "email": "not-an-email"})
        self.assertEqual(s, 400, b)
        s, b = api(cookie, csrf, "POST", "/api/employees", {
            "username": "staff.dup" + t, "name": "Dup Email", "password": "Temp-pass-2026",
            "role": "employee", "email": email_address})
        self.assertEqual(s, 409, b)
        s, b, _ = register_user(email=email_address)
        self.assertEqual(s, 409, b)

        second = "second." + t + "@example.com"
        self.assertEqual(api(cookie, csrf, "POST", "/api/employees/update",
                             {"id": made["id"], "email": second})[0], 200)
        rows, _ = exec_db("SELECT email FROM users WHERE id=?", (made["id"],))
        self.assertEqual(rows[0]["email"], second)
        self.assertEqual(api(cookie, csrf, "POST", "/api/employees/update",
                             {"id": made["id"], "email": "bad"})[0], 400)
        self.assertEqual(api(cookie, csrf, "POST", "/api/employees/update",
                             {"id": made["id"], "email": db.DEMO_EMAILS["admin"]})[0], 409)
        self.assertEqual(api(cookie, csrf, "POST", "/api/employees/update",
                             {"id": made["id"], "email": ""})[0], 200)
        rows, _ = exec_db("SELECT email FROM users WHERE id=?", (made["id"],))
        self.assertIsNone(rows[0]["email"])
        self.assertEqual(api(cookie, csrf, "POST", "/api/employees/update",
                             {"id": made["id"], "email": second})[0], 200)
        token = reset_token(second)
        self.assertEqual(raw("GET", "/api/reset/check?token=" + urllib.parse.quote(token))[1], {"valid": True})

    def test_registration_rate_limit(self):
        ip = next_ip()
        empty = {"name": "", "username": "", "email": "", "password": "", "confirm": ""}
        for i in range(auth.LIMITS["register"][0]):
            s, b, _ = raw("POST", "/api/register", empty, ip=ip)
            self.assertEqual(s, 400, (i, b))
        s, b, _ = raw("POST", "/api/register", empty, ip=ip)
        self.assertEqual(s, 429, b)
        s, b, _ = register_user(ip=ip)
        self.assertEqual(s, 429, b)
        s, b, _ = register_user()
        self.assertEqual(s, 200, b)


class TestPasswordReset(Base, EnvMixin):
    def setUp(self):
        self.clean_mail_env()
        c = db.connect()
        with c:
            db.set_setting(c, "demo", "1")
        c.close()

    def test_generic_response_hashed_token_and_demo_link(self):
        total_before = exec_db("SELECT COUNT(*) AS n FROM password_resets")[0][0]["n"]
        unknown = "nobody." + tag() + "@example.com"
        s1, b1, _ = raw("POST", "/api/forgot", {"email": unknown})
        self.assertEqual(s1, 200, b1)
        self.assertEqual(b1["message"], auth.NEUTRAL)
        self.assertNotIn("devResetUrl", b1)
        self.assertEqual(exec_db("SELECT COUNT(*) AS n FROM password_resets")[0][0]["n"], total_before)

        s, body, data = register_user()
        self.assertEqual(s, 200, body)
        s2, b2, _ = raw("POST", "/api/forgot", {"email": data["email"].upper()})
        self.assertEqual(s2, 200, b2)
        self.assertEqual(b2["message"], auth.NEUTRAL)
        self.assertIn("devResetUrl", b2)
        self.assertIn("Development only", b2["devNote"])
        self.assertNotIn("token_hash", json.dumps(b2))
        self.assertNotIn(GOOD_PW, json.dumps(b2))
        url = b2["devResetUrl"]
        self.assertTrue(url.startswith("http://127.0.0.1:8000/#/reset?token="), url)
        token = url.split("token=", 1)[1]

        rows, _ = exec_db("SELECT * FROM password_resets WHERE user_id=? ORDER BY id", (body["id"],))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertNotEqual(row["token_hash"], token)
        self.assertEqual(row["token_hash"], hashlib.sha256(token.encode()).hexdigest())
        self.assertIsNone(row["used_at"])
        self.assertTrue(row["created_at"])
        self.assertAlmostEqual(row["expires_at"], time.time() + auth.RESET_TTL, delta=15)

        # Outside demo/dev mode the response is identical whether or not the email exists.
        c = db.connect()
        with c:
            db.set_setting(c, "demo", "0")
        c.close()
        try:
            s3, b3, _ = raw("POST", "/api/forgot", {"email": unknown})
            s4, b4, _ = raw("POST", "/api/forgot", {"email": data["email"]})
            self.assertEqual((s3, s4), (200, 200))
            self.assertEqual(b3, b4)
            self.assertEqual(set(b3.keys()), {"ok", "message"})
            self.assertNotIn("devResetUrl", b4)
        finally:
            c = db.connect()
            with c:
                db.set_setting(c, "demo", "1")
            c.close()

        # Invalid email addresses are rejected before lookup.
        for bad in ("", "   ", "not-an-email", "a@b", "rita@example.c", "a b@example.com",
                    "rita@example.com\r\nBcc: x@example.com"):
            s, b, _ = raw("POST", "/api/forgot", {"email": bad})
            self.assertEqual(s, 400, (bad, b))
        s, b, _ = raw("POST", "/api/forgot", {})
        self.assertEqual(s, 400, b)

    def test_previous_tokens_replaced_and_invalid_tokens_rejected(self):
        s, body, data = register_user()
        t1 = reset_token(data["email"])
        t2 = reset_token(data["email"])
        self.assertNotEqual(t1, t2)

        self.assertEqual(raw("GET", "/api/reset/check?token=" + urllib.parse.quote(t1))[1], {"valid": False})
        self.assertEqual(raw("GET", "/api/reset/check?token=" + urllib.parse.quote(t2))[1], {"valid": True})
        rows, _ = exec_db("SELECT COUNT(*) AS n FROM password_resets WHERE user_id=? AND used_at IS NULL", (body["id"],))
        self.assertEqual(rows[0]["n"], 1)

        modified = t2[:-1] + ("A" if t2[-1] != "A" else "B")
        for bad in ("", modified, "x" * 43, "' OR 1=1 --", t2 + "x"):
            s, b, _ = raw("GET", "/api/reset/check?token=" + urllib.parse.quote(bad))
            self.assertEqual((s, b), (200, {"valid": False}), bad)
        self.assertEqual(raw("GET", "/api/reset/check")[1], {"valid": False})
        for bad in ("", modified, "wrong", "' OR 1=1 --"):
            s, b, _ = raw("POST", "/api/reset", {"token": bad, "password": "New-Strong-2027", "confirm": "New-Strong-2027"})
            self.assertEqual(s, 400, bad)
            self.assertEqual(b["error"], "This reset link is invalid or has expired. Request a new one.")

        # Public routes reject the wrong HTTP method.
        self.assertEqual(raw("GET", "/api/register")[0], 405)
        self.assertEqual(raw("POST", "/api/reset/check", {})[0], 405)
        self.assertEqual(raw("GET", "/api/forgot")[0], 405)

    def test_full_reset_flow_single_use_and_old_password(self):
        s, body, data = register_user()
        username = data["username"]
        s, lb, lh = login(username, GOOD_PW)
        self.assertEqual(s, 200, lb)
        cookie = dict(lh)["Set-Cookie"].split(";")[0]

        token = reset_token(data["email"])
        check_url = "/api/reset/check?token=" + urllib.parse.quote(token)
        self.assertEqual(raw("GET", check_url)[1], {"valid": True})

        # Failed attempts do not consume the token or change the password.
        for payload in (
            {"token": token, "password": "short1A", "confirm": "short1A"},
            {"token": token, "password": "New-Strong-2027", "confirm": "Different-Strong-2027"},
            {"token": token, "password": GOOD_PW, "confirm": GOOD_PW},
            {"token": token, "password": "weakpassword", "confirm": "weakpassword"},
        ):
            s, b, _ = raw("POST", "/api/reset", payload)
            self.assertEqual(s, 400, (payload, b))
        self.assertEqual(raw("GET", check_url)[1], {"valid": True})

        new_pw = "New-Strong-2027"
        s, b, _ = raw("POST", "/api/reset", {"token": token, "password": new_pw, "confirm": new_pw})
        self.assertEqual(s, 200, b)
        self.assertEqual(b["username"], username)
        self.assertIn("reset", b["message"].lower())
        self.assertNotIn(new_pw, json.dumps(b))

        rows, _ = exec_db("SELECT used_at FROM password_resets WHERE user_id=? ORDER BY id DESC LIMIT 1", (body["id"],))
        self.assertTrue(rows[0]["used_at"])
        self.assertEqual(raw("GET", check_url)[1], {"valid": False})

        # Existing sessions end, the old password fails and the new password works.
        s, _, _ = gateway.handle("GET", "/api/me", {"cookie": cookie}, b"", next_ip())
        self.assertEqual(s, 401)
        self.assertEqual(login(username, GOOD_PW)[0], 401)
        s, lb, _ = login(username, new_pw)
        self.assertEqual((s, lb["role"]), (200, "employee"))

        # The same link cannot be used again.
        s, b, _ = raw("POST", "/api/reset", {"token": token, "password": "Third-Strong-2028", "confirm": "Third-Strong-2028"})
        self.assertEqual(s, 400, b)
        self.assertEqual(login(username, new_pw)[0], 200)
        self.assertEqual(login(username, "Third-Strong-2028")[0], 401)

        # A newer request replaces older active links; using one link retires the rest.
        ta = reset_token(data["email"])
        tb = reset_token(data["email"])
        s, b, _ = raw("POST", "/api/reset", {"token": tb, "password": "Third-Strong-2028", "confirm": "Third-Strong-2028"})
        self.assertEqual(s, 200, b)
        s, b, _ = raw("POST", "/api/reset", {"token": ta, "password": "Fourth-Strong-2029", "confirm": "Fourth-Strong-2029"})
        self.assertEqual(s, 400, b)
        self.assertEqual(login(username, "Third-Strong-2028")[0], 200)

    def test_expired_and_deactivated_account_tokens(self):
        s, body, data = register_user()
        token = reset_token(data["email"])
        check_url = "/api/reset/check?token=" + urllib.parse.quote(token)
        exec_db("UPDATE password_resets SET expires_at=? WHERE user_id=?", (time.time() - 5, body["id"]))
        self.assertEqual(raw("GET", check_url)[1], {"valid": False})
        s, b, _ = raw("POST", "/api/reset", {"token": token, "password": "New-Strong-2027", "confirm": "New-Strong-2027"})
        self.assertEqual(s, 400, b)
        self.assertEqual(login(data["username"], "New-Strong-2027")[0], 401)
        self.assertEqual(login(data["username"], GOOD_PW)[0], 200)

        # A deactivated account cannot use a reset link.
        s, body2, data2 = register_user()
        token2 = reset_token(data2["email"])
        exec_db("UPDATE users SET active=0 WHERE id=?", (body2["id"],))
        s, b, _ = raw("POST", "/api/reset", {"token": token2, "password": "New-Strong-2027", "confirm": "New-Strong-2027"})
        self.assertEqual(s, 403, b)
        self.assertEqual(login(data2["username"], GOOD_PW)[0], 403)
        self.assertEqual(login(data2["username"], "New-Strong-2027")[0], 401)
        exec_db("UPDATE users SET active=1 WHERE id=?", (body2["id"],))

    def test_recovery_and_reset_rate_limits(self):
        s, body, data = register_user()
        ip = next_ip()
        for i in range(auth.LIMITS["forgot"][0]):
            s, r, _ = raw("POST", "/api/forgot", {"email": data["email"]}, ip=ip)
            self.assertEqual(s, 200, (i, r))
        s, r, _ = raw("POST", "/api/forgot", {"email": data["email"]}, ip=ip)
        self.assertEqual(s, 429, r)
        s, r, _ = raw("POST", "/api/forgot", {"email": "other." + tag() + "@example.com"}, ip=ip)
        self.assertEqual(s, 429, r)
        s, r, _ = raw("POST", "/api/forgot", {"email": data["email"]})
        self.assertEqual(s, 200, r)

        ip2 = next_ip()
        for i in range(auth.LIMITS["reset"][0]):
            s, r, _ = raw("POST", "/api/reset",
                          {"token": "bad-token-%d" % i, "password": "New-Strong-2027", "confirm": "New-Strong-2027"}, ip=ip2)
            self.assertEqual(s, 400, (i, r))
        s, r, _ = raw("POST", "/api/reset",
                      {"token": "bad-token-final", "password": "New-Strong-2027", "confirm": "New-Strong-2027"}, ip=ip2)
        self.assertEqual(s, 429, r)

    def test_smtp_delivery_and_link_from_email(self):
        srv = _SMTPServer(("127.0.0.1", 0), _SMTPHandler)
        srv.messages = []
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            os.environ.update({
                "SMTP_HOST": "127.0.0.1", "SMTP_PORT": str(srv.server_address[1]),
                "SMTP_FROM": "no-reply@shiftwise.test", "SMTP_TLS": "0",
                "APP_BASE_URL": "https://shiftwise.example.com",
            })
            s, body, data = register_user()
            s, r, _ = raw("POST", "/api/forgot", {"email": data["email"]},
                          headers={"origin": "https://evil.example", "host": "evil.example"})
            self.assertEqual(s, 200, r)
            self.assertEqual(r, {"ok": True, "message": auth.NEUTRAL})
            for _ in range(100):
                if srv.messages:
                    break
                time.sleep(0.05)
            self.assertEqual(len(srv.messages), 1)
            msg = email.message_from_string(srv.messages[0], policy=email.policy.default)
            self.assertEqual(msg["To"], data["email"])
            self.assertIn("McShift", str(msg["From"]))
            self.assertIn("no-reply@shiftwise.test", str(msg["From"]))
            self.assertIn("MCSHIFT", str(msg["Subject"]).upper())
            text_body = msg.get_body(preferencelist=("plain",)).get_content()
            html_body = msg.get_body(preferencelist=("html",)).get_content()
            link = "https://shiftwise.example.com/#/reset?token="
            self.assertIn("McShift", text_body)
            self.assertIn(link, text_body)
            self.assertNotIn("127.0.0.1", text_body)
            self.assertIn("30 minutes", text_body)
            self.assertIn("ignore", text_body.lower())
            self.assertIn("McShift", html_body)
            self.assertIn("#/reset?token=", html_body)
            token = re.search(r"https://shiftwise\.example\.com/#/reset\?token=([A-Za-z0-9_\-]+)", text_body).group(1)
            self.assertEqual(exec_db("SELECT COUNT(*) AS n FROM password_resets WHERE user_id=? AND used_at IS NULL",
                                     (body["id"],))[0][0]["n"], 1)
            s, b, _ = raw("POST", "/api/reset", {"token": token, "password": "Mailed-Strong-2027", "confirm": "Mailed-Strong-2027"})
            self.assertEqual(s, 200, b)
            self.assertEqual(login(data["username"], "Mailed-Strong-2027")[0], 200)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_smtp_failure_keeps_generic_response(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        closed_port = sock.getsockname()[1]
        sock.close()
        os.environ.update({
            "SMTP_HOST": "127.0.0.1", "SMTP_PORT": str(closed_port),
            "SMTP_FROM": "no-reply@shiftwise.test", "SMTP_TLS": "0",
            "APP_BASE_URL": "https://shiftwise.example.com",
        })
        s, body, data = register_user()
        started = time.time()
        s, r, _ = raw("POST", "/api/forgot", {"email": data["email"]})
        self.assertEqual((s, r), (200, {"ok": True, "message": auth.NEUTRAL}))
        self.assertLess(time.time() - started, 10)
        self.assertNotIn("devResetUrl", r)
        rows, _ = exec_db("SELECT token_hash FROM password_resets WHERE user_id=?", (body["id"],))
        self.assertEqual(len(rows), 1)


class _SMTPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class _SMTPHandler(socketserver.StreamRequestHandler):
    """Minimal plain SMTP receiver for tests (no TLS, no auth)."""

    def handle(self):
        self.wfile.write(b"220 localhost ESMTP\r\n")
        data_mode = False
        lines = []
        while True:
            raw_line = self.rfile.readline()
            if not raw_line:
                break
            text = raw_line.decode("utf-8", "replace").rstrip("\r\n")
            if data_mode:
                if text == ".":
                    self.server.messages.append("\n".join(lines))
                    lines = []
                    data_mode = False
                    self.wfile.write(b"250 OK\r\n")
                else:
                    lines.append(text[1:] if text.startswith("..") else text)
                continue
            cmd = text.split(" ", 1)[0].upper()
            if cmd in ("EHLO", "HELO"):
                self.wfile.write(b"250-localhost\r\n250 OK\r\n")
            elif cmd == "DATA":
                data_mode = True
                self.wfile.write(b"354 End data with <CR><LF>.<CR><LF>\r\n")
            elif cmd == "QUIT":
                self.wfile.write(b"221 Bye\r\n")
                break
            else:
                self.wfile.write(b"250 OK\r\n")


class TestBaseUrl(unittest.TestCase):
    def test_base_url_from_config_or_request(self):
        saved = os.environ.pop("APP_BASE_URL", None)
        try:
            # Host wins: a forged Origin header must not change reset links.
            self.assertEqual(auth.base_url_for({"origin": "https://evil.example", "host": "shiftwise.example.com"}),
                             "http://shiftwise.example.com")
            self.assertEqual(auth.base_url_for({"host": "shiftwise.example.com", "x-forwarded-proto": "https"}),
                             "https://shiftwise.example.com")
            self.assertEqual(auth.base_url_for({"host": "127.0.0.1:8000"}), "http://127.0.0.1:8000")
            self.assertEqual(auth.base_url_for({}, secure=True), "https://localhost")
            self.assertEqual(auth.base_url_for({"host": "evil.com/path"}), "http://127.0.0.1:8000")
            self.assertEqual(auth.base_url_for({"origin": "https://evil.com/path"}), "http://127.0.0.1:8000")
            os.environ["APP_BASE_URL"] = "https://shiftwise.example.com/"
            self.assertEqual(auth.base_url_for({"host": "evil.example"}), "https://shiftwise.example.com")
        finally:
            os.environ.pop("APP_BASE_URL", None)
            if saved is not None:
                os.environ["APP_BASE_URL"] = saved


class TestMigration(unittest.TestCase):
    def test_existing_database_is_migrated_without_data_loss(self):
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        c = sqlite3.connect(path)
        c.executescript("""
            CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL COLLATE NOCASE,
              name TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN('admin','manager','employee')),
              pw TEXT NOT NULL, must_change INTEGER NOT NULL DEFAULT 1);
            INSERT INTO users(username,name,role,pw,must_change) VALUES('old.user','Old User','employee','salt$hash',0);
        """)
        c.commit()
        c.close()
        saved = db.PATH
        db.PATH = path
        try:
            db.init(demo=False)
            c = db.connect()
            cols = {r[1] for r in c.execute("PRAGMA table_info(users)")}
            self.assertIn("email", cols)
            row = c.execute("SELECT username, name, email FROM users WHERE username='old.user'").fetchone()
            self.assertEqual((row["username"], row["name"], row["email"]), ("old.user", "Old User", None))
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("password_resets", tables)
            indexes = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            self.assertIn("idx_users_email", indexes)
            c.execute("UPDATE users SET email='old@example.com' WHERE username='old.user'")
            c.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("INSERT INTO users(username,name,role,pw,must_change,email) "
                          "VALUES('two','Two','employee','a$b',0,'OLD@example.com')")
            c.rollback()
            c.close()
            db.init(demo=False)  # idempotent second start
            rows, _ = exec_db("SELECT COUNT(*) AS n FROM users WHERE username='old.user' AND email='old@example.com'")
            self.assertEqual(rows[0]["n"], 1)
        finally:
            db.PATH = saved


if __name__ == "__main__":
    unittest.main()
