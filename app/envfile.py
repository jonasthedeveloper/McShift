"""Optional .env loader (standard library only).

Reads KEY=VALUE lines from the project .env file (or the file named by
SHIFTWISE_ENV_FILE) into the process environment. Real environment variables
always win when they have a value, so a host dashboard or WSGI configuration is
never overwritten. Empty environment variables are treated as missing and are
filled from the file. The .env file is gitignored and must never be committed.
"""
import codecs
import os
import re

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def env_path():
    """Path of the env file that load_env() reads."""
    return os.environ.get("SHIFTWISE_ENV_FILE") or os.path.join(BASE, ".env")


def _decode(raw):
    """Decode common .env encodings (UTF-8, UTF-8 BOM, UTF-16, UTF-16 BOM)."""
    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode("utf-8-sig", "replace")
    if raw.startswith(codecs.BOM_UTF16_LE) or raw.startswith(codecs.BOM_UTF16_BE):
        return raw.decode("utf-16", "replace")
    if b"\x00" in raw[:200]:
        for encoding in ("utf-16-le", "utf-16-be"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
    return raw.decode("utf-8-sig", "replace")


def parse_env(text):
    """Parse .env text into a dict. Blank lines and # comments are skipped."""
    values = {}
    for raw in str(text or "").replace("\x00", "").splitlines():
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
        else:
            # Drop a trailing inline comment, for example: KEY=value  # note
            value = re.split(r"\s+#", value, 1)[0].strip()
        values[key] = value
    return values


def load_env(path=None):
    """Load .env into os.environ without overriding non-empty variables.

    Returns True when a file was read. A missing file is not an error.
    """
    target = path or env_path()
    try:
        with open(target, "rb") as handle:
            raw = handle.read()
    except OSError:
        return False
    for key, value in parse_env(_decode(raw)).items():
        if not (os.environ.get(key) or "").strip():
            os.environ[key] = value
    return True
