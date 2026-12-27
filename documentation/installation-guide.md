# Installation Guide

## Requirements

- Python 3.9 or newer (Python 3.12 / 3.13 recommended). The standard library is enough.
- A writable folder for the SQLite database (default `data/`) and file storage (default `storage/`).
- Optional: free `GEMINI_API_KEY` (Google AI Studio) for PDF/JPG/PNG/WebP OCR; Pillow (`pip install pillow`) to shrink large photos before upload.
- No Node, npm, web server package or build step is needed.

## 1. Get the files

Unzip `SHIFTWISE-FINAL.zip` and open the `SHIFTWISE-FINAL` folder. The application is inside it at
the top level (`app/`, `public/`, `server.py`, `wsgi_app.py`, `tests/`, `documentation/`).

## 2. Local demo (fastest way to try it)

Linux / macOS / Git Bash:

```sh
python3 server.py --demo
# or: sh tests/run.sh to run the tests first
```

Windows (PowerShell or cmd):

```powershell
py server.py --demo
```

Open <http://127.0.0.1:8000>. The server listens on `127.0.0.1` only. Use `--port 8080` or set
`PORT=8080` to change the port.

Demo accounts (password `Demo-pass-2026`, change is forced at first sign-in):

| Role | Usernames |
|---|---|
| Administrator | `admin` |
| MIC (Manager in Charge) | `manager` |
| Employee | `employee` (Ana Demo), `employee2` (Ben Demo), `employee3` (Cara Demo) |

Upload `sample_schedule.csv` on the admin **Schedule Upload** page to try the flow.

Demo mode creates `data/shiftwise.db` (or `SHIFTWISE_DB`). Never deploy a demo database.
Demo accounts have demo emails (`admin@shiftwise.demo`, `manager@shiftwise.demo`, `ana@shiftwise.demo`,
`ben@shiftwise.demo`, `cara@shiftwise.demo`). With `--demo` and no SMTP settings, **Forgot password?**
works for any registered email address and shows the reset link in a **Development only** box
instead of sending email.

## 3. Local production-style run

On an empty database, set the first administrator before the first start:

Linux / macOS / Git Bash:

```sh
export SHIFTWISE_ADMIN_USER=owner
export SHIFTWISE_ADMIN_PASSWORD='use-a-long-unique-password'
python3 server.py
```

Windows PowerShell:

```powershell
$env:SHIFTWISE_ADMIN_USER = "owner"
$env:SHIFTWISE_ADMIN_PASSWORD = "use-a-long-unique-password"
py server.py
```

The admin account is created only when the database has no users, must change its password at first
sign-in, and is not overwritten on later restarts. Remove the two variables after the first sign-in.
If the database is empty and the variables are missing, `server.py` prints a hint and the app stays
unusable until an administrator exists (use **Employee Management** to create managers and employees).

Recommended: keep production data separate from demo data:

```sh
SHIFTWISE_DB=/srv/shiftwise/shiftwise.db SHIFTWISE_STORAGE=/srv/shiftwise/storage python3 server.py
```

### Upgrading an existing database

No manual SQL is needed. Starting the app (`server.py` or `wsgi_app.py`) runs `db.init()`, which:

1. adds `users.email` (`ALTER TABLE`, existing users keep `NULL`),
2. creates the unique index `idx_users_email` (only rows with an email are checked),
3. creates the `password_resets` table and its indexes,
4. leaves all existing users, passwords, schedules, overtime and logs unchanged.

Back up `data/shiftwise.db` before upgrading as a precaution. Then give existing accounts an email
address in **Employee Management → Edit → Email address** if they should use **Forgot password?**.
Self-registered accounts already have one.

## 4. Enable photo and PDF AI scanning

