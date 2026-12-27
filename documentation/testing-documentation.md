# Testing Documentation

## How to run

```sh
sh tests/run.sh
```

`tests/run.sh` selects a working Python 3.9+ (`python3`, `python`, or `py`) and runs
`unittest discover -s tests -t . -v`. Override the interpreter with `PYTHON=/path/to/python` when
needed (for example on Windows Git Bash where `python3` can be a broken Windows Store alias).

Manual equivalent:

```sh
python -m unittest discover -s tests -t . -v
```

Tests create temporary SQLite databases and storage folders through `SHIFTWISE_DB` and
`SHIFTWISE_STORAGE`, so they do not touch the development database `data/shiftwise.db`.
The only external requirement is the Python standard library.

Latest run: **34 tests, all OK** (Python 3.13.17 on Windows, through `tests/run.sh`).

## Test files

### `tests/test_api.py` (3 tests, kept from stage 3)
| Test | What it checks |
|---|---|
| `Flow.test_flow` | Forced password change, employee blocked from admin endpoints, CSV upload with an unknown row and invalid cell, publish refusal then success, employee shifts, republish creating revision 2, CSRF rejection on logout. |
| `Overtime.test_overtime_and_salary` | Employee overtime request with the legacy `end` field, duplicate refused, employee cannot decide, manager approval with signature, unpriced approved overtime and total scheduled pay, approval notification. |
| `Reader.test_xlsx_and_missing_key` | XLSX serial date/time cell reading and the clear missing-key error for PDF reading. |

### `tests/test_auth.py` (13 tests)
| Class / test | What it checks |
|---|---|
| `TestRegistration.test_valid_registration_login_and_database` | Valid registration returns no password data; DB row has employee role, active, `must_change=0`, hashed password; duplicate username/email (case-insensitive) → 409; new account signs in and reaches employee pages but gets 403 on admin routes; registration logged without password. |
| `TestRegistration.test_registration_validation_and_role_safety` | Empty/blank/short/bad names, bad usernames, invalid/header-injection emails, password mismatch, weak passwords (short, missing case, missing digit, common, equal to username), SQL-injection names and sign-in attempts; `role` admin/manager/other/list/None rejected; malformed JSON; explicit employee role accepted. |
| `TestRegistration.test_admin_can_assign_and_change_email_for_recovery` | Admin creates an account with email, listing shows email and no password; invalid/duplicate emails rejected; public registration cannot reuse the email; admin updates/clears email and can use it for recovery. |
| `TestRegistration.test_registration_rate_limit` | Ten registration attempts from one IP return 400, the 11th returns 429 even with valid data; another IP is unaffected. |
| `TestPasswordReset.test_generic_response_hashed_token_and_demo_link` | Unknown email gets the neutral message with no token and no DB row; existing email gets the same message plus a clearly marked dev link; DB stores only the SHA-256 hash with 30-minute expiry; outside demo mode existing and unknown responses are identical; invalid emails → 400. |
| `TestPasswordReset.test_previous_tokens_replaced_and_invalid_tokens_rejected` | A new request invalidates earlier links; empty/modified/random/injection tokens fail check and reset with a generic error; wrong HTTP methods → 405. |
| `TestPasswordReset.test_full_reset_flow_single_use_and_old_password` | Weak/mismatched/same-as-old passwords fail without consuming the token; valid reset marks the token used, ends sessions, rejects the old password and accepts the new one; reusing the link fails; a newer request retires older active links. |
| `TestPasswordReset.test_expired_and_deactivated_account_tokens` | Expired token fails check and reset and leaves the password unchanged; deactivated account gets 403 and cannot sign in. |
| `TestPasswordReset.test_recovery_and_reset_rate_limits` | Five recovery requests per IP return 200, the 6th returns 429 even for another email; ten reset attempts per IP return 400, the 11th returns 429; another IP is unaffected. |
| `TestPasswordReset.test_smtp_delivery_and_link_from_email` | Uses a local plain SMTP receiver (`socketserver`) and env settings: email goes to the account address, From/Subject/body contain McShift branding, the reset link uses `APP_BASE_URL` (ignores a spoofed Origin/Host), mentions 30 minutes and ignore-if-not-requested; response has no dev link; the emailed token resets the password and sign-in works. |
| `TestPasswordReset.test_smtp_failure_keeps_generic_response` | A refused SMTP connection still returns the neutral response quickly, without a dev link, and the token stays hashed in the DB. |
| `TestBaseUrl.test_base_url_from_config_or_request` | `APP_BASE_URL` wins; Origin/Host/X-Forwarded-Proto are used safely; malformed host/origin values fall back to the local default. |
| `TestMigration.test_existing_database_is_migrated_without_data_loss` | A stage-3 database without `email` or `password_resets` is upgraded on `db.init()`: column and unique index added, old user kept, duplicate email blocked, table and index created, second start is idempotent. |

