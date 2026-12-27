"""Deployment and production-readiness tests.

Covers .env loading, reset-link base URL hardening, CSV formula escaping,
the automatic pre-migration database backup and the deploy upload list.
"""
import importlib.util
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SHIFTWISE_DB", os.path.join(tempfile.mkdtemp(), "deploy.db"))
os.environ.setdefault("SHIFTWISE_STORAGE", tempfile.mkdtemp())

from app import auth, db, envfile, reports

ROOT = Path(__file__).resolve().parent.parent


class TestEnvFile(unittest.TestCase):
    def test_parse_env(self):
        text = "# comment\n\nexport A=1\nB = hello world\nC='quoted value'\nD=\"double\"\nBAD LINE\n1X=no\n"
        self.assertEqual(envfile.parse_env(text),
                         {"A": "1", "B": "hello world", "C": "quoted value", "D": "double"})

    def test_parse_env_inline_comment_and_utf16_file(self):
        self.assertEqual(envfile.parse_env("E=value  # note\nF='keep # this'\n"),
                         {"E": "value", "F": "keep # this"})
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, ".env")
        with open(path, "wb") as handle:
            handle.write("MCSHIFT_TEST_U16=from-utf16\r\nMCSHIFT_TEST_EMPTY=from-file\r\n".encode("utf-16"))
        saved = {k: os.environ.get(k) for k in ("MCSHIFT_TEST_U16", "MCSHIFT_TEST_EMPTY")}
        try:
            os.environ.pop("MCSHIFT_TEST_U16", None)
            os.environ["MCSHIFT_TEST_EMPTY"] = ""  # empty env var must not block the file
            self.assertTrue(envfile.load_env(path))
            self.assertEqual(os.environ["MCSHIFT_TEST_U16"], "from-utf16")
            self.assertEqual(os.environ["MCSHIFT_TEST_EMPTY"], "from-file")
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def test_load_env_does_not_override_real_env(self):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "test.env")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("MCSHIFT_TEST_NEW=from-file\nMCSHIFT_TEST_KEEP=from-file\n")
        saved = {k: os.environ.get(k) for k in ("MCSHIFT_TEST_NEW", "MCSHIFT_TEST_KEEP", "SHIFTWISE_ENV_FILE")}
        try:
            os.environ.pop("MCSHIFT_TEST_NEW", None)
            os.environ["MCSHIFT_TEST_KEEP"] = "from-process"
            os.environ["SHIFTWISE_ENV_FILE"] = path
            self.assertTrue(envfile.load_env())
            self.assertEqual(os.environ["MCSHIFT_TEST_NEW"], "from-file")
            self.assertEqual(os.environ["MCSHIFT_TEST_KEEP"], "from-process")
            os.environ["SHIFTWISE_ENV_FILE"] = os.path.join(folder, "missing.env")
            self.assertFalse(envfile.load_env())
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


class TestResetBaseUrl(unittest.TestCase):
    def setUp(self):
        self.saved = os.environ.pop("APP_BASE_URL", None)

    def tearDown(self):
        os.environ.pop("APP_BASE_URL", None)
        if self.saved is not None:
            os.environ["APP_BASE_URL"] = self.saved

    def test_forged_origin_is_not_used(self):
        self.assertEqual(auth.base_url_for({"origin": "https://evil.example", "host": "mcshift.pythonanywhere.com"},
                                           secure=True),
                         "https://mcshift.pythonanywhere.com")
        self.assertEqual(auth.base_url_for({"origin": "https://evil.example", "host": "example.com",
                                            "x-forwarded-proto": "https"}),
                         "https://example.com")
        self.assertEqual(auth.base_url_for({"origin": "https://evil.example"}), "http://127.0.0.1:8000")
        os.environ["APP_BASE_URL"] = "https://mcshift.pythonanywhere.com/"
        self.assertEqual(auth.base_url_for({"origin": "https://evil.example", "host": "evil.example"}),
                         "https://mcshift.pythonanywhere.com")


