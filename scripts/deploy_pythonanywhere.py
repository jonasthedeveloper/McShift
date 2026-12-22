#!/usr/bin/env python3
"""Upload the McShift (SHIFTWISE) application files to PythonAnywhere and reload the web app.

Uses only the standard library and the PythonAnywhere API:
  POST /api/v0/user/{username}/files/path{absolute_path}   (multipart field "content")
  POST /api/v0/user/{username}/webapps/{domain}/reload/

Required environment variables (set as GitHub secrets):
  PYTHONANYWHERE_USERNAME, PYTHONANYWHERE_API_TOKEN, PYTHONANYWHERE_DOMAIN

Optional (repository variables):
  PYTHONANYWHERE_HOST  API host, default www.pythonanywhere.com (use eu.pythonanywhere.com for EU accounts)
  PYTHONANYWHERE_PATH  project folder under /home/{username}, default shiftwise

Runtime data is never uploaded: data/, storage/, uploads/ and .env stay on the server.
The same script is used by GitHub Actions (.github/workflows/deploy.yml) and can be
run locally with the same environment variables.
"""
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INCLUDE_DIRS = ("app", "public")
INCLUDE_FILES = ("server.py", "wsgi_app.py")
SKIP_DIRS = {"__pycache__"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def fail(message):
    print("Deploy failed:", message, file=sys.stderr)
    sys.exit(1)


def files_to_upload():
    for name in INCLUDE_FILES:
        path = ROOT / name
        if not path.is_file():
            fail("missing file: " + name)
        yield Path(name)
    for folder in INCLUDE_DIRS:
        base = ROOT / folder
        if not base.is_dir():
            fail("missing folder: " + folder)
        for path in sorted(base.rglob("*")):
            parts = path.relative_to(ROOT).parts
            if not path.is_file() or any(p in SKIP_DIRS for p in parts) or path.suffix in SKIP_SUFFIXES:
                continue
            yield path.relative_to(ROOT)


def post(url, headers, data, timeout=90):
    req = urllib.request.Request(url, data=data, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()
    except OSError as error:
        fail("could not reach PythonAnywhere: " + str(error))


def main():
    username = os.environ.get("PYTHONANYWHERE_USERNAME", "").strip()
    token = os.environ.get("PYTHONANYWHERE_API_TOKEN", "").strip()
    domain = os.environ.get("PYTHONANYWHERE_DOMAIN", "").strip()
    host = os.environ.get("PYTHONANYWHERE_HOST", "www.pythonanywhere.com").strip().rstrip("/")
    remote_dir = os.environ.get("PYTHONANYWHERE_PATH", "shiftwise").strip().strip("/")
    if not username or not token or not domain:
        fail("Set PYTHONANYWHERE_USERNAME, PYTHONANYWHERE_API_TOKEN and PYTHONANYWHERE_DOMAIN as GitHub secrets.")
    if not remote_dir or ".." in remote_dir.split("/"):
        fail("PYTHONANYWHERE_PATH must be a relative folder such as shiftwise.")
    if not host.startswith(("http://", "https://")):
        host = "https://" + host

    api = "https://%s/api/v0/user/%s" % (host.split("://", 1)[-1], urllib.parse.quote(username, safe=""))
    auth = {"Authorization": "Token " + token}
    remote_base = "/home/%s/%s" % (username, remote_dir)
    uploaded = 0
    for relative in files_to_upload():
        rel_posix = relative.as_posix()
        target = urllib.parse.quote(remote_base + "/" + rel_posix, safe="/")
        content = (ROOT / relative).read_bytes()
        boundary = uuid.uuid4().hex
        body = (
            '--%s\r\nContent-Disposition: form-data; name="content"; filename="%s"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n" % (boundary, relative.name)
        ).encode("utf-8") + content + ("\r\n--%s--\r\n" % boundary).encode("utf-8")
        status, reply = post(api + "/files/path" + target,
                             dict(auth, **{"Content-Type": "multipart/form-data; boundary=" + boundary}), body)
        if status not in (200, 201):
            fail("upload of %s returned HTTP %s: %r" % (rel_posix, status, reply[:300]))
        uploaded += 1

    status, reply = post(api + "/webapps/%s/reload/" % urllib.parse.quote(domain, safe=""), auth, b"")
    if status not in (200, 204):
        fail("reload returned HTTP %s: %r" % (status, reply[:300]))
    print("Uploaded %d file(s) to %s and reloaded %s." % (uploaded, remote_base, domain))


if __name__ == "__main__":
    main()
