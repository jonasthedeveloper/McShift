#!/usr/bin/env python3
"""Create or migrate the McShift database safely (standard library only).

Usage:
    python scripts/init_db.py          # create schema, apply additive migrations, print a summary
    python scripts/init_db.py --demo   # development only: add the demo accounts

Run this before reloading the web app after an update. If the existing database
needs schema changes, a backup is written to data/backups/ first.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.envfile import load_env  # noqa: E402

load_env()

from app import db  # noqa: E402


def main(argv):
    demo = "--demo" in argv
    existed = bool(db.PATH) and Path(db.PATH).exists()
    db.init(demo=demo)
    c = db.connect()
    try:
        users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        tables = [r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        demo_flag = db.setting(c, "demo", "0")
    finally:
        c.close()
    print("Database:", db.PATH)
    print("Action:", "migrated/updated" if existed else "created", "| tables:", len(tables), "| accounts:", users)
    print("Demo mode:", "ON" if demo_flag == "1" else "off")
    print("Storage:", db.STORAGE)
    if demo:
        print("Warning: demo data is for development only. Never use it as production data.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
