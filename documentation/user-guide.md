# User Guide

McShift has three system roles: **Employee**, **MIC (Manager in Charge)** and **Administrator**.
Separately, each account has an employment type: **Part-Time** or **Full-Time**. The employment type
does not change what a person can see or do.

Everyone signs in with a username and password. A temporary or reset password must be changed at
first sign-in (10+ characters, different from the old one).

On a phone, tap the menu button in the top bar to open the navigation drawer. Data tables are shown
as cards that stack vertically. On the Sign In page, the demo account panel is no longer shown.

The Sign In page also has two links: **Forgot password?** (next to the Password label) and
**New to McShift? Create an account** (below the Sign In button).

## Create an account

1. On the Sign In page, choose **Create an account**.
2. Enter your full name (as printed on the schedule), a unique username, a unique email address, a
   password and the same password again.
3. The password needs 10–128 characters with an uppercase letter, a lowercase letter and a number.
   The strength meter and the checklist update as you type. Use the eye button to show or hide a
   password.
4. Choose **Create account**. You return to the Sign In page with a success message and your username
   filled in. Sign in with the password you chose.

New accounts are always **Employee** accounts. Public registration cannot create MIC (Manager in Charge) or
Administrator accounts — an administrator assigns those roles in **Employee Management**. A new
employee sees only their own pages (schedule, overtime, salary, notifications, profile, settings);
schedule data appears after an administrator matches and publishes a schedule.

## Forgot password

1. On the Sign In page, choose **Forgot password?**.
2. Enter the email address linked to your account and choose **Send reset link**. The same neutral
   message appears whether or not the address exists.
3. If the account exists, McShift emails a reset link that expires in 30 minutes and works once.
   Check your spam folder if it does not arrive.
4. Open the link, choose a new password (10–128 characters with uppercase, lowercase and a number)
   and confirm it. The page shows an error if the link is invalid, expired or already used.
5. After a successful reset you return to the Sign In page with a success message. Sign in with the
   new password. The old password no longer works, and other devices are signed out.

**Development without email:** in demo mode without SMTP settings, the page shows the reset link in a
clearly marked **Development only** box so the flow can be tested. Never use this on a public server.

The top bar has a **12-hour / 24-hour** time button and a **Notifications** link with an unread dot.
Clicking a calendar day opens its details. On phones and small tablets the sidebar becomes a drawer
opened with the menu button.

## Employees

### Dashboard
Shows today's duty (or "No duty published for today" / "Rest day"), the next upcoming duty and the
next few published days. Four cards summarize the current cutoff: estimated pay, scheduled hours,
approved overtime, and pending overtime requests. Notifications and any announcement from the
administrator appear below.

### My Schedule
Switch between **Daily**, **Weekly** and **Monthly** views:

- **Monthly:** calendar with a short chip for each day (`9:00a–5:00p`, `OFF`, `?` when the end time is not listed), a **REVISED** marker on changed entries, and monthly totals for duty days, rest days and scheduled hours. Use the arrows to move between months and **Today** to jump back.
- **Weekly:** seven day cards from Sunday to Saturday with the shift, hours or rest status.
- **Daily:** one large card for the selected day with time in, time out and scheduled hours, plus previous/next day arrows.

Only published schedules appear. A missing end time is shown as "End not listed" and is never guessed.

### Salary
Choose a month and cutoff (**1st–15th** or **16th–end of month**). The page shows:

- Estimated gross pay (with an "Estimate only" badge) and the cutoff dates.
- Regular scheduled hours and pay, approved overtime, unpriced approved overtime (if no overtime rate is set), pending overtime (never counted) and the total estimate.
- The configured hourly rate (for example `₱94.375`) and whether an overtime rate is set.
- A breakdown table of each scheduled shift and approved overtime entry with hours, rate and amount.
- Warnings for shifts with a missing end time and for unpriced or pending overtime.
- Cards for the two previous cutoffs; select one to open its breakdown.

The estimate uses published scheduled hours and approved overtime only. It is not attendance and
not official payroll; holiday pay, night differential, deductions and premiums are not invented.

### Overtime Requests
1. Choose a scheduled date with a start and end time.
2. The form shows the original shift, the extension start (defaults to the shift end) and a new end time, with a live calculation of additional hours and total shift length.
3. Enter a reason and submit. The request is saved as **Pending**, managers are notified, and a reference such as `OT-2026-00001` is assigned.
4. A pending request can be cancelled from the list. One pending or approved request is allowed per date.
5. The list shows each request with original shift, requested extension, hours, status, manager remarks and, for approved requests, the manager's signature.

Limits: the extension must start within 8 hours after the shift ends, last from 1 minute up to
8 hours, and the shift plus gap plus extension must be under 24 hours.

