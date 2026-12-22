"""Account management: list, create, edit, deactivate, reset password, own profile."""
import re
import sqlite3
from . import auth, db

USERNAME = re.compile(r"^[A-Za-z0-9._-]{3,32}$")
ROLES = ("employee", "manager", "admin")
EMPLOYMENT = ("Part-Time", "Full-Time")


def clean(value, limit):
    return " ".join(str(value or "").split())[:limit]


def employment_of(c, uid):
    """Employment classification stored as a per-user setting. Never a permission."""
    return db.setting(c, f"employment_{uid}", "Full-Time")


def route(c, method, path, query, body, user, need):
    if path == "/api/employees":
        if method == "GET":
            if user["role"] == "admin":
                rows = c.execute(
                    "SELECT id, username, name, email, role, active, must_change, created FROM users "
                    "ORDER BY CASE role WHEN 'admin' THEN 0 WHEN 'manager' THEN 1 ELSE 2 END, name COLLATE NOCASE"
                ).fetchall()
                items = []
                for r in rows:
                    item = dict(r)
                    item["employment"] = employment_of(c, item["id"])
                    items.append(item)
                return items
            need(user["role"] == "manager", 403, "Administrators only.")
            rows = c.execute(
                "SELECT id, username, name, active FROM users WHERE role='employee' ORDER BY name COLLATE NOCASE"
            ).fetchall()
            return [dict(r) for r in rows]
        need(method == "POST", 405, "Method not allowed.")
        need(user["role"] == "admin", 403, "Administrators only.")
        username = str(body.get("username", "")).strip()
        name = clean(body.get("name"), 80)
        password = str(body.get("password", ""))
        email = auth.normalize_email(body.get("email")) if body.get("email") is not None else ""
        role = body.get("role", "employee")
        employment = body.get("employment") or "Full-Time"
        need(USERNAME.match(username) and len(name) >= 2 and len(password) >= 10 and role in ("employee", "manager"),
             400, "Fill every field. Username: 3-32 letters, digits, dot, dash or underscore. Password: 10+ characters.")
        need(employment in EMPLOYMENT, 400, "Choose Part-Time or Full-Time.")
        need(not email or auth.email_is_valid(email), 400, "Enter a valid email address.")
        need(not c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone(), 409, "That username is taken.")
        need(not email or not c.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone(), 409, "That email address is already used.")
        try:
            uid = db.add_user(c, username, name, role, password, email=email or None)
        except sqlite3.IntegrityError:
            need(False, 409, "That username or email address is already taken.")
        db.set_setting(c, f"employment_{uid}", employment)
        db.log(c, user["id"], "Created account", f"{username} ({role}, {employment}) for {name}")
        return {"ok": True, "id": uid}

    if path == "/api/employees/update" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        try:
            tid = int(body.get("id"))
        except (TypeError, ValueError):
            need(False, 400, "Choose an account.")
        target = c.execute("SELECT * FROM users WHERE id=?", (tid,)).fetchone()
        need(target, 404, "Account not found.")
        name = clean(body.get("name", target["name"]), 80)
        need(len(name) >= 2, 400, "Enter the full name.")
        role = body.get("role", target["role"])
        need(role in ROLES, 400, "Choose a valid role.")
        need(role == target["role"] or tid != user["id"], 400, "You cannot change your own role.")
        email = target["email"] or ""
        if "email" in body:
            email = auth.normalize_email(body.get("email"))
            need(not email or auth.email_is_valid(email), 400, "Enter a valid email address.")
            need(not email or not c.execute("SELECT 1 FROM users WHERE email=? AND id!=?", (email, tid)).fetchone(),
                 409, "That email address is already used.")
        active = target["active"]
        if "active" in body:
            active = 1 if body.get("active") else 0
            need(not (tid == user["id"] and not active), 400, "You cannot deactivate your own account.")
        employment = body.get("employment", employment_of(c, tid))
        need(employment in EMPLOYMENT, 400, "Choose Part-Time or Full-Time.")
        changes = []
        if name != target["name"]:
            changes.append(f"name: {target['name']} -> {name}")
        if role != target["role"]:
            changes.append(f"role: {target['role']} -> {role}")
        if email != (target["email"] or ""):
            changes.append("email updated")
        if active != target["active"]:
            changes.append("activated" if active else "deactivated")
        if employment != employment_of(c, tid):
            changes.append(f"employment type: {employment_of(c, tid)} -> {employment}")
            db.set_setting(c, f"employment_{tid}", employment)
        c.execute("UPDATE users SET name=?, role=?, active=?, email=? WHERE id=?",
                  (name, role, active, email or None, tid))
        if not active:
            c.execute("DELETE FROM sessions WHERE user_id=?", (tid,))
        if changes:
            db.log(c, user["id"], "Updated account", f"{target['username']}: " + "; ".join(changes))
        return {"ok": True}

    if path == "/api/employees/reset" and method == "POST":
        need(user["role"] == "admin", 403, "Administrators only.")
        try:
            tid = int(body.get("id"))
        except (TypeError, ValueError):
            need(False, 400, "Choose an account.")
        target = c.execute("SELECT * FROM users WHERE id=?", (tid,)).fetchone()
        need(target, 404, "Account not found.")
        password = str(body.get("password", ""))
        need(len(password) >= 10, 400, "Temporary password needs 10+ characters.")
        c.execute("UPDATE users SET pw=?, must_change=1 WHERE id=?", (db.hash_pw(password), tid))
        c.execute("DELETE FROM sessions WHERE user_id=?", (tid,))
        db.log(c, user["id"], "Reset password", f"for {target['username']} (must change on next sign-in)")
        return {"ok": True}

    if path == "/api/profile" and method == "POST":
        name = clean(body.get("name"), 80)
        need(len(name) >= 2, 400, "Enter your full name.")
        c.execute("UPDATE users SET name=? WHERE id=?", (name, user["id"]))
        db.log(c, user["id"], "Updated profile", f"name -> {name}")
        return {"ok": True, "name": name}

    return None
