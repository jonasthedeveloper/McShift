# McShift – Employee Schedule & Workforce Management System

McShift is an employee schedule and workforce management system for shift-based teams.
Administrators upload a printed schedule (CSV, XLSX, PDF, PNG or JPG), review the
extracted entries, match names to employee accounts and publish. Employees see only
their own schedule, request overtime and check cutoff earnings estimates. MIC
(Manager in Charge) accounts approve or reject overtime with a drawn digital
signature. Every action is logged and every export is generated from real records.

- **Stack:** Python 3.9+ standard library only, SQLite, plain HTML/CSS/JS. No Node,
  npm, framework or build step.
- **Local server:** `server.py` (`ThreadingHTTPServer`, bound to `127.0.0.1`).
- **Production:** `wsgi_app.py` (WSGI, tested on Python 3.12 / PythonAnywhere). Both
  entry points use the same request layer, `app/gateway.py`.
- **Database:** `data/shiftwise.db` (created automatically).
- **System roles:** Employee, MIC (Manager in Charge), Administrator.
  **Employment type:** Part-Time or Full-Time. Employment type is a classification
  only and never changes permissions.
- **Brand:** McShift. Palette: primary red `#DA291C`, accent yellow `#FFC72C`, white,
  soft background `#F7F7F8`, dark text `#242424`, secondary text `#777777`.

## 1. Project overview

McShift is a single web application. There is no Node build step: the backend is
standard-library Python and the frontend is plain HTML, CSS and JavaScript loaded
by `public/index.html`. All requests go through `app/gateway.py`, which is shared
by the local server and the WSGI entry point. Data is stored in SQLite and uploaded
files are stored on disk under `storage/`.

## 2. System objectives

- Give employees a clear, mobile-friendly view of their own published schedule.
- Let administrators publish and revise schedules from uploaded CSV, XLSX, PDF, PNG
  and JPG files.
- Support overtime requests with manager approval, digital signature and a full
  approval record.
- Provide salary and overtime estimates per cutoff (1–15 and 16–end of month).
- Keep an activity log and export reports as CSV, XLSX or PDF.
- Work on phones, tablets and desktops without horizontal overflow.

## 3. Key features and functionalities

- **AI schedule scanning and review:** CSV, XLSX, PDF, PNG, JPG; 5 MB limit; file-type
  check by magic bytes. Photos and PDFs (including multi-page and hour-timeline
  schedules) are read by the Google Gemini API into structured JSON: employee
  names, dates, military-time start/end, overnight shifts, stations, breaks,
  OFF/RD and empty cells. A printed name matches a real active account by full
  name, unique first name (or username), with trailing date codes ignored; close
  names only suggest (`NEEDS REVIEW`), and similar names are never merged
  automatically. After an AI upload, rows that match a registered account and
  have clear values are published automatically to that account; names with no
  account are skipped. Any close match, unclear value, unknown station or hour
  mismatch keeps the whole file in review. Every row shows `VERIFIED`,
  `NEEDS REVIEW`, `UNMATCHED` or `INVALID` with confidence and issues. Drafts are
  matched again when opened, so an account registered later still matches.
  Each employee day can hold several separate station blocks (for example TS
  early and LOBBY late), each with its own time-in, time-out, code and guide
  name. Station codes are matched against the **People Scheduler Stations Guide
  - Combined** stored in the `stations` table: the printed code is kept, the
  guide name is filled in, and a code not in the guide becomes `UNKNOWN STATION`
  (GRINI is never treated as GRINIV or GRFINI). Declared hours (`Hrs`) are kept
  as printed and compared with the calculated block hours; a difference is
  flagged, never corrected automatically. Admins can correct names, times,
  station blocks and declared hours, confirm matches, add station codes to the
  dictionary, cancel an upload or skip rows before publishing. Nothing uncertain
  is published silently. CSV and XLSX uploads always wait for review and manual
  publish.
- **Duplicate protection, publishing and revisions:** exact duplicate uploads are
  detected by SHA-256 and return a 409 warning before any new draft is created.
  Publishing writes per-employee shifts with station/break data, records
  publication history and who uploaded, reviewed, edited and published, and
  notifies employees. Reviewed rows are saved on the draft; revisions preserve
  history and notify affected employees. Creating a revision copies a draft into
  a new draft.
