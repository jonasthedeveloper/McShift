# API Documentation

All application endpoints are under `/api/` and exchange JSON except binary downloads. The front
end and tests call the same `app/gateway.py` layer used by `server.py` and `wsgi_app.py`.

## Conventions

- **Requests:** `GET` has no body; `POST` sends a JSON object with `Content-Type: application/json`.
- **Session:** login sets the `sid` cookie (`HttpOnly; SameSite=Strict; Path=/`, plus `Secure` on WSGI). Send it with `Cookie: sid=...`.
- **CSRF:** every authenticated `POST` needs `X-CSRF-Token` equal to the `csrf` value from `GET /api/me`. Missing or wrong token → `403`.
- **Errors:** `{"error": "message"}` with an HTTP status. Common statuses: 400 validation, 401 not signed in, 403 role/CSRF/forced password change, 404 missing record, 409 conflict (duplicate request, changed schedule, already decided), 413 too large, 429 login rate limit, 500 unexpected error (generic message).
- **Forced password change:** after login with a temporary/reset password, only `/api/me`, `/api/logout`, `/api/password` and `/api/health` work until the password is changed.
- **Limits:** JSON body ≤ 8,000,000 bytes; uploaded files ≤ 5,000,000 bytes; five failed logins per IP and username per 5 minutes; registration 10 requests per IP per hour; password recovery 5 requests per IP per 15 minutes; password reset 10 requests per IP per 15 minutes. Exceeding a limit returns `429`.
- **Password policy:** registration and password reset require 10–128 characters with an uppercase letter, a lowercase letter and a number, and the password cannot equal the username or email address. Existing `/api/password` still requires 10+ characters.
- **Roles:** `employee`, `manager`, `admin`.

## Public endpoints

### GET /api/health
Returns `{"ok": true, "app": "SHIFTWISE", "version": "1.0.0", "demo": bool, "ocr": bool}`. `ocr` is true when `GEMINI_API_KEY` is set.

### POST /api/login
Body: `{"username": "...", "password": "..."}`. Returns `{"ok": true, "role": "..."}` and sets the session cookie. Wrong credentials → 401; deactivated account → 403; too many failures → 429.

### POST /api/register
Public (no session or CSRF token). Body: `{"name", "username", "email", "password", "confirm"}`. Creates an active **employee** account with `must_change=0`. Validation: full name 2–80 letters/spaces/dot/dash/apostrophe; username 3–32 `[A-Za-z0-9._-]`; valid email; password policy above; `password` must equal `confirm`. Duplicate username or email (case-insensitive) → `409`. Sending `role` other than `employee` (for example `admin` or `manager`) → `400`; public registration can never create a privileged account. Returns `{"ok": true, "id": n, "username": "...", "name": "...", "role": "employee", "message": "..."}`. No password or hash is returned.