### `tests/test_features.py` (18 tests)
| Class / test | What it checks |
|---|---|
| `TestSecurity.test_unauth_static_and_headers` | Static allow-list and content types, `HEAD`, CSP and security headers, path traversal attempts return 404, unauthenticated API requests return 401, health payload. |
| `TestSecurity.test_login_rate_limit` | Five failed logins per IP+username return 401, the sixth returns 429 even with the right password, another IP is unaffected. |
| `TestSecurity.test_role_matrix` | Admin-only routes return 403 for employee and manager; manager and admin cannot submit overtime or request employee salary; employees cannot decide; admin cannot decide; employee only sees own shifts and overtime regardless of `user_id`; manager shift queries need a valid employee. |
| `TestSecurity.test_csrf_sessions_and_passwords` | Missing/wrong CSRF token rejected; forced password change blocks the app; password validation (wrong old, short, same); other sessions invalidated after change; logout CSRF and session end; profile validation; deactivation ends sessions and blocks login; reactivation restores login. |
| `TestSecurity.test_bad_json_and_oversized_requests` | Invalid JSON → 400, non-object JSON → 400, body above the JSON cap → 413, unknown API path → 404. |
| `TestAccountsAndSettings.test_account_management` | Account creation validation, duplicate username (case-insensitive) → 409, no password fields in listings, update name/role, admin cannot change own role or deactivate self, unknown account → 404, reset password validation and forced change, sessions ended on reset. |
| `TestAccountsAndSettings.test_profile_settings_logs_and_notes` | Profile rename, settings read for all roles and write for admin only, reminder lead-time bounds, organization name and announcement notifications (unchanged announcement not re-sent; clearing works), activity log entries and limit, notes mark-one/mark-all/unread counts. |
| `TestAccountsAndSettings.test_dashboards_per_role` | Employee/manager/admin dashboard shapes, cutoff choice by day, reminder created once per shift date. |
| `TestAdminBootstrap.test_first_admin_from_environment` | First administrator created from `SHIFTWISE_ADMIN_USER`/`SHIFTWISE_ADMIN_PASSWORD` on an empty schema, validation errors, forced change flag, never overwrites existing users, case-insensitive username uniqueness. |
| `TestScheduleWorkflow.test_parse_units` | Cell parsing for ranges, `to`, compact 24-hour times, overnight times, start-only, rest words, invalid strings; day normalization for several formats and range limits; row flagging for duplicates, unmatched, invalid cells; CSV errors for empty file, missing rows, bad dates and duplicate date columns. |
| `TestScheduleWorkflow.test_upload_publish_revise` | Upload with path in filename (sanitized), name matching, issue flags; publish refusals for unmatched, duplicate and invalid rows; publish counts; overnight and start-only shifts; `schedule_new` notification; drafts and publications; inline original document; second upload updates one day with revision counter, `revisions` row, `schedule_update` notification; revise published draft copies reviewed rows, publishes change, updates revision; unknown draft → 404. |
| `TestScheduleWorkflow.test_upload_validation` | Empty data, bad base64, file over 5 MB → 413, bad CSV header, duplicate header dates, header-only CSV, PDF/PNG/JPEG without key → "not set up" even with `.csv` extension, broken XLSX, binary garbage; real XLSX read directly with no OCR. |
| `TestOvertimeRules.test_overtime_validation_and_signed_approval` | Overtime input validation (date, no shift, missing end, reason, extension limits, gap limits); duplicate pending → 409; cancel rules and cross-employee cancel; reject needs remarks; rejected/cancelled requests allow a new request; approval needs password and valid PNG signature (several bad signatures rejected); approval record, PNG file bytes, SHA-256 and signature data URL; employee blocked from approvals; schedule changed after request blocks approval (409); salary excludes pending/rejected/cancelled and missing-end shifts; approved overtime unpriced without a rate; overtime rate prices approved hours with correct rounding. |
| `TestSalary.test_cutoff_boundaries` | Cutoffs for 31/30/29/28-day months (leap year 2028), invalid month/half, money rounding (`94.375` → `94.38`), overnight duration. |
| `TestSalary.test_salary_estimates_rates_and_monitor` | Half 1 and half 2 estimates for an employee with day, overnight, missing-end, rest, off-month and leap-day shifts; pending/rejected/cancelled exclusion; rate change effective mid-cutoff (hourly and overtime); unpriced overtime when no overtime rate; rate validation, replacement on same date, manager forbidden; admin monitor per-employee values, totals and rate history; employee-only salary endpoint; invalid periods → 400. |
| `TestReportsWsgi.test_reports_all_types_and_formats` | All 6 report types × CSV/XLSX/PDF return 200, attachment names, content types, CSV headers, XLSX zip structure and readable worksheet, PDF magic and EOF; non-admin → 403/401; invalid parameters → 400. |
| `TestReportsWsgi.test_wsgi_entry_point` | `wsgi_app.application` with fake environ: health, index, failed login, successful login with `Secure`/`HttpOnly`/`SameSite=Strict` cookie, authenticated `/api/me`, unauthenticated 401, unknown API 404, `Content-Length` present. |
| `TestReportsWsgi.test_live_http_server` | Real `ThreadingHTTPServer` + `server.Handler` on an ephemeral port: health, index, static JS, login cookie flags, authenticated `/api/me`, unauthenticated 401. |

