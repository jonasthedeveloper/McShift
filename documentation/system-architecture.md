# System Architecture

McShift is a server-rendered JSON API with a single-page, hash-routed front end. It uses only the
Python standard library, SQLite and plain HTML/CSS/JavaScript. There is no Node, npm, bundler or
framework, and no build step.

## High-level view

```
Browser (public/index.html + plain JS/CSS)
   |  fetch(), same-origin cookie, X-CSRF-Token header on POST
   v
Entry point
   |- server.py      ThreadingHTTPServer on 127.0.0.1 (local development)
   `- wsgi_app.py    WSGI application (production, PythonAnywhere Python 3.12)
   |                 both adapt HTTP to app.gateway.handle(...)
   v
app/gateway.py  (shared request layer)
   |- static file map (index.html, style.css, favicon.svg, manifest, js/*.js)
   |- public auth routes: register, forgot password, reset token check, reset (no session)
   |- session cookie -> sessions table -> user row
   |- login rate limit, CSRF check, forced password change, active check
   |- route to feature modules
   `- security headers (CSP, X-Frame-Options, nosniff, no-store, Referrer-Policy)
   v
Feature modules (each exposes route(c, method, path, query, body, user, need))
   |- dashboard.py   role-specific dashboard summaries + upcoming-duty reminders
   |- accounts.py    employee accounts, role/active changes, resets, own profile
   |- schedule.py    upload, parsing/validation, drafts, publish, revise, documents
   |- overtime.py    requests, cancellation, signed approval/rejection, records
   |- salary.py      cutoffs, rate history, employee estimate, admin monitor
   |- notices.py     notifications, settings, announcements, activity log
   `- reports.py     report data + CSV/XLSX/PDF writers
   v
Public auth module (called by gateway before the session gate)
   `- auth.py        registration, forgot password, reset token check/reset, email validation, password policy, throttling

Support modules
   |- db.py          SQLite connection, schema, migrations, defaults, demo data, first admin
   |- mailer.py      SMTP reset email builder and sender (SMTP_* env, standard library smtplib)
   |- reader.py      file-type sniffing, XLSX reader, Gemini OCR call
   `- http_util.py   Fail/need error helpers and binary Reply
   v
SQLite: data/shiftwise.db          Files: storage/documents, storage/signatures
```

## Request lifecycle

1. `server.py` or `wsgi_app.py` reads the method, path, query string, headers and body (capped at 8 MB) and calls `gateway.handle(method, path, headers, raw, ip, secure)`.
2. `gateway.handle` serves static files from `public/` using an explicit allow-list; any other non-`/api/` path returns 404.
3. API requests are parsed as JSON objects, then a database connection is opened for the request.
4. The session cookie `sid` is looked up in `sessions`; expired sessions are rejected. The current user row is loaded (so role and active status changes take effect immediately).
5. `gateway.api` handles `/api/health`, the public auth routes (`/api/register`, `/api/forgot`, `/api/reset/check`, `/api/reset`) and `/api/login`, then requires a session for everything else. Every authenticated POST must carry `X-CSRF-Token` equal to the session's CSRF token (constant-time compare). Logout and password change are available before the forced-password-change gate; `/api/me` reports `mustChange`.
6. After the gates, the request is offered to each module in order; the first module that returns a value wins. Unknown API paths return 404.
7. Results are returned as JSON. Binary results use `http_util.Reply` (documents inline, reports as attachments).
8. Expected errors raise `Fail(code, message)` and become `{"error": message}` with the given status. Unexpected errors are logged and return a generic 500 message without internals.

## Front end

`public/index.html` loads seven classic scripts in order: `core.js`, `employee.js`, `work.js`,
`manager.js`, `admin.js`, `admin2.js`, `boot.js`. They share global state and functions (no modules
or bundler). `boot.js` holds the role-based page tables and a hash router; the shell renders a
sidebar (drawer on mobile), top bar with 12/24-hour toggle and notifications link, and a content
area. Everything is rendered with template strings; all server data is escaped with `esc()` before
insertion. CSP allows only same-origin scripts; no inline event handlers are used.

Reusable pieces in `core.js`: API client `call()`, `downloadUrl()`, toasts, modal and confirm
dialogs, `badge`, `emptyState`, `tableHtml`, pager helpers, formatting for 12/24-hour time, dates
and money (`money()` for amounts, `rateMoney()` for rates such as `₱94.375`).

The CSS in `public/style.css` is a mobile-first design system for the McShift brand. Base rules
target phones; `min-width` media queries add tablet and desktop layout. Tokens: primary red
`#DA291C`, accent yellow `#FFC72C`, white, soft background `#F7F7F8`, dark text `#242424` and
secondary text `#777777`. The sidebar is white with a red active indicator; cards are white with
subtle borders; primary buttons are red.

`enhanceTables()` in `core.js` adds a `data-label` to every table cell from its column header.
Below 700 px, `table-wrap.rtable` rows become stacked cards. The OCR Recognition table keeps a
horizontal scroll container instead. A `MutationObserver` on `#app` and `#modal-root` applies this
to tables that are rendered after an async page load. On phones the sidebar is an off-canvas drawer
opened from the top bar, and modals are bottom sheets. Existing page logic and API calls are
unchanged.

## Schedule workflow

1. `POST /api/upload` receives filename plus base64 content (max 5 MB).
2. `reader.read(raw, filename)` detects the type from magic bytes:
   - `%PDF-`, PNG, JPG, JPEG and WebP start bytes go to Gemini structured AI extraction (`GEMINI_API_KEY`, `OCR_MODEL`, optional `OCR_MAX_TOKENS` and `OCR_THINKING_LEVEL`) using a response schema (`responseMimeType: application/json`) that returns layout, dates, names, times, stations, breaks and OFF/RD/empty cells. Missing key or service failure gives a clear error and no draft, never a fake result. Pillow is optional for EXIF rotation, upscaling small images and contrast/sharpness preprocessing.
   - `PK` is treated as XLSX (first worksheet, shared strings, inline strings, serial dates and time fractions).
   - Other content must be UTF-8 CSV/text without NUL bytes.
3. `schedule.parse_csv` builds rows: list of `{name, user_id, cells}`. Employee names are matched case-insensitively and whitespace-normalized; ambiguous or missing matches stay unmatched. `flag_rows` adds issues: missing name, repeated name, no matching account, account matched twice, blank cell, `?` unclear cell, invalid cell format.
4. The original file is stored under `storage/documents/` with a random name and the draft is saved with its rows.
5. The admin reviews and edits rows in the OCR Review page. Invalid cells are highlighted live.
6. `POST /api/publish` re-validates every row: each row must map to a distinct active-or-inactive employee record, every cell must parse (`HH:MM-HH:MM`, `HH:MM` with end not listed, or `OFF`/`RD`/rest words). It then writes `shifts`, increments `revision` and inserts `revisions` for changed cells, inserts a `publications` row, saves the reviewed rows on the draft, notifies employees (`schedule_new` / `schedule_update`) and logs the action.
7. `POST /api/revise` copies a draft (its stored, reviewed rows) into a new unpublished draft named `Revision of ...`. Publishing it follows the same path.

A cell with only a start time is stored with `end = NULL`; salary estimates list such shifts as not
counted and never guess the missing time.

## Overtime workflow

Employees request an extension on a published shift with start/end times. Rules enforced on the
server: extension start within 8 hours after shift end, extension length 1 minute to 8 hours, shift +
gap + extension under 24 hours, one pending/approved request per employee and date (partial unique
index), and a reason is required. Managers with the manager role decide:

- **Approve:** manager password re-check plus a drawn signature sent as a PNG data URL (validated
  for PNG magic and size). The PNG is saved under `storage/signatures/` with its SHA-256; the
  approval record stores signer, decision, remarks, reference, extension minutes and fingerprint.
  If the employee's published shift changed since the request, approval is refused (409).
- **Reject:** remarks are required.

Both decisions notify the employee and write to the activity log. Admin accounts can view overtime
and records but cannot decide requests.

## Salary estimation

- Cutoffs: 1st–15th and 16th–last day of month (`salary.cutoff_bounds`, using `calendar.monthrange`, so leap years are handled).
- Scheduled shifts: published, non-rest shifts with both start and end; duration wraps past midnight. Pay is computed with `Decimal` using the hourly rate whose `effective` date is the latest on or before the shift date. The seeded default rate is PHP 94.375 per hour effective 2000-01-01.
- Approved overtime: grouped by overtime date and priced with the overtime rate effective on that date, if one is set. Without an overtime rate, hours are listed as unpriced and add PHP 0. Pending, rejected and cancelled requests are never counted as approved.
- Output separates scheduled hours/pay, approved overtime hours, priced hours, unpriced hours, pending hours, missing-end dates and total estimate, plus a note that it is an estimate and not official payroll.

`/api/salary` is employee-only (own data); `/api/salary/monitor` and `/api/rate` are admin-only; rate
history is visible to managers and administrators.

## Reports

`reports.py` reads live tables for six report types (`schedules`, `overtime`,
`approved_overtime`, `salary`, `publications`, `activity`) and writes:

- **CSV:** UTF-8 with BOM, CRLF rows, spreadsheet-safe quoting.
- **XLSX:** minimal OOXML workbook (content types, relationships, workbook, worksheet with inline strings) packaged with `zipfile`.
- **PDF:** minimal valid PDF 1.4 writer (Helvetica fonts, landscape A4, paginated table, footer with page numbers).

## Registration and password reset flows

- **Self-registration** (`POST /api/register`): validates full name, username, unique email (case-insensitive), password policy (10–128 characters, uppercase, lowercase, number) and matching confirmation on the server. Any requested `role` other than `employee` is refused. The new row is `role=employee`, `active=1`, `must_change=0`, with a PBKDF2 hash. Duplicate username/email → 409 (also guarded by unique indexes). The client opens the registration screen from `#/register` and returns to Sign In with a success notice after creation.
- **Forgot password** (`POST /api/forgot`): validates the email format, applies an IP throttle (5 per 15 minutes) and returns the same neutral message for every valid address. For a matching active account it invalidates earlier unused tokens, inserts a new `password_resets` row with `sha256(token)` and a 30-minute expiry, and emails `<APP_BASE_URL>/#/reset?token=<raw token>` through `app/mailer.py` when SMTP is configured. SMTP errors are logged without token or credentials. In demo mode (or with `SHIFTWISE_DEV_MAIL=1`) and no SMTP, the response includes the link with a clear development-only note; it never claims an email was sent.
- **Reset** (`GET /api/reset/check`, `POST /api/reset`): the token is looked up by its hash and must exist, be unused and unexpired. The new password must pass the policy, match confirmation and differ from the current password. Success updates the hash, sets `must_change=0`, marks all active reset rows for the user as used, deletes all sessions for the user and logs `Reset password`. Reusing, modifying or expiring a link fails with a generic 400.
- **Front end:** `#/register`, `#/forgot` and `#/reset?token=...` are handled by `authRoute()` in `boot.js` when no session exists; screens reuse the existing `.auth`, `.auth-brand`, `.auth-panel` and `.auth-card` styles. Registration and reset screens include show/hide password buttons, a strength meter and a live requirements checklist.

## Security summary

| Concern | Implementation |
|---|---|
| Passwords | PBKDF2-HMAC-SHA256, 310,000 iterations, random 16-byte salt, constant-time compare. Registration and password reset require 10–128 characters with uppercase, lowercase and a number; first sign-in and admin resets still force a change. |
| Registration | Employee role only (privileged roles cannot be self-assigned), server-side validation, unique username and email indexes, IP throttling (10 per hour), no password or hash in responses or logs. |
| Password reset tokens | 32-byte `secrets.token_urlsafe` token, only SHA-256 hash stored, 30-minute expiry, single use, older links replaced, all sessions deleted after reset, generic responses prevent account enumeration, IP throttling (recovery 5 per 15 minutes, reset 10 per 15 minutes), tokens never logged. |
| Reset email | SMTP over STARTTLS/SSL with credentials from environment variables only; `APP_BASE_URL` sets the public link base; demo-only link display requires demo mode or `SHIFTWISE_DEV_MAIL=1` and no SMTP. |
| Sessions | Random 32-byte URL-safe token in `sessions` with 8-hour expiry; `HttpOnly; SameSite=Strict; Path=/` cookie, plus `Secure` on WSGI. Deactivating an account or resetting a password deletes its sessions; changing a password keeps only the current session. |
| CSRF | Per-session random token returned by `/api/me`; every POST compares the `X-CSRF-Token` header with `hmac.compare_digest`. |
| Rate limiting | Five failed logins per IP + username in 5 minutes; registration 10 per IP per hour; password recovery 5 per IP per 15 minutes; password reset 10 per IP per 15 minutes. HTTP 429 when exceeded. In-process store. |
| Authorization | Role checks at the top of each route; employees can only read their own shifts, overtime, notifications and salary; managers read employee schedules and decide overtime; admin-only routes for uploads, publishing, accounts, rates, settings, reports and logs. |
| Uploads | 8 MB JSON cap, 5 MB file cap, file type from bytes, stored under random names, original served only to admins. |
| Headers | Strict Content-Security-Policy, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`. |
| SQL | Parameterized queries throughout; schema created with `IF NOT EXISTS` and additive migrations. |

## Deployment parity

Both entry points call the same `gateway.handle`, so routing, authentication, validation and error
handling are identical locally and in production. `wsgi_app.py` passes `secure=True` so cookies get
the `Secure` flag behind PythonAnywhere's HTTPS.
