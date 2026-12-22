"""Public authentication: self-registration and password recovery.

Routes handled here do not need a session:
  POST /api/register      create a default-role (employee) account
  POST /api/forgot        request a password reset email
  GET  /api/reset/check   check a reset token's status
  POST /api/reset         set a new password with a valid reset token

All validation is done on the server. Reset tokens are random, stored only as
SHA-256 hashes, expire after RESET_MINUTES and can be used once.
"""
import hashlib
import os
import re
import secrets
import sqlite3
import time

from . import db, mailer
from .http_util import Fail, need

USERNAME = re.compile(r"^[A-Za-z0-9._-]{3,32}$")
NAME = re.compile(r"^[A-Za-z\u00C0-\u024F.' -]+$")
EMAIL = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$"
)
PW_MIN, PW_MAX = 10, 128
COMMON_PASSWORDS = {"password123", "password1234", "qwerty12345", "admin123456", "letmein1234",
                    "shiftwise1", "welcome12345"}

RESET_MINUTES = 30
RESET_TTL = RESET_MINUTES * 60
NEUTRAL = "If an account exists with that email address, password reset instructions will be sent."

# In-process throttling for public endpoints: scope -> (max requests, window seconds).
LIMITS = {"register": (10, 3600), "forgot": (5, 900), "reset": (10, 900)}
HITS = {}

PUBLIC = {"/api/register": "POST", "/api/forgot": "POST", "/api/reset/check": "GET", "/api/reset": "POST"}


def _throttle(scope, ip):
    max_hits, window = LIMITS[scope]
    now = time.time()
    key = (scope, str(ip or ""))
    hits = [t for t in HITS.get(key, []) if t > now - window]
    if len(hits) >= max_hits:
        HITS[key] = hits
        raise Fail(429, "Too many requests. Wait a few minutes and try again.")
    hits.append(now)
    HITS[key] = hits
    if len(HITS) > 5000:
        for k in [k for k, v in HITS.items() if not v or v[-1] <= now - 3600]:
            HITS.pop(k, None)


def normalize_email(value):
    return str(value or "").strip().lower()


def email_is_valid(email):
    if not email or len(email) > 254 or email.count("@") != 1:
        return False
    local = email.split("@", 1)[0]
    if not local or len(local) > 64 or local.startswith(".") or local.endswith(".") or ".." in email:
        return False
    return bool(EMAIL.match(email))


def password_problems(password, username="", email=""):
    """Return a list of unmet password requirements for registration and reset."""
    pw = str(password or "")
    problems = []
    if len(pw) < PW_MIN or len(pw) > PW_MAX:
        problems.append(f"10-{PW_MAX} characters")
    if not re.search(r"[a-z]", pw):
        problems.append("a lowercase letter")
    if not re.search(r"[A-Z]", pw):
        problems.append("an uppercase letter")
    if not re.search(r"[0-9]", pw):
        problems.append("a number")
    low = pw.lower()
    local = email.split("@", 1)[0].lower() if email else ""
    if pw and (low == str(username or "").lower() or (local and low == local)):
        problems.append("a password that is not your username or email address")
    if low in COMMON_PASSWORDS:
        problems.append("a less common password")
    return problems


def _password_error(password, username, email):
    problems = password_problems(password, username, email)
    if problems:
        return "Password needs " + ", ".join(problems) + "."
    return None


def _safe_host(value):
    value = str(value or "").strip().lower()
    return value if re.match(r"^[A-Za-z0-9.\-:\[\]]+$", value) else ""


def base_url_for(headers, secure=False):
    """Application base URL for reset links.

    APP_BASE_URL wins. Otherwise use the request Host header and scheme.
    The Origin header is sent by the browser and can be forged, so it is never
    used for links that are emailed to users.
    """
    configured = os.environ.get("APP_BASE_URL", "").strip().rstrip("/")
    if configured:
        return configured
    host = _safe_host(headers.get("host"))
    proto = str(headers.get("x-forwarded-proto", "") or "").split(",")[0].strip().lower()
    scheme = proto if proto in ("http", "https") else ("https" if secure else "http")
    if host:
        return f"{scheme}://{host}"
    return "https://localhost" if secure else "http://127.0.0.1:8000"


def dev_mail_enabled(c):
    """Development-only reset link display. Explicit SHIFTWISE_DEV_MAIL wins; else demo mode."""
    flag = os.environ.get("SHIFTWISE_DEV_MAIL")
    if flag is not None:
        return flag.strip() == "1"
    return db.setting(c, "demo", "0") == "1"


def _token_hash(token):
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def _reset_row(c, token):
    token = str(token or "").strip()
    if not token or len(token) > 200:
        return None
    return c.execute("SELECT * FROM password_resets WHERE token_hash=?", (_token_hash(token),)).fetchone()


def _token_valid(row, now=None):
    now = time.time() if now is None else now
    return bool(row and row["used_at"] is None and row["expires_at"] > now)


