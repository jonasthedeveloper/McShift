"""SQLite connection, schema, migrations and small shared helpers."""
import hashlib
import hmac
import os
import re
import sqlite3
import time

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PATH = os.environ.get("SHIFTWISE_DB") or os.path.join(BASE, "data", "shiftwise.db")
STORAGE = os.environ.get("SHIFTWISE_STORAGE") or os.path.join(BASE, "storage")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY,
  username TEXT UNIQUE NOT NULL COLLATE NOCASE,
  name TEXT NOT NULL,
  email TEXT COLLATE NOCASE,
  role TEXT NOT NULL CHECK(role IN('admin','manager','employee')),
  pw TEXT NOT NULL,
  must_change INTEGER NOT NULL DEFAULT 1,
  active INTEGER NOT NULL DEFAULT 1,
  created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  csrf TEXT NOT NULL,
  expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS password_resets(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash TEXT NOT NULL UNIQUE,
  expires_at REAL NOT NULL,
  used_at TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_resets_user ON password_resets(user_id, used_at);
CREATE TABLE IF NOT EXISTS documents(
  id INTEGER PRIMARY KEY,
  filename TEXT NOT NULL,
  stored_name TEXT NOT NULL,
  mime TEXT,
  size INTEGER,
  sha256 TEXT,
  ocr_meta TEXT,
  uploaded_by INTEGER REFERENCES users(id),
  created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS drafts(
  id INTEGER PRIMARY KEY,
  filename TEXT,
  rows TEXT NOT NULL,
  source TEXT,
  meta TEXT,
  document_id INTEGER REFERENCES documents(id),
  uploaded_by INTEGER REFERENCES users(id),
  reviewed_by INTEGER REFERENCES users(id),
  reviewed_at TEXT,
  edited_by INTEGER REFERENCES users(id),
  edited_at TEXT,
  published INTEGER NOT NULL DEFAULT 0,
  created TEXT DEFAULT CURRENT_TIMESTAMP,
  published_at TEXT,
  published_by INTEGER REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS shifts(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  start TEXT,
  "end" TEXT,
  off INTEGER NOT NULL DEFAULT 0,
  station TEXT,
  break_minutes INTEGER,
  break_text TEXT,
  revision INTEGER NOT NULL DEFAULT 1,
  published_at TEXT DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(user_id, day)
);
CREATE TABLE IF NOT EXISTS revisions(
  id INTEGER PRIMARY KEY,
  user_id INTEGER REFERENCES users(id),
  day TEXT,
  old_start TEXT, old_end TEXT, old_off INTEGER,
  new_start TEXT, new_end TEXT, new_off INTEGER,
  old_station TEXT, new_station TEXT,
  old_break INTEGER, new_break INTEGER,
  changed_by INTEGER REFERENCES users(id),
  changed_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS publications(
  id INTEGER PRIMARY KEY,
  draft_id INTEGER REFERENCES drafts(id),
  filename TEXT,
  published_by INTEGER REFERENCES users(id),
  employees INTEGER, entries INTEGER, updates INTEGER,
  created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS overtime(
  id INTEGER PRIMARY KEY,
  ref TEXT,
  user_id INTEGER NOT NULL REFERENCES users(id),
  day TEXT NOT NULL,
  start TEXT,
  old_end TEXT,
  ext_start TEXT,
  new_end TEXT,
  minutes INTEGER,
  reason TEXT,
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN('pending','approved','rejected','cancelled')),
  remarks TEXT,
  manager_id INTEGER REFERENCES users(id),
  signature TEXT,
  created TEXT DEFAULT CURRENT_TIMESTAMP,
  decided TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active ON overtime(user_id, day) WHERE status IN('pending','approved');
CREATE TABLE IF NOT EXISTS overtime_approvals(
  id INTEGER PRIMARY KEY,
  overtime_id INTEGER REFERENCES overtime(id),
  manager_id INTEGER REFERENCES users(id),
  manager_name TEXT,
  decision TEXT,
  remarks TEXT,
  signature_path TEXT,
  signature_sha TEXT,
  ref TEXT,
  ext_minutes INTEGER,
  created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS rates(
  id INTEGER PRIMARY KEY,
  effective TEXT NOT NULL,
  hourly TEXT NOT NULL,
  overtime TEXT,
  set_by INTEGER REFERENCES users(id),
  created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS stations(
  code TEXT PRIMARY KEY,
  name TEXT NOT NULL DEFAULT '',
  area TEXT,
  active INTEGER NOT NULL DEFAULT 1,
  source TEXT,
  updated TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS shift_blocks(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  seq INTEGER NOT NULL DEFAULT 0,
  start TEXT,
  "end" TEXT,
  station TEXT,
  station_name TEXT,
  break_minutes INTEGER,
  break_text TEXT,
  created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_blocks_user_day ON shift_blocks(user_id, day);
CREATE TABLE IF NOT EXISTS scan_uploads(
  id INTEGER PRIMARY KEY,
  uploaded_by INTEGER REFERENCES users(id),
  uploader_role TEXT NOT NULL DEFAULT 'employee',
  employee_id INTEGER REFERENCES users(id),
  source_type TEXT NOT NULL DEFAULT 'EMPLOYEE_SCANNED',
  original_filename TEXT,
  document_id INTEGER REFERENCES documents(id),
  sha256 TEXT,
  meta TEXT,
  schedule_dates TEXT,
  detected_count INTEGER NOT NULL DEFAULT 0,
  entries_count INTEGER NOT NULL DEFAULT 0,
  needs_review INTEGER NOT NULL DEFAULT 0,
  matched_name TEXT,
  matching_status TEXT,
  verification_status TEXT NOT NULL DEFAULT 'PENDING_VERIFICATION',
  comparison_status TEXT,
  ocr_confidence REAL,
  status TEXT NOT NULL DEFAULT 'PREVIEW',
  review_note TEXT,
  reviewed_by INTEGER REFERENCES users(id),
  reviewed_at TEXT,
  created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_scans_user ON scan_uploads(uploaded_by, id);
CREATE INDEX IF NOT EXISTS idx_scans_employee ON scan_uploads(employee_id, status);
CREATE TABLE IF NOT EXISTS employee_scan_entries(
  id INTEGER PRIMARY KEY,
  scan_id INTEGER NOT NULL REFERENCES scan_uploads(id) ON DELETE CASCADE,
  employee_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  start TEXT,
  "end" TEXT,
  off INTEGER NOT NULL DEFAULT 0,
  station TEXT,
  station_name TEXT,
  blocks TEXT,
  declared_hours REAL,
  calculated_hours REAL,
  confidence REAL,
  validation_status TEXT,
  issues TEXT,
  comparison_status TEXT,
  official_diff TEXT,
  source_type TEXT DEFAULT 'EMPLOYEE_SCANNED',
  UNIQUE(scan_id, day)
);
CREATE INDEX IF NOT EXISTS idx_scan_entries_scan ON employee_scan_entries(scan_id, day);
CREATE TABLE IF NOT EXISTS scan_audit(
  id INTEGER PRIMARY KEY,
  scan_id INTEGER REFERENCES scan_uploads(id) ON DELETE CASCADE,
  actor_id INTEGER REFERENCES users(id),
  action TEXT,
  details TEXT,
  created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS notes(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  text TEXT NOT NULL,
  type TEXT NOT NULL DEFAULT 'general',
  read INTEGER NOT NULL DEFAULT 0,
  created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS logs(
  id INTEGER PRIMARY KEY,
  user_id INTEGER REFERENCES users(id),
  action TEXT NOT NULL,
  details TEXT,
  created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS idx_shifts_day ON shifts(day);
CREATE INDEX IF NOT EXISTS idx_notes_user ON notes(user_id, read);
CREATE INDEX IF NOT EXISTS idx_logs_created ON logs(id);
CREATE INDEX IF NOT EXISTS idx_overtime_status ON overtime(status);
"""

# Columns added after stage 3. Existing databases get them through ALTER TABLE.
MIGRATIONS = {
    "users": [("active", "INTEGER NOT NULL DEFAULT 1"), ("created", "TEXT"), ("email", "TEXT COLLATE NOCASE")],
    "documents": [("sha256", "TEXT"), ("ocr_meta", "TEXT")],
    "drafts": [("source", "TEXT"), ("document_id", "INTEGER"), ("uploaded_by", "INTEGER"),
               ("created", "TEXT"), ("published_at", "TEXT"), ("published_by", "INTEGER"),
               ("meta", "TEXT"), ("reviewed_by", "INTEGER"), ("reviewed_at", "TEXT"),
               ("edited_by", "INTEGER"), ("edited_at", "TEXT")],
    "shifts": [("station", "TEXT"), ("break_minutes", "INTEGER"), ("break_text", "TEXT")],
    "revisions": [("old_station", "TEXT"), ("new_station", "TEXT"),
                  ("old_break", "INTEGER"), ("new_break", "INTEGER")],
    "overtime": [("ref", "TEXT"), ("ext_start", "TEXT")],
    "rates": [("set_by", "INTEGER"), ("created", "TEXT")],
    "notes": [("type", "TEXT NOT NULL DEFAULT 'general'")],
    "logs": [("details", "TEXT")],
}

DEFAULTS = [("org_name", "McShift"), ("announcement", ""), ("announcement_at", ""),
            ("reminder_hours", "24"), ("demo", "0")]

DEMO_USERS = [("admin", "Demo Admin", "admin"), ("manager", "Demo Manager / MIC", "manager"),
              ("employee", "Ana Demo", "employee"), ("employee2", "Ben Demo", "employee"),
              ("employee3", "Cara Demo", "employee")]
DEMO_PASSWORD = "Demo-pass-2026"
DEMO_EMAILS = {"admin": "admin@shiftwise.demo", "manager": "manager@shiftwise.demo",
               "employee": "ana@shiftwise.demo", "employee2": "ben@shiftwise.demo",
               "employee3": "cara@shiftwise.demo"}


def connect():
    os.makedirs(os.path.dirname(os.path.abspath(PATH)), exist_ok=True)
    c = sqlite3.connect(PATH, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c


def hash_pw(pw, salt=None):
    salt = salt or os.urandom(16)
    return salt.hex() + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 310000).hex()


def check_pw(pw, stored):
    try:
        salt_hex, _ = str(stored).split("$", 1)
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    return hmac.compare_digest(hash_pw(pw, salt), str(stored))


def add_user(c, username, name, role, pw, must_change=1, email=None):
    cur = c.execute("INSERT INTO users(username,name,role,pw,must_change,email) VALUES(?,?,?,?,?,?)",
                    (username, name, role, hash_pw(pw), must_change, email or None))
    return cur.lastrowid


def setting(c, key, default=""):
    row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(c, key, value):
    c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
              (key, str(value)))


def brand_name(c):
    """Display name for exports and messages. Legacy "SHIFTWISE" values show as McShift."""
    value = str(setting(c, "org_name", "McShift") or "").strip()
    return "McShift" if not value or value.lower() == "shiftwise" else value


def log(c, user_id, action, details=""):
    c.execute("INSERT INTO logs(user_id, action, details) VALUES(?,?,?)", (user_id, action, str(details)[:500]))


def _migrate(c):
    for table, columns in MIGRATIONS.items():
        have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        for name, decl in columns:
            if name not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users(email) "
              "WHERE email IS NOT NULL AND email <> ''")
    c.execute("CREATE INDEX IF NOT EXISTS idx_documents_sha ON documents(sha256)")


def ensure_admin(c):
    """Create the first administrator from SHIFTWISE_ADMIN_USER/PASSWORD on an empty database.

    Never runs when any account already exists. Returns True when an account was created.
    """
    if c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        return False
    username = os.environ.get("SHIFTWISE_ADMIN_USER", "").strip()
    password = os.environ.get("SHIFTWISE_ADMIN_PASSWORD", "")
    if not username:
        return False
    if len(username) < 3 or len(username) > 32 or not re.match(r"^[A-Za-z0-9._-]+$", username):
        raise ValueError("SHIFTWISE_ADMIN_USER must be 3-32 letters, digits, dot, dash or underscore.")
    if len(password) < 10:
        raise ValueError("SHIFTWISE_ADMIN_PASSWORD must be at least 10 characters.")
    add_user(c, username, "Administrator", "admin", password)
    return True


def _needs_backup(c):
    """True when an existing database is missing schema that this version adds."""
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "users" not in tables:
        return False
    for table, columns in MIGRATIONS.items():
        if table not in tables:
            continue
        have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        if any(name not in have for name, _decl in columns):
            return True
    return False


def backup_path(prefix="shiftwise"):
    folder = os.path.join(os.path.dirname(os.path.abspath(PATH)), "backups")
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return os.path.join(folder, f"{prefix}-{stamp}.db")


def backup(target=None):
    """Make a consistent copy of the live database with the SQLite backup API."""
    target = target or backup_path()
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    src = connect()
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return target


def init(demo=False):
    c = connect()
    needs_backup = _needs_backup(c)
    c.close()
    if needs_backup:
        # Keep a copy of the old database before any ALTER TABLE or new table runs.
        print("Database backup before update:", backup())
    c = connect()
    with c:
        c.executescript(SCHEMA)
        _migrate(c)
        c.execute("INSERT OR IGNORE INTO rates(id,effective,hourly) VALUES(1,'2000-01-01','94.375')")
        for key, value in DEFAULTS:
            c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (key, value))
        try:
            from . import stations
            stations.seed(c)
        except Exception as exc:  # dictionary seed must not stop startup
            print("Station guide seed note:", repr(exc))
        if demo:
            set_setting(c, "demo", "1")
            if not c.execute("SELECT 1 FROM users").fetchone():
                for username, name, role in DEMO_USERS:
                    add_user(c, username, name, role, DEMO_PASSWORD)
            for username, email in DEMO_EMAILS.items():
                c.execute("UPDATE users SET email=? WHERE username=? AND (email IS NULL OR email='')",
                          (email, username))
        else:
            ensure_admin(c)
    c.close()
    for sub in ("documents", "signatures", "processed"):
        os.makedirs(os.path.join(STORAGE, sub), exist_ok=True)