### Scan My Schedule
Employees can photograph or upload the complete printed schedule and extract only their own duty.
Choose **Scan My Schedule**, then **Take a Photo** or **Upload a Schedule** (JPG, JPEG, PNG or PDF, up to 5 MB,
multiple pages). The system reads the printed name, finds the row that matches the signed-in account and
shows only that employee's entries. Review the personal preview, edit incorrect values, rescan, cancel or
**Confirm and Submit**. Scans are saved as **PENDING_VERIFICATION** and do not change payroll until a
manager or administrator approves them. Only the signed-in employee's own scan history is visible.

### Notifications, Profile and Settings
- **Notifications:** filter All / Unread, mark one or all as read. Types include schedule published, schedule updated, upcoming-duty reminder, overtime submitted/approved/rejected, and announcements.
- **Profile:** view account details (username, email, role, employment type), view your display name and change it. Your role and employment type are managed by an administrator.
- **Settings:** switch 12/24-hour time, change your password (current password required; other sessions are signed out).

## Managers / MIC

### Dashboard
Counts of pending, approved and rejected requests, active employees, a short list of pending requests
with **Review & decide**, recent decisions and quick links.

### Pending Approvals
Every pending request shows the employee, date, reference, original shift, requested extension,
additional hours, submission time and reason. Choose **Review & decide** to open the decision dialog:

- **Approve:** draw a signature in the pad (Clear resets it), optionally add remarks, enter your password, then approve. The request must still match the employee's published shift; if the schedule changed, approval is refused and you should reject and ask for a new request.
- **Reject:** enter a reason and reject. Remarks are required.

Each approved request stores the signer name, time, remarks, extension minutes, signature SHA-256
fingerprint and the signature image under `storage/signatures/`. Employees are notified of the
decision.

### Overtime Records
Searchable table of all requests with status, decided-by, hours and a **Details** dialog showing the
full request, remarks and signature (if approved).

### Employee Schedules
Pick an employee to see their published schedule in daily, weekly or monthly view (read-only).
Employees only ever see their own schedule.

### Approval History
List of signed approval records. **Signature** opens the record: employee, duty date, decision,
additional hours, manager, decision time, remarks, signature fingerprint and the drawn signature.

### Notifications and Settings
Same as employees, plus overtime approval requests.

## Administrators

### Dashboard
Warns when OCR for photos/PDFs is not configured, shows account and schedule counts, pending
reviews, pending overtime, a list of unpublished drafts with **Review**, and recent activity.

### Schedule Upload
1. **Step 1 – Upload schedule:** Open **Schedule Upload** and choose one complete schedule file (CSV, XLSX, PDF, PNG, JPG or JPEG, up to 5 MB), or drop it on the drop zone. If the exact file was uploaded before, a warning shows the existing draft; choose to open it or upload again as a new revision draft.
2. **Step 2 – AI scanning:** CSV and XLSX are read directly. PDF/PNG/JPG/JPEG/WebP are analyzed by the Google Gemini API (requires `GEMINI_API_KEY` on the server) with a scanning progress indicator. Without a key or when the service is unavailable, you get a clear error and no draft is saved.
3. **Step 3 – Employee matching:** A printed name matches a real active employee account when it is the full name, a unique first name (for example MICHAEL matches Michael Santos), or the username. Trailing date codes such as 06/10 are ignored. Close names show a suggestion only and are marked **NEEDS REVIEW**. Unknown names are **UNMATCHED** and never create accounts or borrow another account. Similar names (for example JOS, JOSH, JOSHUA) are not merged automatically. A draft matches again when opened, so an account registered later still matches.
4. **Step 4 – Review & correction:** After an AI upload, if every row either matches a real account with clear values or matches no account at all, the schedule publishes immediately to the matched accounts and the unregistered names are skipped. If any row has a close-name suggestion, unclear value, unknown station, hour mismatch or repeated account, the whole file waits here. The review page shows the original file link, AI notes, status cards, totals (detected, validated, needing review, skipped) and one row per employee with name, status, match, declared hours, date cells with each station block, station guide name, break minutes, calculated working hours and confidence. Station codes are matched against the People Scheduler Stations Guide stored in the database: a code found in the guide shows its station name, a printed code that is not in the guide is kept as printed and shown as **UNKNOWN STATION** (for example GRINI is never treated as GRINIV or GRFINI). Click a suggested candidate, pick an account, correct the name/times/station/break, confirm unclear entries or tick **Skip row** for non-employee rows. **Save review progress** stores edits with your name and time. CSV and XLSX uploads always wait here for review.
5. **Step 5 – Publish:** For files that need review, **Publish Schedule** asks for confirmation, then writes shifts with station/break details and every station block to the matched employee accounts, shows them on each employee's dashboard, notifies employees and records who uploaded, reviewed, edited and published. **Cancel upload** deletes an unpublished draft without saving anything.