CSV and XLSX uploads work without any extra service. For PDF, PNG, JPG, JPEG and
WebP schedules, create a free Gemini API key in Google AI Studio
(https://aistudio.google.com/apikey) and set it on the server (never in frontend code):

```sh
export GEMINI_API_KEY=AIza...
export OCR_MODEL=gemini-3.5-flash-lite   # optional, this is the default
# export OCR_MAX_TOKENS=32000            # optional
# export OCR_THINKING_LEVEL=minimal      # optional
python3 server.py
```

Notes:

- Uploaded schedule contents, including employee names, are sent to Google's Gemini API and count against your Gemini API plan. The free tier has per-minute and per-day request limits.
- Without a key, PDF/image uploads fail with a clear "Photo and PDF reading is not set up" error. No fake data is generated.
- The app reads environment variables from the process and also loads `.env` from the project folder automatically when it exists (real environment variables win). See `.env.example` for the full list.
- Use **Test AI connection** on the admin upload or settings page to check that Gemini accepts the key and that the model is available.
- Pillow is optional. If installed, images larger than 3.5 MB are shrunk to fit before sending.

## 5. Enable password reset email (SMTP)

**Forgot password?** needs an SMTP server to send reset links. Without SMTP, no email is sent; the
page shows the generic "If an account exists..." message and the server log notes that SMTP is not
configured. Configure these environment variables (also in `.env.example`):

```sh
export SMTP_HOST=smtp.example.com            # for example smtp.gmail.com or your host's SMTP server
export SMTP_PORT=587                         # 587 uses STARTTLS; 465 uses SSL
export SMTP_USERNAME=no-reply@example.com
export SMTP_PASSWORD=your-smtp-app-password  # app password, never commit it
export SMTP_FROM=no-reply@example.com
export APP_BASE_URL=https://shiftwise.example.com   # public URL, no trailing slash
export SMTP_TLS=1                            # STARTTLS on by default
export SMTP_SSL=0                            # default on when SMTP_PORT=465
python3 server.py
```

- Use the app password / API key of your mail provider, not your main account password.
- `APP_BASE_URL` makes reset links point to your real site. Without it the app uses the request
  `Origin`/`Host` and `https` on WSGI; set it in production.
- Reset links expire after 30 minutes and work once. Tokens are stored only as SHA-256 hashes.
- **Development only:** when `SMTP_HOST` is not set and demo mode is on, the page shows the reset
  link with a **Development only** label. Outside demo mode, `SHIFTWISE_DEV_MAIL=1` enables that box
  for local testing; `SHIFTWISE_DEV_MAIL=0` turns it off in demo mode. Never enable it on a public server.

## 6. Deploy to PythonAnywhere (Python 3.12, WSGI)

1. Create a PythonAnywhere account and open **Files**. Create a folder, for example `/home/USERNAME/shiftwise`, and upload the application files (or let the GitHub Actions workflow upload them, see below). Exclude `data/`, `storage/` contents, `uploads/`, `.env` and `__pycache__`.
2. Open the **Web** tab, add a new web app with **Manual configuration** and Python 3.12.
3. Edit the WSGI configuration file for the app so it points to this project:

   ```python
   import os
   import sys

   path = "/home/USERNAME/shiftwise"
   if path not in sys.path:
       sys.path.insert(0, path)

   # First administrator, used once on an empty database. Remove after first sign-in.
   os.environ.setdefault("SHIFTWISE_ADMIN_USER", "owner")
   os.environ.setdefault("SHIFTWISE_ADMIN_PASSWORD", "use-a-long-unique-password")

   # Optional OCR:
   # os.environ.setdefault("GEMINI_API_KEY", "AIza...")
   # os.environ.setdefault("OCR_MODEL", "gemini-3.5-flash-lite")
   # os.environ.setdefault("OCR_MAX_TOKENS", "32000")

   # Password reset email (needed for Forgot password in production):
   # os.environ.setdefault("SMTP_HOST", "smtp.example.com")
   # os.environ.setdefault("SMTP_PORT", "587")
   # os.environ.setdefault("SMTP_USERNAME", "no-reply@example.com")
   # os.environ.setdefault("SMTP_PASSWORD", "your-smtp-app-password")
   # os.environ.setdefault("SMTP_FROM", "no-reply@example.com")
   # os.environ.setdefault("APP_BASE_URL", "https://USERNAME.pythonanywhere.com")

   from wsgi_app import application
   ```

   `wsgi_app.py` calls `db.init()` at import, which creates `data/shiftwise.db` and the storage folders if they do not exist. The WSGI entry point sends cookies with the `Secure` flag, and static files are served by the app itself (no separate static mapping is required).
4. Click **Reload**. Open `https://USERNAME.pythonanywhere.com`. Sign in with the bootstrap administrator, change the password, then remove the bootstrap variables from the WSGI file and reload.
5. Back up `data/shiftwise.db` and `storage/` together (for example with PythonAnywhere's file download or a scheduled task) so documents and signature PNGs stay with the database.

### Automated deploy from GitHub Actions

`.github/workflows/deploy.yml` runs all tests on Python 3.9 and 3.12, then on pushes to `main`
uploads `app/`, `public/`, `server.py` and `wsgi_app.py` via the PythonAnywhere Files API and reloads
the web app. Runtime data (`data/`, `storage/`, `uploads/`, `.env`) is never uploaded.

Configure in the GitHub repository:

- Secrets: `PYTHONANYWHERE_USERNAME`, `PYTHONANYWHERE_API_TOKEN` (from PythonAnywhere **Account → API token**), `PYTHONANYWHERE_DOMAIN` (for example `USERNAME.pythonanywhere.com`).
- Optional repository variables: `PYTHONANYWHERE_HOST` (`www.pythonanywhere.com` default; use `eu.pythonanywhere.com` for EU accounts) and `PYTHONANYWHERE_PATH` (default `shiftwise`, relative to `/home/USERNAME`).

The deploy script is `scripts/deploy_pythonanywhere.py` (standard library only). It stops with a
clear message when a secret is missing or an upload/reload fails. This workflow was syntax-checked
but not executed during packaging because no PythonAnywhere or GitHub credentials were available.

## 7. Run the tests

```sh
sh tests/run.sh
```

If Python is not found or `python3` is a broken alias (common in Windows Git Bash), choose the
interpreter explicitly:

```sh
PYTHON="/c/Users/you/AppData/Local/Programs/Python/Python313/python.exe" sh tests/run.sh
```

or run `python -m unittest discover -s tests -t . -v`. Tests use temporary databases and storage
folders and do not touch `data/shiftwise.db`. See `documentation/testing-documentation.md`.

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `python` opens the Microsoft Store or does nothing | Use `py` on Windows or set `PYTHON=/full/path/to/python` for `tests/run.sh`. |
| Port 8000 is busy | Use `python server.py --port 8080` or set `PORT`. |
| "Photo and PDF reading is not set up" | Set `GEMINI_API_KEY` in `.env` or the process environment and restart. CSV/XLSX still work without it. |
| "No accounts yet" on a fresh database | Set `SHIFTWISE_ADMIN_USER` and `SHIFTWISE_ADMIN_PASSWORD` (10+ characters), then restart. |
| Database or storage not writable | Check folder permissions for `data/` and `storage/`, or set `SHIFTWISE_DB` and `SHIFTWISE_STORAGE` to writable paths. |
| Login says "Too many attempts" | Wait 5 minutes after five failed attempts for that username from the same address. |
| Forgot password shows no email | Set `SMTP_HOST`, `SMTP_FROM` and `APP_BASE_URL` (see section 5) and restart. In demo mode without SMTP the page shows a Development only reset link instead. |
| "Too many requests" on register or forgot password | Limits are 10 registrations per hour and 5 recovery requests per 15 minutes per IP address. Wait and try again. |
| Reset link says invalid or expired | Links expire after 30 minutes and work once. Request a new link from **Forgot password?**. |
| Existing user cannot use Forgot password | Their account has no email yet. An administrator can add it in **Employee Management → Edit**. |
| Reset email link points to localhost | Set `APP_BASE_URL` to the public URL (for example `https://USERNAME.pythonanywhere.com`). |
| Admin sees an OCR warning | Expected when `GEMINI_API_KEY` is not set; CSV and XLSX uploads still work. |
| PythonAnywhere shows an import error | Check the WSGI file path and that `wsgi_app.py` sits in that folder; check the error log in the **Web** tab. |