- **Employee views:** dashboard with today's duty, upcoming days and reminders;
  daily, weekly and monthly schedule views; 12/24-hour toggle; notifications;
  profile and password settings. Employees only ever receive their own schedule
  data.
- **Overtime and digital signature:** employees request an extension against a
  published shift (up to 8 hours, within 8 hours after shift end, one active request
  per date). Managers approve with their password plus a drawn PNG signature, or
  reject with remarks. Approval records keep the signer name, time, remarks,
  signature fingerprint (SHA-256) and the PNG under `storage/signatures/`.
- **Salary estimates:** hourly rates with effective dates (initial rate PHP 94.375/hour).
  Cutoffs are the 1st–15th and 16th–end of month (leap years handled). Only
  published scheduled hours and **approved** overtime are counted; pending, rejected
  and cancelled requests are excluded. Overtime is priced only when the
  administrator sets a separate overtime rate; otherwise approved overtime is
  listed as "unpriced" and no premium is invented. Estimates are clearly labelled
  as not official payroll.
- **MIC (Manager in Charge):** dashboard, pending approvals, overtime records,
  read-only employee schedules, approval history with viewable signed records.
- **Administrator:** dashboard, upload, OCR review, schedule management, employee
  management (including optional email addresses for password recovery), overtime
  monitoring, salary monitoring, reports, activity logs, system settings
  (organization name, reminder lead time, announcement).
- **Create account and forgot password:** public self-registration creates employee
  accounts only (unique username and email, strong password); password recovery
  emails a single-use, 30-minute reset link stored only as a SHA-256 hash. In
  development/demo mode without SMTP the link is shown with a clear
  "Development only" label.
- **Reports:** six report types exported as CSV, XLSX or PDF using only the
  standard library. PDF is a minimal valid PDF writer; XLSX is a minimal valid
  workbook package.
- **Security:** PBKDF2-HMAC-SHA256 passwords, HttpOnly SameSite=Strict session
  cookies (Secure on WSGI), per-session CSRF header on every POST, rate limiting
  for login, registration, password recovery and reset, role checks on every
  endpoint, generic recovery responses (no account enumeration), single-use
  expiring reset tokens stored only as hashes, strict CSP, no-store caching, upload
  size limits, and database access through parameterized SQL.

## 4. User roles and permissions

| Role | What they can do |
|---|---|
| Employee | View own schedule (daily/weekly/monthly), request and cancel overtime, view salary estimates, manage profile and password. |
| MIC (Manager in Charge) | Everything an employee can do, plus view employee schedules read-only, approve/reject overtime with password and signature, view approval records. |
| Administrator | Everything an MIC can do, plus upload and publish schedules, manage employees and accounts, view all overtime and salary, run reports, change system settings, view activity logs. |

Employment type (Part-Time / Full-Time) is a classification only and never changes
permissions. Public registration creates Employee accounts only. Managers and
administrators are created in Employee Management.

## 5. Technology stack

- **Backend:** Python 3.9+ standard library only (HTTP server, SQLite, SMTP, email,
  zipfile, JSON, csv).
- **Frontend:** plain HTML, CSS and JavaScript; no build step.
- **Database:** SQLite (`data/shiftwise.db`).
- **Production host:** PythonAnywhere (WSGI, Python 3.12).
- **Optional services:** Google Gemini API (free tier available) for PDF/PNG/JPG OCR; any SMTP server for
  password reset email; Pillow to shrink large photos.

## 6. System architecture

```
Browser (public/index.html + JS)
        |
        v
app/gateway.py  (routing, static files, sessions, CSRF, rate limit, security headers)
        |
        +-- app/auth.py, accounts.py, schedule.py, overtime.py, salary.py,
        |   notices.py, reports.py, dashboard.py
        v
app/db.py  ->  SQLite (data/shiftwise.db)  +  storage/ (documents, signatures)
```

- `server.py` runs the same gateway locally with `ThreadingHTTPServer`.
- `wsgi_app.py` exposes `application` for PythonAnywhere and sets `secure=True`
  so session cookies get the `Secure` flag.
- `app/envfile.py` loads an optional `.env` file into the process environment;
  real environment variables always win.

## 7. Folder structure