### OCR Review
The review page shows the source ("AI SCAN" or direct read), status summary (`VERIFIED`, `NEEDS REVIEW`, `UNMATCHED`, `INVALID`, skipped) and issues to check.
The table has one row per employee found in the file:

- **Name in document** (editable) and an **Employee account** selector to match or correct the account, with candidate buttons for close matches. Unmatched or duplicate rows are marked.
- Each date cell shows one row per station block: **time in**, **time out**, **station code**, the guide **station name** (or **UNKNOWN STATION**) and calculated hours. Separate blocks (for example TS early and LOBBY late) stay separate with their own times and stations, and the overall day uses the earliest start, latest end and joined codes (`TS / LOBBY`). Use **+ Station block** / **×** to add or remove a block, and edit the row's **Declared hrs** value to compare it with the calculated block hours.
- Blank cells, `?` marks, low confidence, unclear values/stations, invalid text, station codes outside the guide and declared vs calculated hour differences are highlighted live. A difference such as declared 6.0 vs calculated 5.0 (CHARLES: 18:00-23:00 GRINI) is kept as printed and flagged **NEEDS REVIEW**; it is never changed automatically.
- **Publish Schedule** refuses to publish while AI rows still need attention (unmatched account, unconfirmed close name, unclear/low-confidence cell, station code not in the guide, declared hours that do not match calculated hours, missing end time or invalid break). Confirming a row (or correcting the cell) accepts the reviewed values. After confirmation and publishing, shifts and station blocks are written, employees are notified and the publication is logged.
- **Create revision** copies this draft into a new draft ("Revision of ...") using the reviewed rows, so you can adjust entries and publish again. Changed entries increment their revision, record old/new station and break, and notify affected employees.

### Employee Scans
Review employee-submitted scans. Filter pending, approved or rejected. Each review shows the employee,
matched printed name, entries, comparison with the official schedule (**MATCHED**, **CONFLICT** or
**NO_OFFICIAL_SCHEDULE**) and an audit trail. Managers and administrators can approve, reject or correct
the entries. Approval writes the scanned entries into the official schedule as a revision. Employee scans
never change payroll until approved.

### Schedule Management
Three tabs:

- **Publications:** every publish event with draft, file, publisher, employees, entries, updates and time.
- **Uploads:** all drafts and their original files. Published uploads can be opened, inspected or revised; unpublished drafts can be reviewed.
- **Change History:** every changed shift cell with old and new values, employee, editor and time.

### Employee Management
Create employee or manager accounts (username, full name, temporary password, role, optional email
address), edit names, emails and roles, activate/deactivate accounts, and reset passwords.
Deactivated accounts cannot sign in and lose active sessions. You cannot change your own role or
deactivate yourself. Resetting a password forces a change at next sign-in. The email address is
optional and is used only for **Forgot password?**; it must be unique when set.

### Overtime Management
All overtime requests with search and status filters and a **Details** dialog. Administrators
monitor overtime but only managers/MIC accounts can approve or reject.

### Salary Monitoring
Pick a month and cutoff to see every active employee's scheduled hours and pay, approved overtime,
unpriced overtime, pending overtime (not counted) and total estimate, plus the all-employee totals.
Export the cutoff as CSV.

**Hourly rate settings:** set an effective date, hourly rate and optional overtime hourly rate. The
seeded rate is `94.375` per hour effective 2000-01-01; no overtime rate is set by default. Rate
changes apply from their effective date and are recorded in the rate history with who set them.
Leaving overtime empty keeps approved overtime unpriced; the app never invents a premium.

### Reports
Choose a report type and period:

- Employee Schedules
- Overtime Requests
- Approved Overtime Records
- Cutoff Salary Estimates (uses the selected month and cutoff)
- Schedule Publication History
- Activity Log

Download each as **CSV**, **Excel (XLSX)** or **PDF**. Files are generated from current database
records and named `shiftwise-<report>-<date>.<ext>`.

### Activity Logs
Searchable table of sign-ins, uploads, publications, revisions, account changes, rate changes,
overtime requests and decisions, settings changes and announcements.

### System Settings
- **Organization name** shown in reports and `/api/me`.
- **Reminder lead time** (1–168 hours) for upcoming-duty notifications.
- **Announcement** shown on dashboards and sent as a notification to active employees and managers; saving an unchanged announcement does not resend it; clearing it removes the dashboard banner.
- **OCR status** (Google Gemini), model name and **Test AI connection**.
- **Change your password** and time format.

## Demo accounts (development only)

With `server.py --demo`, the login page lists development accounts (`admin`, `manager`, `employee`,
`employee2`, `employee3`) with password `Demo-pass-2026`. Each must choose a new password at first
sign-in. Demo accounts have demo emails (`admin@shiftwise.demo`, `manager@shiftwise.demo`,
`ana@shiftwise.demo`, `ben@shiftwise.demo`, `cara@shiftwise.demo`). Never deploy a demo database.