## Browser verification performed on the live app

The app was run locally with `server.py --demo --port 8000` and exercised in the built-in browser
preview at 1440×900 during the original build. The screenshot files in `screenshots/` were later
replaced with captures of the McShift redesign (see the redesign pass below):

1. Admin sign-in and forced password change; admin dashboard rendered with OCR warning when no key is set (`01-admin-dashboard.png`).
2. CSV upload via file input → OCR review draft with unmatched/invalid/blank flags; invalid value `8am` flagged live; corrected; publish confirmation; published (`02-ocr-review.png`).
3. Employee Ana sign-in and forced password change; dashboard showing today's shift, estimate, upcoming days and reminder (`03-employee-dashboard.png`).
4. Daily, weekly and monthly schedule views, previous/next day, 12/24-hour toggle; missing end shown as `?` (`04-employee-calendar.png`).
5. Salary page showing 2nd cutoff, 8 h → `₱755.00`, missing-end warning, previous cutoff cards (`05-employee-salary.png`).
6. Overtime request creation from the employee form (2 h pending, reference `OT-2026-00001`) (`06-employee-overtime.png`).
7. Manager pending approvals list and review dialog (`07-manager-approvals.png`); signature drawn on the pad, password and remarks entered, approval succeeded; approval history row and signature image loaded (`08-manager-signature.png`).
8. Employee notifications show the approval; salary lists 2 h approved overtime as unpriced with the total unchanged.
9. Admin salary monitor shows per-employee and total estimates; rate history shows `94.375` (display updated to show `₱94.375` after the browser pass).
10. All 18 report downloads (6 types × CSV/XLSX/PDF) returned 200 with valid magic bytes.
11. Revision workflow in the admin UI: revise published draft, change a cell, publish; employee calendar shows "REVISED" and the new time, notification received, salary recalculated.
12. Manager employee-schedule view shows Ana's read-only calendar (`09-manager-employee-schedule.png`).

The rate display fix (`rateMoney` showing `₱94.375` instead of `₱94.38` on salary captions, line
items and rate history), the saved-reviewed-rows change for revisions, the CSV content type map and
the production first-admin bootstrap were added after the browser pass and were verified by the
automated tests, not re-checked visually in the browser.