```
SHIFTWISE/
├── app/                          Python package: backend modules (standard library only)
│   ├── __init__.py
│   ├── accounts.py               Accounts: list/create/edit/deactivate/reset, own profile (optional email)
│   ├── auth.py                   Public auth routes: self-registration, forgot password, reset token check and reset
│   ├── dashboard.py              Role dashboards and upcoming-duty reminders
│   ├── db.py                     SQLite schema, migrations, backups, demo data, first-admin bootstrap, password hashing, logging
│   ├── envfile.py                Optional .env loader (real environment variables win)
│   ├── gateway.py                Shared request layer: static allow-list, sessions, CSRF, rate limit, routing, security headers
│   ├── http_util.py              Fail/need error helpers and binary Reply
│   ├── mailer.py                 SMTP reset email builder and sender (env: SMTP_*, APP_BASE_URL)
│   ├── notices.py                Notifications, system settings, announcements, activity log
│   ├── overtime.py               Overtime requests, cancellation, signed approval/rejection, approval records
│   ├── reader.py                 File-type sniffing, XLSX reader, Gemini structured AI scan, optional Pillow preprocess
│   ├── reports.py                Report data and CSV / XLSX / PDF writers
│   ├── salary.py                 Cutoffs, rate history, salary estimates, admin monitor
│   └── schedule.py               AI/CSV parsing, employee matching, statuses, drafts, publish, revise, documents
├── public/                       Front end (plain HTML/CSS/JS, no build step)
│   ├── index.html                App shell, loads styles and scripts
│   ├── style.css                 Design system, components, calendar, modals, responsive rules
│   ├── favicon.svg               Logo icon
│   ├── manifest.webmanifest      Web app manifest
│   └── js/                       core, employee, work, manager, admin, admin2, boot
├── tests/                        unittest test suite (46 tests)
│   ├── run.sh                    Portable test runner (finds Python 3.9+, honours PYTHON=...)
│   └── test_*.py
├── scripts/                      Utility scripts
│   ├── backup_db.py              Consistent SQLite backup, with optional pruning
│   ├── init_db.py                Create or migrate the database safely
│   └── deploy_pythonanywhere.py  Upload app files through the PythonAnywhere Files API and reload
├── deploy/                       Deployment templates
│   └── pythonanywhere_wsgi.py    WSGI configuration template for PythonAnywhere
├── documentation/               Architecture, database, API, user and installation guides
├── .github/workflows/deploy.yml  Tests on Python 3.9 and 3.12, then deploy on push to main
├── .env.example                  Example environment variables (no real secrets)
├── .gitignore                   Ignores data/, storage contents, uploads, .env, caches, zips
├── README.md                     This file
├── sample_schedule.csv           Example CSV for the upload flow (Ana/Ben/Cara)
├── server.py                     Local ThreadingHTTPServer entry point (127.0.0.1, --demo, --port, PORT)
└── wsgi_app.py                   WSGI entry point for PythonAnywhere; exposes application, calls db.init(), Secure cookies
```

Runtime files created when the app starts (`data/shiftwise.db`, `storage/documents/`,
`storage/signatures/`, `storage/processed/`, `uploads/`) are excluded from Git.

## 8. Installation instructions

1. Unzip or clone the project and open the `SHIFTWISE` folder.
2. (Optional) Copy `.env.example` to `.env` and fill in values, or set environment
   variables in your shell.
3. Create the database and an administrator account:

   ```sh
   SHIFTWISE_ADMIN_USER=owner SHIFTWISE_ADMIN_PASSWORD='use-a-long-unique-password' python server.py
   ```

   On Windows PowerShell:

   ```powershell
   $env:SHIFTWISE_ADMIN_USER = "owner"
   $env:SHIFTWISE_ADMIN_PASSWORD = "use-a-long-unique-password"
   py server.py
   ```

4. Open `http://127.0.0.1:8000` and sign in with the bootstrap administrator.
5. Change the password when asked, then remove `SHIFTWISE_ADMIN_USER` and
   `SHIFTWISE_ADMIN_PASSWORD` from the environment and restart.
6. Create manager and employee accounts in Employee Management.

For a quick demo instead:

```sh
python server.py --demo
```

Demo accounts (password `Demo-pass-2026`, change forced at first sign-in):

| Role | Username |
|---|---|
| Administrator | `admin` |
| MIC (Manager in Charge) | `manager` |
| Employees | `employee` (Ana Demo), `employee2` (Ben Demo), `employee3` (Cara Demo) |

Try `sample_schedule.csv` with Schedule Upload as the administrator.

> Demo mode is for development only. Never deploy a database created with `--demo`.

## 9. Environment configuration