### POST /api/forgot
Public. Body: `{"email": "..."}`. Invalid email format → `400`. For any valid email address the response is the same neutral message: `{"ok": true, "message": "If an account exists with that email address, password reset instructions will be sent."}`. For a matching active account it creates a random 32-byte URL-safe token, stores only its SHA-256 hash in `password_resets` with a 30-minute expiry, marks older unused tokens for that account as used, and sends a McShift reset email when SMTP is configured (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_TLS`/`SMTP_SSL`; link base from `APP_BASE_URL`). The reset link is `<base>/#/reset?token=<token>`.
- **Development only:** when SMTP is not configured and demo mode is active (or `SHIFTWISE_DEV_MAIL=1`), the response also includes `devResetUrl` and `devNote` so the link can be opened without email. It is never included when SMTP is configured or outside dev mode.
- SMTP failures are logged server-side without the token and do not change the generic response.

### GET /api/reset/check?token=...
Public. Returns `{"valid": true|false}`. A token is invalid when missing, unknown, expired after 30 minutes or already used.

### POST /api/reset
Public. Body: `{"token", "password", "confirm"}`. Checks the token (existence, expiry, unused), active account, password confirmation and password policy, and that the new password differs from the current one. On success: hashes the new password, sets `must_change=0`, marks all active reset tokens for the account as used, deletes all sessions for the account, logs the action and returns `{"ok": true, "username": "...", "message": "..."}`. Invalid/expired/reused token → `400` with a generic message; deactivated account → `403`; weak or mismatched password → `400`. A used link cannot be reused.

### GET /api/me
Authenticated. Returns `id`, `name`, `username`, `email`, `role`, `employment` (`Part-Time` or `Full-Time`; default `Full-Time`), `mustChange`, `csrf`, `unread`, `org`. `employment` is a classification only and does not change permissions.

### POST /api/logout
Authenticated + CSRF. Deletes the session and clears the cookie. Returns `{"ok": true}`.

### POST /api/password
Authenticated + CSRF. Body: `{"old": "...", "new": "..."}`. `new` needs 10+ characters and must differ from the old password. Keeps the current session and ends the user's other sessions. Allowed while `mustChange` is true.

## Dashboard

### GET /api/dashboard
Role-specific summary.

- **Employee:** `role`, `today`, `today_shift`, `next`, `upcoming` (next 14 days), `cutoff` (`month`, `half`, `label`), `salary` (same shape as `POST /api/salary`), `pending_requests`, `approved_requests`, `unread`, `notes` (latest 5), `announcement`. Also creates an upcoming-duty reminder when a published duty is within the configured lead time (one per shift date).
- **Manager:** `role`, `pending_count`, `pending` (latest 20), `approved_count`, `rejected_count`, `employees`, `recent_approvals` (latest 6), `unread`, `notes`, `announcement`.
- **POST `/api/ocr/test`** (admin only, CSRF): checks the configured key and model with the Gemini API (`GET /v1beta/models/{model}`) and returns `{"ok", "model", "models_seen", "model_listed", "message"}` or 400 with a clear error (missing key, refused key, model not available, unreachable, rate limited). The key is never returned or logged. Settings shows `ocr_key_state` so the admin page can warn about a key that does not start with `AIza` or `AQ.`.
- **Admin:** `role`, `employees_total`, `employees_active`, `managers`, `published_schedules`, `pending_reviews`, `pending_overtime`, `approved_overtime`, `rejected_overtime`, `ocr_configured`, `pending_drafts`, `recent_logs`, `unread`, `notes`.

## Accounts

### GET /api/employees
- Admin: all accounts with `id`, `username`, `name`, `email`, `role`, `employment`, `active`, `must_change`, `created`. No password data.
- Manager: active/inactive employee accounts only, with `id`, `username`, `name`, `active`.
- Employee: 403.

### POST /api/employees (admin)
Body: `{"username", "name", "password", "role", "email"?, "employment"?}`. Role must be `employee` or `manager`. Username 3–32 `[A-Za-z0-9._-]`; name 2+ characters; password 10+ characters; optional email must be valid and unique (case-insensitive, stored lowercase); optional `employment` must be `Part-Time` or `Full-Time` (default `Full-Time`, other values → `400`), stored as settings key `employment_<id>`. Duplicate username or email → 409. Returns `{"ok": true, "id": n}`. New accounts must change password at first sign-in.

### POST /api/employees/update (admin)
Body: `{"id", "name"?, "role"?, "active"?, "email"?, "employment"?}`. Role in `employee|manager|admin`. Optional `employment` must be `Part-Time` or `Full-Time` (invalid → `400`); it is a classification only and never changes permissions. Optional `email` sets or clears (empty string) the recovery email; invalid or duplicate email → 400/409. Admins cannot change their own role or deactivate themselves. Deactivation deletes the account's sessions. Returns `{"ok": true}`.

### POST /api/employees/reset (admin)
Body: `{"id", "password"}` (10+ characters). Sets a temporary password, forces a change at next sign-in and deletes the account's sessions. Returns `{"ok": true}`.

### POST /api/profile (any role)
Body: `{"name"}` (2+ characters, trimmed). Returns `{"ok": true, "name": "..."}`.

## Schedules

### GET /api/shifts
Returns published shifts ordered by date: rows with `day`, `start`, `end`, `off`, `station`, `break_minutes`, `break_text`, `revision`, `published_at`, plus `blocks`: the station assignments for that day in time order (`seq`, `start`, `end`, `station`, `station_name`, `break_minutes`, `break_text`). `station` joins the block codes with ` / `; one block is returned for a normal shift.
- Employee: own shifts; a `user_id` query value is ignored.
- Manager/admin: requires `user_id` (missing → 400, unknown → 404).
- Optional `from` and `to` filters (`YYYY-MM-DD`).

### GET /api/drafts (admin)
List of recent drafts: `id`, `filename`, `published`, `created`, `published_at`, `document_id`, `uploaded_by`, `published_by`, `reviewed_by`, `edited_by`, `reviewed_at`, `edited_at`, `employees`, `days`.

### POST /api/draft (admin)
Body: `{"id"}`. Returns draft detail: `id`, `filename`, `stations` (the active station dictionary `{code: name}` from the People Scheduler Stations Guide), `rows` with live `status` (`VERIFIED`, `NEEDS REVIEW`, `UNMATCHED`, `INVALID`), `issues`, `low_confidence`, `match_candidates`, `name_confidence`, `printed_hours`, and per-date `details`: `start`, `end`, `off`, `empty`, `station`, `station_name` (guide name or `UNKNOWN STATION`), `calculated_hours`, `blocks` (each with `start`, `end`, `station`, `station_name`, `raw`, `confidence`, `unclear`, `station_unclear`, `reviewed`), `break_minutes`, `break_text`, `confidence`, `unclear`, `station_unclear`, `reviewed`; plus `meta`, audit fields, `source`, `published`, `created`, `published_at`, `document_id`, `ocr`.

### POST /api/draft/cancel (admin)
Body: `{"id": draft_id}`. Deletes an unpublished draft so the upload is cancelled and nothing is published. Published drafts → 400 (use `/api/revise`). Returns `{"ok": true, "id": n}`.

### GET /api/stations (admin, manager)
Returns the station dictionary used for name lookup: `{"source": "People Scheduler Stations Guide - Combined", "stations": [{"code", "name", "area", "active", "source", "updated"}]}`. Seeded from the guide PDF on database init; the code printed on the schedule is kept exactly and a code not in the list is shown as `UNKNOWN STATION`.

### POST /api/stations (admin)
Body: `{"code": "GRINI", "name": "Grill Initiator", "area"?}`. Adds or updates one station in the dictionary without changing the OCR logic. Returns `{"ok": true, "stations": [...]}`.

### POST /api/draft/save (admin)
Body: `{"id": draft_id, "rows": [...same shape as publish rows...]}`. Validates and saves reviewed rows on an unpublished draft, records `edited_by`/`edited_at` and logs the action. Returns updated draft detail. Published or missing draft → 404.

### POST /api/upload (admin)
Body: `{"filename": "schedule.pdf", "data": "<base64>"}` plus optional `"allow_duplicate": true`. Reads CSV/XLSX directly; PDF/PNG/JPG/JPEG/WebP use Gemini structured AI extraction (`GEMINI_API_KEY`, `OCR_MODEL`, optional `OCR_MAX_TOKENS` and `OCR_THINKING_LEVEL`; missing key → 400 with a "not set up" message). File type is detected from bytes. Returns draft detail plus `"ocr": bool` (true for AI scans). Errors: empty/invalid base64/too large (413), unreadable content or AI service failure (400 with a clear message; no draft is saved). If the exact file bytes were uploaded before and `allow_duplicate` is not true, returns 409 with `{"error": "...", "duplicate": {"draft_id", "filename", "published", "created"}}`.

### POST /api/publish (admin)
Body: `{"id": draft_id, "rows": [{"user_id": n, "name": "...", "skip": false, "cells": {"YYYY-MM-DD": "09:00-17:00"}, "details": {"YYYY-MM-DD": {"station": "TS", "break_minutes": 30, "break_text": "30 min break", "confidence": 0.97, "unclear": false, "station_unclear": false, "reviewed": true}}}]}`. Every non-skipped row must map to a distinct active employee account; each cell must be `HH:MM-HH:MM` (overnight allowed), `HH:MM` (end not listed), or `OFF`/`RD`/rest words. For AI drafts, unresolved `NEEDS REVIEW`/`UNMATCHED`/`INVALID` rows, low-confidence or unclear cells, unclear stations, station codes not in the guide (unless the row/block is confirmed reviewed), a declared `printed_hours` value that differs from the calculated block hours by more than 30 minutes (unless the row is confirmed reviewed), missing end times and invalid breaks are rejected server-side; skipped rows and confirmed empty recognized cells are not published. Creates shifts with station/break fields and one `shift_blocks` row per station block (each with its own time-in, time-out, code and guide name), increments revisions, records changes (including old/new station and break), notifies affected employees, saves reviewed rows and audit fields, logs the action. Returns `{"published": n, "employees": n, "added": n, "updated": n}`. Already published → 404.

### POST /api/revise (admin)
Body: `{"id": draft_id}`. Copies the draft's stored (reviewed) rows into a new unpublished draft named `Revision of ...`. Returns draft detail.

### GET /api/publications (admin)
Publication history: `id`, `draft_id`, `filename`, `employees`, `entries`, `updates`, `created`, `published_by_name`.

### GET /api/revisions (admin)
Shift change history: `id`, `day`, `old_start`, `old_end`, `old_off`, `new_start`, `new_end`, `new_off`, `old_station`, `new_station`, `old_break`, `new_break`, `changed_at`, `employee_name`, `changed_by_name`.

### GET /api/document?draft_id=n (admin)
Returns the stored original upload inline (`Content-Disposition: inline; filename="..."`) with its stored content type.

## Overtime

### GET /api/overtime
Employee: own requests. Manager/admin: all requests. Rows include `id`, `ref`, `user_id`, `employee_name`/`name`, `username`, `day`, `start`, `old_end`, `ext_start`, `new_end`, `minutes`, `reason`, `status`, `remarks`, `manager_id`, `manager_name`, `signature`, `created`, `decided`.

### POST /api/overtime (employee)
Body: `{"day": "YYYY-MM-DD", "reason": "...", "ext_start"?: "HH:MM", "ext_end": "HH:MM"}`. `start` is accepted as an alias for `ext_start`; `end` as an alias for `ext_end`. `ext_start` defaults to the shift end. The date must have a published non-rest shift with start and end. Extension must start within 8 hours after shift end and last 1 minute to 8 hours; shift + gap + extension must be under 24 hours. One pending/approved request per date (409 otherwise). Notifies active managers. Returns `{"ok": true, "id": n, "ref": "OT-YYYY-NNNNN"}`.

### POST /api/cancel (employee)
Body: `{"id"}`. Cancels the caller's own pending request. Returns `{"ok": true}`; otherwise 404.

### POST /api/decide (manager only)
Body for approval: `{"id", "approve": true, "password": "...", "signature": "data:image/png;base64,...", "remarks"?: "..."}`.
Body for rejection: `{"id", "approve": false, "remarks": "reason"}` (remarks required).
Approval checks the manager's password, a PNG signature data URL (magic bytes validated, ≤ 300 KB), and that the employee's shift still matches the request's original start/end (409 if changed). Saves the PNG under `storage/signatures/`, records SHA-256, signer name, decision and remarks in `overtime_approvals`, notifies the employee and logs the action. Returns `{"ok": true, "status": "approved|rejected", "ref": "..."}`. Non-pending request → 404; admin → 403.

### GET /api/approvals
Manager/admin. Signed approval records joined with request and employee details, including `signature_sha`, `signature_path`, `manager_name`, `decision`, `remarks`, `ref`, `ext_minutes`, `created`, `day`, original shift, extension, `reason`, `request_status`, `signature`, `employee_name`.

## Salary and rates

### POST /api/salary (employee only)
Body: `{"month": "YYYY-MM", "half": 1|2}`. Returns:

| Field | Meaning |
|---|---|
| `month`, `half`, `from`, `to` | cutoff identity and bounds |
| `lines` | `{type: "Scheduled"|"Overtime", day, start, end, hours, rate, amount, ref?}`; `amount`/`rate` are null for unpriced overtime |
| `scheduled_hours`, `scheduled_pay` | published non-rest shifts with both times |
| `approved_overtime_hours` | all approved overtime hours in the cutoff |
| `priced_overtime_hours`, `overtime_pay` | approved hours with an overtime rate, and their pay |
| `unpriced` | approved hours with no overtime rate (not paid in the estimate) |
| `pending_overtime_hours` | pending hours, never counted |
| `missing` | dates with a start but no end time (not counted) |
| `has_overtime_rate`, `rate` | latest applicable rate (`hourly`, `overtime`, `effective`) near cutoff end |
| `total` | `scheduled_pay + overtime_pay`, rounded to centavos |
| `note` | estimate disclaimer |

### GET /api/salary/monitor?month=YYYY-MM&half=1|2 (admin)
Returns `month`, `half`, `from`, `to`, `employees` (`[{id, name, username, salary}]`), `totals` (`scheduled_hours`, `approved_overtime_hours`, `total`) and `rates`.

### GET /api/rates
Admin/manager. Rate history ordered newest effective date first: `id`, `effective`, `hourly`, `overtime`, `created`, `set_by_name`.

### POST /api/rate (admin)
Body: `{"effective": "YYYY-MM-DD", "hourly": "94.375", "overtime"?: "141.5625"}`. Values must be > 0 and < 10000; empty `overtime` means not set. Replaces any rate with the same effective date, logs the old and new values. Returns `{"ok": true, "rates": [...]}`.

## Notifications, settings and logs

### GET /api/notes
Returns the caller's notes newest first: `id`, `text`, `type`, `read`, `created`.

### POST /api/notes
Body `{}` marks all of the caller's notes read; `{"id": n}` marks one owned note read. Returns `{"ok": true, "unread": n}`.

### GET /api/settings
Any signed-in role. Returns `org_name`, `announcement`, `announcement_at`, `reminder_hours`, `ocr_configured`, `ocr_key_state` (`missing`, `configured` or `unusual`; the Gemini key usually starts with `AIza` or `AQ.`), `ocr_model` (default `gemini-3.5-flash-lite`), `demo`.

### POST /api/settings (admin)
Body: `{"org_name"?, "reminder_hours"?, "announcement"?}`. Reminder lead time 1–168 hours. A changed non-empty announcement sets `announcement_at`, notifies every active employee and manager with type `announcement`, and logs the action; clearing it empties `announcement_at`. Returns `{"ok": true, "settings": {...}}`.

### GET /api/logs?limit=n (admin)
Activity log newest first, limit 1–500 (default 300): `id`, `created`, `action`, `details`, `username`, `name`.

## Reports

### GET /api/report?type=...&format=...&month=YYYY-MM&half=1|2 (admin)
- `type`: `schedules`, `overtime`, `approved_overtime`, `salary`, `publications`, `activity`.
- `format`: `csv` (`text/csv; charset=utf-8`), `xlsx` (Excel workbook package), `pdf` (`application/pdf`).
- `month`/`half` apply to the salary report; defaults are the current month and cutoff.
- Response is an attachment named `shiftwise-<type>-<YYYY-MM-DD>.<format>`. Invalid type/format/period → 400; non-admin → 403.

## Static files

`GET /`, `/index.html`, `/style.css`, `/favicon.svg`, `/manifest.webmanifest`, `/js/core.js`,
`/js/employee.js`, `/js/work.js`, `/js/manager.js`, `/js/admin.js`, `/js/admin2.js`,
`/js/boot.js` are served from `public/` with the security headers. Any other non-API path returns
404; `HEAD` is supported for static files.
