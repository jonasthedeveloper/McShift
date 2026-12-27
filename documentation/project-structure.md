# Project Structure

```
SHIFTWISE-FINAL/
├── app/                          Python package: backend modules (standard library only)
│   ├── __init__.py
│   ├── accounts.py               Accounts: list/create/edit/deactivate/reset, own profile (optional email)
│   ├── auth.py                   Public auth routes: self-registration, forgot password, reset token check and reset
│   ├── dashboard.py              Role dashboards and upcoming-duty reminders
├── envfile.py                Optional .env loader (real environment variables win)
│   ├── db.py                     SQLite schema, migrations, defaults, demo data, first-admin bootstrap, password hashing, logging
│   ├── gateway.py                Shared request layer: static allow-list, sessions, CSRF, rate limit, routing, security headers
│   ├── http_util.py              Fail/need error helpers and binary Reply
│   ├── mailer.py                 SMTP reset email builder and sender (env: SMTP_*, APP_BASE_URL)
│   ├── notices.py                Notifications, system settings, announcements, activity log
│   ├── overtime.py               Overtime requests, cancellation, signed approval/rejection, approval records
│   ├── reader.py                 File-type sniffing, XLSX reader, Gemini structured AI scan, optional Pillow preprocess
│   ├── reports.py                Report data and CSV / XLSX / PDF writers
│   ├── salary.py                 Cutoffs, rate history, salary estimates, admin monitor
│   └── schedule.py               CSV parsing/validation, drafts, publish, revise, documents
├── public/                       Front end (plain HTML/CSS/JS, no build step)
│   ├── index.html                App shell, loads styles and scripts
│   ├── style.css                 Design system, components, calendar, modals, responsive rules
│   ├── favicon.svg               Logo icon
│   ├── manifest.webmanifest      Web app manifest
│   └── js/
│       ├── core.js               State, API client, formatting (12/24h, money, rate), icons, modals, tables, toasts
│       ├── employee.js           Employee dashboard, schedule views (shared renderer), salary, profile, shared settings page
│       ├── work.js               Employee overtime requests, notification list components
│       ├── manager.js            Manager dashboard, approvals, signature pad, records, schedules, approval history
│       ├── admin.js              Admin dashboard, upload, OCR review, schedule management, employee management
│       ├── admin2.js             Admin overtime, salary monitoring and rates, reports, logs, system settings
│       └── boot.js               Login, create account, forgot/reset password, forced password change, role layouts, navigation, hash router
├── scripts/
│   ├── backup_db.py              Consistent SQLite backup, with optional pruning
│   ├── init_db.py                Create or migrate the database safely
│   └── deploy_pythonanywhere.py   Upload app files through the PythonAnywhere Files API and reload
├── deploy/
│   └── pythonanywhere_wsgi.py    WSGI configuration template for PythonAnywhere
├── tests/
│   ├── __init__.py
│   ├── run.sh                    Portable test runner (finds Python 3.9+, honours PYTHON=...)
│   ├── test_api.py               Stage-3 baseline tests (flow, overtime/salary, XLSX/missing key)
│   ├── test_auth.py              Registration, forgot/reset password, SMTP delivery (local receiver), migration
│   └── test_features.py          Expanded tests: security, accounts, bootstrap, schedules, overtime, salary, reports, WSGI, live HTTP
├── documentation/
│   ├── system-architecture.md
│   ├── database-design.md
│   ├── api-documentation.md
│   ├── user-guide.md
│   ├── installation-guide.md
│   ├── testing-documentation.md
│   └── project-structure.md      This file
├── screenshots/                  Screenshots captured from the live app during the browser pass
├── storage/                      Runtime files (kept empty except .gitkeep in the package)
│   ├── documents/                Original uploaded schedule files (random names)
│   ├── signatures/               Approval signature PNGs (named by uuid)
│   └── processed/                Reserved folder created on start
├── uploads/                      Reserved folder (kept empty)
├── scripts/
│   ├── backup_db.py              Consistent SQLite backup, with optional pruning
│   ├── init_db.py                Create or migrate the database safely
│   └── deploy_pythonanywhere.py  Upload app files through the PythonAnywhere Files API and reload
├── deploy/
│   └── pythonanywhere_wsgi.py    WSGI configuration template for PythonAnywhere
├── .github/
│   └── workflows/deploy.yml      CI (tests on Python 3.9 and 3.12) and deploy on push to main
├── .env.example                  Example environment variables (no real secrets)
├── .gitignore                    Ignores data/, uploads, storage contents, .env, caches, zips
├── README.md                     Overview, quick start, OCR setup, deployment, docs index
├── sample_schedule.csv           Example CSV for the upload flow (Ana/Ben/Cara)
├── server.py                     Local ThreadingHTTPServer entry point (127.0.0.1, --demo, --port, PORT)
└── wsgi_app.py                   WSGI entry point for PythonAnywhere; exposes `application`, calls db.init(), Secure cookies
```

## Runtime files created when the app starts

| Path | Created by | Notes |
|---|---|---|
| `data/shiftwise.db` | `db.init()` | SQLite database, schema, default rate `94.375` effective 2000-01-01, default settings. |
| `storage/documents/` | `db.init()` / upload | Original schedule files, random UUID names. |
| `storage/signatures/` | `db.init()` / approval | Signature PNGs with SHA-256 recorded in `overtime_approvals`. |
| `storage/processed/` | `db.init()` | Reserved. |
| `uploads/` | Not used by code | Reserved folder in `.gitignore`. |

These are excluded from the ZIP so the delivered package never contains demo data or real uploads.

## Where to change things

| Task | File(s) |
|---|---|
| Add or change an API endpoint | Relevant module `route()` in `app/`, register nothing extra if it is an existing module; new module must be added to `gateway.MODULES`. |
| Add a static file | Put it in `public/` and add it to `gateway.STATIC` (the allow-list is explicit). |
| Change validation or parsing of schedule cells | `app/schedule.py` (`parse_cell`, `normalize_time`, `normalize_day`, `flag_rows`, `parse_csv`) and the front-end mirror `cellIsValid` in `public/js/core.js`. |
| Change OCR prompt, model or file sniffing | `app/reader.py`. |
| Change salary rules or rounding | `app/salary.py`; the front end only formats returned fields. |
| Change reports | `app/reports.py` (data selection, CSV/XLSX/PDF writers, file names). |
| Change navigation or role pages | `public/js/boot.js` (`PAGES`) and the page functions in the role JS files. |
| Change visual style | `public/style.css` (CSS variables at the top). |
| Change schema | `app/db.py` (`SCHEMA` plus additive entries in `MIGRATIONS` for existing databases). `users.email` and `password_resets` were added for registration and password recovery. |
| Change registration or password recovery | `app/auth.py` (validation, throttling, reset tokens) and `app/mailer.py` (SMTP email); screens are in `public/js/boot.js`. |