The app reads the process environment. It also loads `.env` from the project folder
automatically when it exists; real environment variables always win. See
`.env.example` for the full list.

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Enables AI schedule reading for PDF/JPG/JPEG/PNG/WebP through the Google Gemini API (server-side only). Get a free key from Google AI Studio (https://aistudio.google.com/apikey). Use **Test AI connection** on the admin upload or settings page to check the key and model. |
| `OCR_MODEL` | AI model name (default `gemini-3.5-flash-lite`: free tier, reads images and PDF, supports structured output). |
| `OCR_MAX_TOKENS` | Optional maximum output tokens for structured extraction (default `32000`). |
| `OCR_THINKING_LEVEL` | Optional Gemini thinking level: `minimal`, `low`, `medium` or `high`. Empty uses the model default. |
| `PORT` | Local server port (default `8000`; `--port` also works). |
| `SHIFTWISE_DB` | SQLite database path (default `data/shiftwise.db`). |
| `SHIFTWISE_STORAGE` | Folder for original documents and signatures (default `storage`). |
| `SHIFTWISE_ADMIN_USER` | Username for the first administrator on an empty database. |
| `SHIFTWISE_ADMIN_PASSWORD` | Password (10+ characters) for the first administrator. |
| `SMTP_HOST` | SMTP server for password reset email. When empty, no email is sent. |
| `SMTP_PORT` | SMTP port (default `587`; `465` enables implicit SSL). |
| `SMTP_USERNAME` | SMTP login name (optional for relays without auth). |
| `SMTP_PASSWORD` | SMTP password or app password. Never commit it. |
| `SMTP_FROM` | From address for reset email (defaults to `SMTP_USERNAME`). |
| `SMTP_TLS` | `1` (default) uses STARTTLS; `0` disables it for a plain local relay. |
| `SMTP_SSL` | `1` uses implicit SSL; default on when `SMTP_PORT=465`. |
| `APP_BASE_URL` | Public base URL used in reset links, e.g. `https://USERNAME.pythonanywhere.com`. |
| `SHIFTWISE_DEV_MAIL` | Development only: `1` returns the reset link in the API response when SMTP is not configured; `0` disables the dev link in demo mode. |

## 10. Database setup

The schema is created and migrated automatically by `db.init()` when the app starts.
On an empty database, set `SHIFTWISE_ADMIN_USER` and `SHIFTWISE_ADMIN_PASSWORD` before
the first start. The administrator account is created once and must change its
password at first sign-in.

To create or migrate the database without starting the server:

```sh
python scripts/init_db.py          # production
python scripts/init_db.py --demo   # development only
```

When an existing database needs schema changes, a backup is written to
`data/backups/` before the migration runs. Back up manually at any time:

```sh
python scripts/backup_db.py
python scripts/backup_db.py /path/to/backup.db --keep 10
```

Back up `data/shiftwise.db` and `storage/` together so documents and signature
PNGs stay with the database.

## 11. Local development instructions

```sh
cd SHIFTWISE
python server.py --demo          # demo data and accounts
# or
python server.py                 # empty database, use SHIFTWISE_ADMIN_* for first admin
```

Run the tests:

```sh
sh tests/run.sh
```

`tests/run.sh` finds Python 3.9+, or set `PYTHON=/path/to/python` (useful on Windows
Git Bash). Manual equivalent:

```sh
python -m unittest discover -s tests -t . -v
```

There are 41 tests across `tests/test_api.py`, `tests/test_features.py`,
`tests/test_auth.py` and `tests/test_deploy.py`.

## 12. PythonAnywhere deployment instructions

1. Create a PythonAnywhere account and a project folder, for example
   `/home/USERNAME/shiftwise`.
2. Upload the application files. The GitHub Actions workflow does this
   automatically; for a manual upload exclude `data/`, `storage/` contents,
   `uploads/`, `.env` and `__pycache__`.
3. Open the Web tab, add a new web app with Manual configuration and Python 3.12.
4. Edit the WSGI configuration file using `deploy/pythonanywhere_wsgi.py` as a
   template. Replace `USERNAME` and set the environment variables there or in a
   `.env` file inside the project folder (`chmod 600`).
5. Click Reload. Open `https://USERNAME.pythonanywhere.com`. Sign in with the
   bootstrap administrator, change the password, then remove the bootstrap
   variables from the WSGI file and reload.
6. Back up `data/shiftwise.db` and `storage/` together.

Automated deploy from GitHub Actions: `.github/workflows/deploy.yml` runs all
tests on Python 3.9 and 3.12, then on pushes to `main` uploads `app/`, `public/`,
`server.py` and `wsgi_app.py` through the PythonAnywhere Files API and reloads
the web app. Runtime data (`data/`, `storage/`, `uploads/`, `.env`) is never
uploaded.

Configure in the GitHub repository:

- Secrets: `PYTHONANYWHERE_USERNAME`, `PYTHONANYWHERE_API_TOKEN` (from
  PythonAnywhere Account → API token), `PYTHONANYWHERE_DOMAIN`
  (for example `USERNAME.pythonanywhere.com`).
- Optional repository variables: `PYTHONANYWHERE_HOST` (`www.pythonanywhere.com`
  default; use `eu.pythonanywhere.com` for EU accounts) and
  `PYTHONANYWHERE_PATH` (default `shiftwise`, relative to `/home/USERNAME`).

Notes for PythonAnywhere:

- `wsgi_app.py` calls `db.init()` on import, so the database and storage folders
  are created on first import.
- Session cookies get the `Secure` flag because WSGI sets `secure=True`.
- Static files are served by the app itself; no separate static mapping is
  required.
- Outbound internet on free accounts is restricted to whitelisted hosts. Add
  `generativelanguage.googleapis.com` (Gemini API) to the PythonAnywhere allow
  list, or use a paid account. External SMTP may also need whitelisting.

## 13. GitHub update instructions

When you make changes locally:

1. Run the tests: `sh tests/run.sh`.
2. Commit the updated source code with a clear message.
3. Push the changes to `main` on GitHub.
4. On PythonAnywhere, pull the latest changes (or let GitHub Actions upload them).
5. Install any newly required dependencies.
6. Run `python scripts/init_db.py` if the schema changed.
7. Reload the PythonAnywhere web application.
8. Verify that the updated version works.

If the GitHub Actions secrets are configured, pushing to `main` runs the tests and
deploys automatically.

## 14. Troubleshooting guide

| Symptom | Fix |
|---|---|
| `python` opens the Microsoft Store or does nothing | Use `py` on Windows or set `PYTHON=/full/path/to/python` for `tests/run.sh`. |
| Port 8000 is busy | Use `python server.py --port 8080` or set `PORT`. |
| "Photo and PDF reading is not set up" | Set `GEMINI_API_KEY` in `.env` or the process environment and restart. CSV/XLSX still work without it. |
| "No accounts yet" on a fresh database | Set `SHIFTWISE_ADMIN_USER` and `SHIFTWISE_ADMIN_PASSWORD` (10+ characters), then restart. |
| Database or storage not writable | Check folder permissions for `data/` and `storage/`, or set `SHIFTWISE_DB` and `SHIFTWISE_STORAGE` to writable paths. |
| Login says "Too many attempts" | Wait 5 minutes after five failed attempts for that username from the same address. |
| Forgot password shows no email | Set `SMTP_HOST`, `SMTP_FROM` and `APP_BASE_URL` and restart. In demo mode without SMTP the page shows a Development only reset link instead. |
| "Too many requests" on register or forgot password | Limits are 10 registrations per hour and 5 recovery requests per 15 minutes per IP address. Wait and try again. |
| Reset link says invalid or expired | Links expire after 30 minutes and work once. Request a new link from Forgot password?. |
| Existing user cannot use Forgot password | Their account has no email yet. An administrator can add it in Employee Management → Edit. |
| Reset email link points to localhost | Set `APP_BASE_URL` to the public URL (for example `https://USERNAME.pythonanywhere.com`). |
| Admin sees an OCR warning | Expected when `GEMINI_API_KEY` is not set; CSV and XLSX uploads still work. |
| "Could not read the file" or AI service error | Check `GEMINI_API_KEY`, `OCR_MODEL`, that the key is active and restricted to the Gemini API, and the server's network access to `generativelanguage.googleapis.com`; no draft is saved on failure. |
| Duplicate upload warning (409) | The exact file was uploaded before. Open the existing draft, or confirm "Upload anyway" to create a new revision draft. |
| PythonAnywhere shows an import error | Check the WSGI file path and that `wsgi_app.py` sits in that folder; check the error log in the Web tab. |
| Database migration needs a backup | `db.init()` writes one to `data/backups/` automatically; run `python scripts/backup_db.py` first if you want a manual copy. |

## Design and responsive layout

- **Identity:** an original McShift wordmark and mark (a red tile with schedule lines and a small yellow clock). Red is used for primary actions, active navigation and selected states; yellow is used for small status highlights.
- **Mobile-first CSS:** `public/style.css` starts with phone layouts and adds tablet and desktop layout at `min-width` breakpoints (360, 480, 600, 640, 700, 760, 900, 960, 1000, 1080, 1120 and 1200 px).
- **Mobile shell:** compact top bar with menu button, McShift mark and page title; off-canvas sidebar that keeps every role page; 46 px navigation rows; 44–48 px buttons and inputs; 16 px input text.
- **Tables:** data tables become stacked cards below 700 px. Each cell gets a label from its column header. The OCR Recognition grid keeps horizontal scrolling inside its card.
- **Forms and modals:** full-width fields, bottom-sheet modals that scroll inside the sheet, and a touch-friendly signature pad.
- **Auth screens:** the Sign In, Create Account, Forgot Password and Reset Password pages use one split-screen layout on desktop and a single-column layout on phones.

## Screenshots from the live app

| | |
|---|---|
| ![McShift Sign In](screenshots/01-login-desktop.png) | ![Administrator Dashboard](screenshots/02-admin-dashboard.png) |
| Sign In page (1440 px) | Administrator Dashboard |
| ![MIC Dashboard](screenshots/03-mic-dashboard.png) | ![OCR Recognition](screenshots/07-ocr-recognition.png) |
| MIC Dashboard | OCR Recognition review |
| ![Employee Dashboard on mobile](screenshots/04-employee-dashboard-mobile.png) | ![My Work Schedule on mobile](screenshots/05-employee-schedule-week-mobile.png) |
| Employee Dashboard (390 px) | My Work Schedule – weekly view (390 px) |
| ![Employee Management on mobile](screenshots/06-employee-management-mobile.png) | |
| Employee Management cards (390 px) | |

## Create account and password reset

- **Create an account** on the Sign In page registers a new **employee** account (full
  name, unique username, unique email, strong password with confirmation). Public
  registration cannot choose a privileged role; managers and administrators are
  created only in Employee Management. The new account can sign in immediately and
  sees only its own (initially empty) schedule, overtime and salary pages.
- **Forgot password?** on the Sign In page takes an email address and always answers
  with the same neutral message. For a matching active account it creates a random
  reset token, stores only its SHA-256 hash in `password_resets` (valid for 30
  minutes, single use), replaces older links for that account, and sends a branded
  email with the reset link when SMTP is configured.

### Email configuration (SMTP)

Set these environment variables (see `.env.example`):

```sh
export SMTP_HOST=smtp.example.com          # SMTP server
export SMTP_PORT=587                       # 587 with STARTTLS, or 465 with SSL
export SMTP_USERNAME=no-reply@example.com  # SMTP login (optional if the relay needs none)
export SMTP_PASSWORD=your-app-password     # use an app password, never commit it
export SMTP_FROM=no-reply@example.com      # From address (defaults to SMTP_USERNAME)
export APP_BASE_URL=https://USERNAME.pythonanywhere.com   # public URL used in reset links
export SMTP_TLS=1                          # STARTTLS (set 0 only for a plain local relay)
export SMTP_SSL=0                          # implicit SSL (default on when SMTP_PORT=465)
```

- `APP_BASE_URL` must be your real public URL in production so reset links never
  point to localhost. Without it the app uses the request `Host` (and `https` on
  WSGI).
- Never put SMTP credentials in frontend code, the repository or the database. They
  are read from the process environment at send time and never logged.
- **Development without SMTP:** when `SMTP_HOST` is not set, demo mode (`--demo`)
  shows the reset link on the page inside a clearly marked **Development only** box
  instead of pretending an email was sent. `SHIFTWISE_DEV_MAIL=1` enables the same
  box outside demo mode; `SHIFTWISE_DEV_MAIL=0` disables it in demo mode. Default
  for non-demo production: no email, no link shown, generic response only (check
  the server log for a "SMTP is not configured" note).
- **Demo accounts** get demo emails: `admin@shiftwise.demo`, `manager@shiftwise.demo`,
  `ana@shiftwise.demo`, `ben@shiftwise.demo`, `cara@shiftwise.demo`.

### Database update for existing installations

The schema update runs automatically when the app starts (`db.init()` in `server.py`
and `wsgi_app.py`). It is additive and keeps all existing rows:

1. `users` gets an `email` column (nullable, case-insensitive unique when set);
   existing accounts and passwords are untouched.
2. A new `password_resets` table stores `id`, `user_id`, `token_hash`,
   `expires_at`, `used_at`, `created_at` with a foreign key to `users(id)` and
   indexes on `user_id, used_at` and the unique `token_hash`.
3. Existing databases get the new column through `ALTER TABLE`; a backup is written
   to `data/backups/` first.

Existing accounts have no email until an administrator adds one in Employee
Management (Edit account → Email address). Users can also see their email on the
Profile page. New self-registered accounts already have one.

## Photo and PDF reading (AI scanning)

CSV and XLSX schedules work with no extra configuration. PDF, PNG, JPG, JPEG and
WebP schedules are read through the Google Gemini API when `GEMINI_API_KEY` is
set on the server (or in the project `.env` file). Get a free key from Google AI
Studio (https://aistudio.google.com/apikey):

```sh
export GEMINI_API_KEY=AIza...
export OCR_MODEL=gemini-3.5-flash-lite   # optional, this is the default
# export OCR_MAX_TOKENS=32000            # optional
# export OCR_THINKING_LEVEL=minimal      # optional
python server.py
```

- The AI reads the document structure (date-column tables or 0–23 hour timelines,
  including multi-page PDFs) and returns validated structured JSON through the
  Gemini response schema: layout, dates, names, start/end times, stations,
  breaks, OFF/RD/empty cells, confidence and unclear flags.
- Employee names are matched to active employee accounts by ID. A unique full
  name, first name (for multi-word account names) or username matches
  automatically; close names are suggestions only; unknown names are never
  assigned or auto-created. Similar names such as JOS, JOSH and JOSHUA stay
  separate.
- After an AI upload, a file auto-publishes when every row either matches a real
  active account with clear values or matches no account at all (those rows are
  skipped). Any close-name suggestion, unclear/low-confidence value, unknown
  station, hour mismatch or repeated account keeps the whole file as a draft.
- The review preview shows statuses (`VERIFIED`, `NEEDS REVIEW`, `UNMATCHED`,
  `INVALID`), confidence and issues. Publish is refused server-side while an AI
  row still has unresolved uncertainty. Opening a draft matches rows again
  against current accounts.
- If the key is missing or the AI service is unavailable, uploads return a clear
  error and no draft is saved; no fake results are produced.
- Uploaded schedule contents (including names) are sent to Google's Gemini API
  and count against your Gemini API plan (the free tier has per-minute and
  per-day request limits). The key is read on the server only and never sent to
  the browser.
- The upload type comes from the file bytes, never the extension.
- Pillow is optional (`pip install pillow`); when installed, photos are rotated by
  EXIF, upscaled when small, contrast-enhanced and sharpened before upload.
- Exact duplicate files are detected by SHA-256; re-uploading warns first and can
  create a new revision draft only after confirmation.
- The real OCR call against Gemini is run with
  `py scripts/live_ocr_test.py --expect tests/live_schedule_expectations.json`
  once `GEMINI_API_KEY` is set on the machine. It is never run with a fake key.

## Notes and limits

- Salary figures are estimates from published schedules and approved overtime. They
  are not attendance records and not official payroll; holiday pay, night
  differential, deductions and premiums are not invented.
- SMTP is used for password reset emails only; other notifications stay in-app. SMS
  (Twilio) is not integrated. Password reset email delivery was tested against a
  local test SMTP receiver, not a live external mail provider.
- The earlier brief contained some salon-specific names (`data/salon.db`,
  `core.js/booking.js/chat.js`, Blonde Majestic Ladies Salon). McShift keeps its
  own identity, `data/shiftwise.db` and McShift JS filenames.

## Documentation

- [System architecture](documentation/system-architecture.md)
- [Database design](documentation/database-design.md)
- [API documentation](documentation/api-documentation.md)
- [User guide](documentation/user-guide.md)
- [Installation guide](documentation/installation-guide.md)
- [Testing documentation](documentation/testing-documentation.md)
- [Project structure](documentation/project-structure.md)

## Live deployment

- **Live application:** https://jonas2026.pythonanywhere.com
- **GitHub repository:** https://github.com/jonasthedeveloper/McShift
- **PythonAnywhere domain:** jonas2026.pythonanywhere.com
