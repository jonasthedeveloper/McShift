#!/usr/bin/env python3
"""Back up the McShift SQLite database (standard library only).

Usage:
    python scripts/backup_db.py                 # writes data/backups/shiftwise-YYYYmmdd-HHMMSS.db
    python scripts/backup_db.py /path/to/file   # custom target
    python scripts/backup_db.py --keep 10       # also delete older backups, keep the newest 10

Uses the SQLite backup API, so the copy is consistent even while the app runs.
SHIFTWISE_DB, SHIFTWISE_ENV_FILE and .env are honoured like the app itself.
On PythonAnywhere run it from the project folder with the same Python version as the app.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.envfile import load_env  # noqa: E402

load_env()

from app import db  # noqa: E402


def prune(folder, keep):
    files = sorted(Path(folder).glob("shiftwise-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    removed = 0
    for old in files[max(0, keep):]:
        try:
            old.unlink()
            removed += 1
        except OSError as error:
            print("Could not remove", old, "-", error)
    return removed


def main(argv):
    args = list(argv)
    keep = 0
    if "--keep" in args:
        index = args.index("--keep")
        try:
            keep = max(1, int(args[index + 1]))
        except (IndexError, ValueError):
            print("Use: python scripts/backup_db.py [target] [--keep N]")
            return 2
        del args[index:index + 2]
    if not os.path.isfile(db.PATH):
        print("Database not found:", db.PATH)
        return 1
    target = args[0] if args else db.backup_path()
    saved = db.backup(target)
    print("Backup saved:", saved, "(%d bytes)" % os.path.getsize(saved))
    if keep:
        removed = prune(os.path.dirname(os.path.abspath(saved)), keep)
        print("Removed %d old backup(s); kept the newest %d." % (removed, keep))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