class TestCsvEscaping(unittest.TestCase):
    def test_formula_cells_are_neutralized(self):
        out = reports.to_csv(["Name", "Note"], [["=HYPERLINK(\"http://x\")", "safe"],
                                               ["+SUM(A1)", "@cmd"], ["-1", "plain"]]).decode("utf-8-sig")
        self.assertIn("'=HYPERLINK", out)
        self.assertIn("'+SUM(A1)", out)
        self.assertIn("'-1", out)
        self.assertIn("safe", out)
        self.assertNotIn("'-plain", out)


class TestBackupBeforeMigration(unittest.TestCase):
    def test_migration_creates_backup_and_keeps_rows(self):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "old.db")
        c = sqlite3.connect(path)
        c.executescript("""
            CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL COLLATE NOCASE,
              name TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN('admin','manager','employee')),
              pw TEXT NOT NULL, must_change INTEGER NOT NULL DEFAULT 1);
            INSERT INTO users(username,name,role,pw,must_change) VALUES('old.user','Old User','employee','salt$hash',0);
        """)
        c.commit()
        c.close()
        saved = (db.PATH, db.STORAGE)
        db.PATH = path
        db.STORAGE = os.path.join(folder, "storage")
        try:
            db.init(demo=False)
            backups = list((Path(folder) / "backups").glob("shiftwise-*.db"))
            self.assertEqual(len(backups), 1)
            old = sqlite3.connect(str(backups[0]))
            try:
                cols = {r[1] for r in old.execute("PRAGMA table_info(users)")}
                self.assertNotIn("email", cols)
                row = old.execute("SELECT username, name FROM users").fetchone()
                self.assertEqual(row, ("old.user", "Old User"))
            finally:
                old.close()
            c = db.connect()
            try:
                cols = {r[1] for r in c.execute("PRAGMA table_info(users)")}
                self.assertIn("email", cols)
                row = c.execute("SELECT username FROM users").fetchone()
                self.assertEqual(row["username"], "old.user")
            finally:
                c.close()
            db.init(demo=False)  # already migrated: no second backup
            self.assertEqual(len(list((Path(folder) / "backups").glob("shiftwise-*.db"))), 1)
        finally:
            db.PATH, db.STORAGE = saved

    def test_scripts_run_with_env_file(self):
        folder = tempfile.mkdtemp()
        env_path = os.path.join(folder, "test.env")
        db_path = os.path.join(folder, "script.db")
        with open(env_path, "w", encoding="utf-8") as handle:
            handle.write("SHIFTWISE_DB=%s\nSHIFTWISE_STORAGE=%s\n" % (db_path, os.path.join(folder, "storage")))
        env = dict(os.environ, SHIFTWISE_ENV_FILE=env_path)
        for key in ("SHIFTWISE_DB", "SHIFTWISE_STORAGE"):
            env.pop(key, None)
        for script, args in (("init_db.py", []), ("backup_db.py", [])):
            result = subprocess.run([sys.executable, str(ROOT / "scripts" / script)] + args, cwd=str(ROOT),
                                    env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, (script, result.stdout, result.stderr))
        self.assertTrue(os.path.isfile(db_path))
        self.assertEqual(len(list((Path(folder) / "backups").glob("shiftwise-*.db"))), 1)


class TestDeployFileList(unittest.TestCase):
    def test_upload_list_has_app_and_no_runtime_data(self):
        spec = importlib.util.spec_from_file_location("deploy_helper", ROOT / "scripts" / "deploy_pythonanywhere.py")
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        files = {p.as_posix() for p in helper.files_to_upload()}
        self.assertIn("wsgi_app.py", files)
        self.assertIn("server.py", files)
        self.assertIn("app/gateway.py", files)
        self.assertIn("public/index.html", files)
        self.assertIn("public/style.css", files)
        self.assertIn("public/js/boot.js", files)
        self.assertIn("app/envfile.py", files)
        self.assertFalse(any(f.startswith(("data/", "storage/", "uploads/", "tests/")) for f in files), files)
        self.assertFalse(any("__pycache__" in f or f.endswith(".pyc") for f in files), files)


if __name__ == "__main__":
    unittest.main()
