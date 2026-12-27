"""Shared request layer for server.py (local) and wsgi_app.py (PythonAnywhere).

Handles routing, static files, sessions, CSRF, rate limiting, error handling and secure headers.
"""
import hmac
import json
import os
import secrets
import time
import urllib.parse
from http.cookies import SimpleCookie

from . import accounts, auth, dashboard, db, notices, overtime, reader, reports, salary, scan, schedule, stations
from .http_util import Fail, Reply, need

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PUBLIC = os.path.join(BASE, "public")
VERSION = "1.0.0"

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
}
for _name in ("core", "employee", "scan", "work", "manager", "admin", "admin2", "boot"):
    STATIC[f"/js/{_name}.js"] = (f"js/{_name}.js", "text/javascript; charset=utf-8")

CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
HEADERS = [
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Cache-Control", "no-store"),
    ("Content-Security-Policy", CSP),
]

FAILS = {}  # in-process login rate limiting: (ip, username) -> [timestamps]
MAX_JSON = 8_000_000

MODULES = (dashboard, accounts, scan, schedule, overtime, salary, notices, reports, stations)


def api(c, method, path, query, body, user, sess, ip, token_header, out, secure, base_url=""):
    if path == "/api/health" and method == "GET":
        return {"ok": True, "app": "SHIFTWISE", "version": VERSION,
                "demo": db.setting(c, "demo", "0") == "1",
                "ocr": reader.key_status()["configured"]}

    # Public authentication routes: registration and password recovery (no session needed).
    result = auth.public(c, method, path, query, body, ip, base_url)
    if result is not None:
        return result

    if (method, path) == ("POST", "/api/login"):
        name = str(body.get("username", "")).strip()[:80]
        key = (ip, name.lower())
        now = time.time()
        recent = [t for t in FAILS.get(key, []) if t > now - 300]
        need(len(recent) < 5, 429, "Too many attempts. Wait 5 minutes.")
        u = c.execute("SELECT * FROM users WHERE username=?", (name,)).fetchone()
        if not (u and db.check_pw(str(body.get("password", "")), u["pw"])):
            FAILS[key] = recent + [now]
            if len(FAILS) > 5000:  # drop stale keys so the map cannot grow without bound
                for stale in [k for k, v in FAILS.items() if not v or v[-1] <= now - 300]:
                    FAILS.pop(stale, None)
            raise Fail(401, "Wrong username or password.")
        need(u["active"], 403, "This account is deactivated. Ask an administrator.")
        FAILS.pop(key, None)
        token = secrets.token_urlsafe(32)
        c.execute("DELETE FROM sessions WHERE expires < ?", (now,))
        c.execute("INSERT INTO sessions(token, user_id, csrf, expires) VALUES(?,?,?,?)",
                  (token, u["id"], secrets.token_urlsafe(32), now + 28800))
        out.append(("Set-Cookie", f"sid={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800"
                                  + ("; Secure" if secure else "")))
        db.log(c, u["id"], "Signed in")
        return {"ok": True, "role": u["role"]}

    need(user, 401, "Please sign in.")
    if method == "POST":
        need(hmac.compare_digest(str(sess["csrf"]).encode(), str(token_header).encode()),
             403, "Security check failed. Reload the page.")

    if path == "/api/me":
        unread = c.execute("SELECT COUNT(*) FROM notes WHERE user_id=? AND read=0", (user["id"],)).fetchone()[0]
        return {"id": user["id"], "name": user["name"], "username": user["username"],
                "email": user["email"] or "", "role": user["role"],
                "mustChange": user["must_change"], "csrf": sess["csrf"], "unread": unread,
                "employment": db.setting(c, f"employment_{user['id']}", "Full-Time"),
                "org": db.brand_name(c)}

    if (method, path) == ("POST", "/api/logout"):
        db.log(c, user["id"], "Signed out")
        c.execute("DELETE FROM sessions WHERE token=?", (sess["token"],))
        out.append(("Set-Cookie", "sid=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
                                  + ("; Secure" if secure else "")))
        return {"ok": True}

    if (method, path) == ("POST", "/api/password"):
        new = str(body.get("new", ""))
        need(db.check_pw(str(body.get("old", "")), user["pw"]), 400, "Current password is wrong.")
        need(len(new) >= 10 and new != str(body.get("old", "")), 400,
             "Use a different password of 10+ characters.")
        c.execute("UPDATE users SET pw=?, must_change=0 WHERE id=?", (db.hash_pw(new), user["id"]))
        c.execute("DELETE FROM sessions WHERE user_id=? AND token!=?", (user["id"], sess["token"]))
        db.log(c, user["id"], "Changed password")
        return {"ok": True}

    need(not user["must_change"], 403, "Change your password first.")
    need(user["active"], 403, "This account is deactivated.")

    for module in MODULES:
        result = module.route(c, method, path, query, body, user, need)
        if result is not None:
            return result
    raise Fail(404, "Not found.")


def handle(method, path, headers, raw, ip, secure=False):
    """Process one HTTP request. Returns (status, headers, bytes).

    Used by both server.py and wsgi_app.py so local and production behave the same.
    """
    out = []
    try:
        path, _, qs = path.partition("?")
        query = {k: v[-1] for k, v in urllib.parse.parse_qs(qs).items()}

        if method in ("GET", "HEAD") and path in STATIC:
            name, kind = STATIC[path]
            file_path = os.path.join(PUBLIC, name)
            try:
                with open(file_path, "rb") as f:
                    data = f.read()
            except OSError:
                raise Fail(404, "File not found.")
            return 200, HEADERS + [("Content-Type", kind)], (b"" if method == "HEAD" else data)

        need(path.startswith("/api/") and method in ("GET", "POST"), 404, "Not found.")
        need(len(raw) <= MAX_JSON, 413, "The request is too large. Files must be 5 MB or smaller.")
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = None
        need(isinstance(body, dict), 400, "Invalid request.")
        jar = SimpleCookie()
        try:
            jar.load(headers.get("cookie", ""))
        except Exception:
            pass
        sid = jar["sid"].value if "sid" in jar else ""
        base_url = auth.base_url_for(headers, secure)
        c = db.connect()
        try:
            with c:
                sess = c.execute("SELECT * FROM sessions WHERE token=? AND expires>?",
                                 (sid, time.time())).fetchone()
                user = sess and c.execute("SELECT * FROM users WHERE id=?", (sess["user_id"],)).fetchone()
                result = api(c, method, path, query, body, user, sess, ip,
                             headers.get("x-csrf-token", ""), out, secure, base_url)
        finally:
            c.close()

        if isinstance(result, Reply):
            return 200, HEADERS + [("Content-Type", result.content_type),
                                   ("Content-Disposition", result.disposition())] + out, result.data
        return 200, HEADERS + [("Content-Type", "application/json; charset=utf-8")] + out, json.dumps(result).encode()
    except Fail as e:
        result, status = {"error": e.msg}, e.code
        if e.extra:
            result.update(e.extra)
    except Exception as e:  # noqa: BLE001 - never leak internals to the client
        import traceback
        traceback.print_exc()
        print("error:", repr(e))
        result, status = {"error": "Something went wrong."}, 500
    return status, HEADERS + [("Content-Type", "application/json; charset=utf-8")] + out, json.dumps(result).encode()
