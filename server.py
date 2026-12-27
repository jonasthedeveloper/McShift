"""Local development server: Python standard library only (ThreadingHTTPServer)."""
import json
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.envfile import load_env

load_env()  # optional local .env; real environment variables win

from app import db, gateway  # noqa: E402  (import after load_env so SHIFTWISE_DB applies)


class Handler(BaseHTTPRequestHandler):
    server_version = "McShift/1.0"

    def _serve(self):
        try:
            n = max(0, int(self.headers.get("Content-Length") or 0))
        except ValueError:
            n = 0
        raw = self.rfile.read(min(n, 8_000_001))
        try:
            status, headers, body = gateway.handle(
                self.command, self.path, {k.lower(): v for k, v in self.headers.items()},
                raw, self.client_address[0])
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            status, headers, body = (500, [("Content-Type", "application/json")],
                                     json.dumps({"error": "Something went wrong."}).encode())
        try:
            self.send_response(status)
            for key, value in headers:
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    do_GET = do_HEAD = do_POST = _serve

    def log_message(self, fmt, *args):
        print("%s %s" % (self.address_string(), fmt % args))


def main(argv):
    demo = "--demo" in argv
    port = int(os.environ.get("PORT", 8000))
    if "--port" in argv:
        try:
            port = int(argv[argv.index("--port") + 1])
        except (IndexError, ValueError):
            print("Use: python server.py --port 8000")
            return 2
    try:
        db.init(demo=demo)
    except Exception as e:  # noqa: BLE001
        print("Could not open the database:", e)
        print("Check that the data folder is writable. Database:", db.PATH)
        return 1
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"McShift {gateway.VERSION} on http://127.0.0.1:{port}")
    print("Database:", db.PATH)
    if demo:
        print("Demo mode: development accounts are available. Never deploy a demo database.")
    else:
        conn = db.connect()
        has_users = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone()
        conn.close()
        if not has_users:
            print("No accounts yet. Set SHIFTWISE_ADMIN_USER and SHIFTWISE_ADMIN_PASSWORD (10+ characters), "
                  "then restart to create the first administrator. Or run with --demo for development accounts.")
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not gemini_key:
        print("OCR note: GEMINI_API_KEY is not set. CSV and XLSX uploads work; PDF/JPG/PNG need it.")
    elif not gemini_key.startswith(("AIza", "AQ.")):
        print("OCR note: GEMINI_API_KEY is set but does not look like a Google AI Studio key (AIza... or AQ....). Use Test AI connection in the admin upload page.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
