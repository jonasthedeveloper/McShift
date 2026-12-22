"""WSGI entry point for PythonAnywhere (Python 3.12, Free Tier).

The WSGI file only needs to import this module's `application`.
Local development uses server.py; both go through app/gateway.py.
"""
from http import HTTPStatus

from app.envfile import load_env

load_env()  # optional .env next to the app or the file named by SHIFTWISE_ENV_FILE

from app import db, gateway  # noqa: E402  (import after load_env so SHIFTWISE_DB applies)

db.init()


def application(environ, start_response):
    path = environ.get("PATH_INFO", "/") or "/"
    qs = environ.get("QUERY_STRING", "")
    if qs:
        path = f"{path}?{qs}"
    try:
        length = max(0, int(environ.get("CONTENT_LENGTH") or 0))
    except ValueError:
        length = 0
    headers = {k[5:].replace("_", "-").lower(): v for k, v in environ.items() if k.startswith("HTTP_")}
    if environ.get("CONTENT_TYPE"):
        headers["content-type"] = environ["CONTENT_TYPE"]
    raw = environ["wsgi.input"].read(min(length, 8_000_001)) if length else b""
    status, out, body = gateway.handle(
        environ.get("REQUEST_METHOD", "GET"), path, headers, raw,
        environ.get("REMOTE_ADDR", ""), secure=True)
    try:
        phrase = HTTPStatus(status).phrase
    except ValueError:
        phrase = "OK"
    start_response(f"{status} {phrase}", out + [("Content-Length", str(len(body)))])
    return [body]