### Create account and forgot password browser pass

After adding Create Account and Forgot Password, the updated app was run with
`server.py --demo --port 8000` and exercised in the browser preview:

1. **Sign In page:** the existing card, logo, colors, input styles, Sign In button and demo accounts
   box were kept. Only the **Forgot password?** link next to the Password label and
   **New to McShift? Create an account** below the button were added. Checked at 1440×900 and
   390×844; no horizontal overflow.
2. **Create account (`#/register`):** filled a new account. The eye button switched the input to
   text (`aria-pressed=true`); a weak password showed the low meter and checklist; a strong password
   showed "Strong" with all four rules checked; mismatched confirmation displayed "The two passwords
   do not match."; matching confirmation created the account and returned to Sign In with a success
   notice and the username filled in.
3. **New account sign-in:** the employee dashboard opened (empty schedule), and Profile showed the
   registered email. No script errors.
4. **Forgot password (`#/forgot`):** submitted the registered email; the neutral message and a
   clearly marked **Development only** box with the reset link appeared (no SMTP in demo mode, so no
   email was claimed as sent). The link opened `#/reset?token=...` with the new-password form, meter
   and checklist.
5. **Reset password:** mismatched confirmation showed an error; the matching strong password saved,
   returned to Sign In with "Your password was reset..." and the username prefilled. Sign-in with
   the old password failed ("Wrong username or password."); sign-in with the new password opened the
   employee dashboard.
6. **Reused link:** opening the already-used reset URL again showed "This reset link is invalid,
   expired or already used." with no password form.
7. **Console:** only expected 401 responses for `/api/me` before sign-in and for the deliberately
   wrong old password; no script errors.

The 390×844 pass used the Chromium desktop engine resized through the preview, not a physical phone.
The original screenshots 01–12 were replaced by the McShift redesign screenshots.

### McShift redesign and mobile pass

After the McShift rebrand and mobile-first redesign, the full automated suite was run again:
**34 tests, OK** (`tests/run.sh`, exit status 0). The rebranded checks now assert McShift text in the
served page, the report files and the password reset email.

Browser pass on `server.py --demo --port 8001` with a fresh temporary demo database
(Chromium desktop engine through the preview):

1. **Sign In page (1440×900 and 390×844):** McShift wordmark, headline "Manage Your Work. Track
   Your Progress.", description, four feature highlights (desktop), Sign In card, Forgot Password?
   and Create an account links. No demo account panel. No horizontal overflow. At 390 px the card
   is full-width with 48 px inputs and a 48 px Sign In button.
2. **Administrator:** sign-in with a temporary password forced a password change; the
   Administrator Dashboard loaded with the white sidebar and red active item. All ten pages
   (Dashboard, Schedule Upload, OCR Recognition, Schedule Management, Employee Management,
   Overtime Management, Salary Monitoring, Reports, Activity Logs, System Settings) loaded with no
   script error and no horizontal overflow at 1440 px.
3. **Schedule upload and matching:** a CSV schedule for Ana Demo, Ben Demo and Cara Demo was
   uploaded through the app API client. OCR Recognition matched all three names, reported
   `0 issue(s)`, and the Publish confirmation published 21 entries for 3 employees.
4. **Employee Management:** the table showed the new **Employment** column (Full-Time/Part-Time)
   separate from **Role**. Editing Ana Demo to Part-Time saved and showed `Part-Time` in the table
   and in her Profile ("Employment Type Part-Time") while her role stayed Employee.
5. **MIC (Manager in Charge):** signed in, opened the MIC Dashboard (pending, approved, rejected and
   employee counts), Pending Approvals, Overtime Records, Crew Schedule (read-only calendar),
   Approval History, Notifications and Settings. No overflow.
6. **Employee:** signed in as Ana; the Employee Dashboard showed today's shift, earnings estimate,
   working hours and overtime stats. My Work Schedule showed daily, weekly and monthly views; the
   month calendar displayed full shift times on two lines at 390 px. Earnings Overview, Overtime
   Requests, Notifications, Profile and Settings loaded.
