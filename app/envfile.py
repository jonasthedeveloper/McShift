"""Optional .env loader (standard library only).

Reads KEY=VALUE lines from the project .env file (or the file named by
SHIFTWISE_ENV_FILE) into the process environment. Real environment variables
always win, so a host dashboard or WSGI configuration is never overwritten.
The .env file is gitignored and must never be committed.
"""
import os

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def parse_env(text):
    """Parse .env text into a dict. Blank lines and # comments are skipped."""
    values = {}
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, _, value = line.partition("=")
        key = key.strip()
        if not key or not (key[0].isalpha() or key[0] == "_") or not all(ch.isalnum() or ch == "_" for ch in key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key] = value
    return values


def load_env(path=None):
    """Load .env into os.environ without overriding existing variables.

    Returns True when a file was read. A missing file is not an error.
    """
    target = path or os.environ.get("SHIFTWISE_ENV_FILE") or os.path.join(BASE, ".env")
    try:
        with open(target, "r", encoding="utf-8-sig") as handle:
            text = handle.read()
    except OSError:
        return False
    for key, value in parse_env(text).items():
        if key not in os.environ:
            os.environ[key] = value
    return True