def register(c, body, ip):
    _throttle("register", ip)
    role = body.get("role", "employee")
    need(isinstance(role, str) and role in ("", "employee"), 400,
         "You can only create an employee account. Ask an administrator for other roles.")
    name = " ".join(str(body.get("name", "")).split())
    username = str(body.get("username", "")).strip()
    email = normalize_email(body.get("email"))
    password = str(body.get("password", ""))
    confirm = str(body.get("confirm", ""))
    need(name and username and email and password and confirm, 400, "Fill in all required fields.")
    need(2 <= len(name) <= 80 and NAME.match(name) and sum(ch.isalpha() for ch in name) >= 2, 400,
         "Enter your full name (2-80 letters, spaces, dot, dash or apostrophe).")
    need(bool(USERNAME.match(username)), 400,
         "Username must be 3-32 letters, digits, dot, dash or underscore.")
    need(email_is_valid(email), 400, "Enter a valid email address.")
    need(password == confirm, 400, "The two passwords do not match.")
    error = _password_error(password, username, email)
    need(not error, 400, error)
    need(not c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone(), 409,
         "That username is already taken.")
    need(not c.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone(), 409,
         "An account with that email address already exists.")
    try:
        uid = db.add_user(c, username, name, "employee", password, must_change=0, email=email)
    except sqlite3.IntegrityError:
        raise Fail(409, "That username or email address is already taken.")
    db.log(c, uid, "Registered account", f"{username} (employee, self-registration)")
    return {"ok": True, "id": uid, "username": username, "name": name, "role": "employee",
            "message": "Your account was created. Sign in with your new username and password."}


def forgot(c, body, ip, base_url):
    _throttle("forgot", ip)
    email = normalize_email(body.get("email"))
    need(email_is_valid(email), 400, "Enter a valid email address.")
    result = {"ok": True, "message": NEUTRAL}
    user = c.execute("SELECT * FROM users WHERE email=? AND active=1", (email,)).fetchone()
    if not user:
        return result

    now = time.time()
    raw = secrets.token_urlsafe(32)
    c.execute("UPDATE password_resets SET used_at=CURRENT_TIMESTAMP WHERE user_id=? AND used_at IS NULL",
              (user["id"],))
    c.execute("DELETE FROM password_resets WHERE expires_at < ?", (now - 86400,))
    c.execute("INSERT INTO password_resets(user_id, token_hash, expires_at) VALUES(?,?,?)",
              (user["id"], _token_hash(raw), now + RESET_TTL))
    reset_url = f"{base_url}/#/reset?token={raw}"
    db.log(c, user["id"], "Requested password reset")
    if mailer.configured():
        try:
            mailer.send_password_reset(user["email"], user["name"], reset_url, RESET_MINUTES)
        except Exception as e:  # noqa: BLE001 - never leak SMTP details or tokens to the client
            print("password reset email failed:", type(e).__name__)
    elif dev_mail_enabled(c):
        result["devResetUrl"] = reset_url
        result["devNote"] = ("Development only: email is not configured, so this reset link is shown "
                             "here instead of being sent.")
    else:
        print("password reset email not sent: SMTP is not configured "
              "(set SMTP_HOST, SMTP_FROM and APP_BASE_URL).")
    return result


def check_reset(c, query):
    row = _reset_row(c, query.get("token", ""))
    return {"valid": _token_valid(row)}


def reset(c, body, ip):
    _throttle("reset", ip)
    token = str(body.get("token", "")).strip()
    password = str(body.get("password", ""))
    confirm = str(body.get("confirm", ""))
    generic = "This reset link is invalid or has expired. Request a new one."
    row = _reset_row(c, token)
    need(_token_valid(row), 400, generic)
    user = c.execute("SELECT * FROM users WHERE id=?", (row["user_id"],)).fetchone()
    need(user, 400, generic)
    need(user["active"], 403, "This account is deactivated. Ask an administrator.")
    need(password == confirm, 400, "The two passwords do not match.")
    error = _password_error(password, user["username"], user["email"] or "")
    need(not error, 400, error)
    need(not db.check_pw(password, user["pw"]), 400, "Choose a password different from your current one.")
    c.execute("UPDATE users SET pw=?, must_change=0 WHERE id=?", (db.hash_pw(password), user["id"]))
    c.execute("UPDATE password_resets SET used_at=CURRENT_TIMESTAMP WHERE user_id=? AND used_at IS NULL",
              (user["id"],))
    c.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
    db.log(c, user["id"], "Reset password", "via email reset link")
    return {"ok": True, "username": user["username"],
            "message": "Your password was reset. Sign in with your new password."}


def public(c, method, path, query, body, ip, base_url):
    """Handle a public auth route. Returns the result, or None when the path is not one of ours."""
    if path not in PUBLIC:
        return None
    need(method == PUBLIC[path], 405, "Method not allowed.")
    if path == "/api/register":
        return register(c, body, ip)
    if path == "/api/forgot":
        return forgot(c, body, ip, base_url)
    if path == "/api/reset/check":
        return check_reset(c, query)
    return reset(c, body, ip)