7. **Overtime request and approval:** Ana submitted a 2-hour extension request (`OT-2026-00001`).
   The manager opened Pending Approvals, drew a signature on the pad, entered the password and
   chose **Sign & approve**. The toast "Request approved and signed. The employee was notified."
   appeared and the request left the pending list.
8. **Create Account:** on a 390×844 viewport the form accepted a new account and returned to
   Sign In with the success notice and the username prefilled.
9. **Mobile widths:** 320, 360, 375, 390, 414 and 430 px were checked on Sign In, Register, Forgot
   Password, Reset (invalid link), Employee Dashboard, My Work Schedule (daily, weekly, monthly),
   Earnings Overview, Overtime Requests, Profile, Settings, Administrator Dashboard, OCR
   Recognition, Employee Management, Salary Monitoring, Reports and System Settings. The page
   had no horizontal overflow at any width. Data tables rendered as stacked cards under 700 px;
   the OCR grid scrolled inside its own container. At 360 px the Add account modal opened as a
   bottom sheet (345 px wide, upper edge 62 px from the top, internal scroll). The mobile sidebar
   drawer opened at 275 px wide with 46 px navigation rows and a visible scrim.
10. **Console:** after navigation only expected 401 responses for `/api/me` before sign-in. No
    script errors.

Screenshots now in `screenshots/`: `01-login-desktop.png`, `02-admin-dashboard.png`,
`03-mic-dashboard.png`, `04-employee-dashboard-mobile.png`,
`05-employee-schedule-week-mobile.png`, `06-employee-management-mobile.png` and
`07-ocr-recognition.png`.

Limits of this pass: the full AI scan pipeline (image/PDF payload, structured tool schema, matching,
review statuses, duplicate 409, save/publish/revision, notifications and dashboard station/break)
is covered by `tests/test_ai_scan.py` using a local fake Gemini generateContent API via `OCR_API_URL`.
No real `GEMINI_API_KEY` was available, so a live call to Gemini with an actual schedule photo
was not run. The 5-step upload/review/publish screen and employee dashboard were exercised in the
local browser with the same fake AI service.

## Not verified / not covered

- **Real Gemini API call:** no `GEMINI_API_KEY` was available, so PDF/PNG/JPG/WebP reading against the live Gemini API was not executed. The request shape, base64 inline image and PDF parts, response schema, error mapping (400 key refused/401/403/404 model missing/429/500/unreachable/MAX_TOKENS) and missing-key path are tested against a local fake API; CSV and XLSX paths are tested directly. Set `GEMINI_API_KEY` on the server and upload one real printed schedule photo, or run `py scripts/live_ocr_test.py --expect tests/live_schedule_expectations.json`, to verify live recognition quality.
- **PythonAnywhere deploy workflow:** `.github/workflows/deploy.yml` and `.github/deploy_pythonanywhere.py` were not run against PythonAnywhere (no credentials). The WSGI entry point itself is covered with a synthetic environ, and the deploy script's URL/upload logic was not exercised live.
- **Email delivery:** SMTP sending was tested against a local in-process plain SMTP receiver and the connection-failure path; no real external provider, STARTTLS/SSL or authenticated login was tested because no credentials were available.
- **Optional extras:** Pillow image shrinking and Twilio SMS are not integrated. SMTP is now used only for password reset email; other notifications stay in-app.
- **Mobile viewport:** pages were checked at 320–430 px in resized Chromium (desktop engine); real-device touch scrolling and soft-keyboard behaviour were not tested.
- **Deployment database:** the additive migration was tested by `TestMigration` on a stage-3 style SQLite database, not on a copy of a real production database.

### OCR configuration and connection checks

Tests also cover `.env` loading (UTF-8, UTF-8 BOM, UTF-16, `export`, inline comments, empty environment variables filled from the file, non-empty environment variables winning), the `POST /api/ocr/test` admin-only connection check against the Gemini model endpoint (success, model not available, refused key, missing key, no key in the response), key-format state in settings, and automatic retry after a temporary service error. A live Gemini call and the three real photos still need a valid `GEMINI_API_KEY`; run `py scripts/live_ocr_test.py --expect tests/live_schedule_expectations.json` on the machine that holds the key.
