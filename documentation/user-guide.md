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
1. Open **Schedule Upload** and choose a schedule file (CSV, XLSX, PDF, PNG or JPG, up to 5 MB), or drop it on the drop zone.
2. CSV and XLSX are read directly. PDF/PNG/JPG are read through OCR and require `ANTHROPIC_API_KEY` on the server; without it you get a clear error and no draft.
3. After reading, the app opens **OCR Review** for the new draft. The original file is stored and can be opened from the review page.

### OCR Review
The review page shows the source ("READ DIRECTLY" or "OCR") and a counter of entries to check.
The table has one row per employee found in the file:

- **Name in file** and an **Employee account** selector to match or correct the account. Unmatched or duplicate rows are marked.
- One editable cell per date. Accepted values: `HH:MM-HH:MM` (24-hour), `HH:MM` when the end time is not printed, or `OFF`/`RD`/rest words. Blank cells, `?` marks and invalid text such as `8am` are highlighted live with the exact issue.
- **Publish schedule** refuses to publish until every row is matched to a unique account and every cell is valid. After confirmation, shifts are written, employees are notified, the publication is logged, and a revision number is tracked for changed entries.
- **Create revision** copies this draft into a new draft ("Revision of ...") using the reviewed rows, so you can adjust entries and publish again. Changed entries increment their revision and notify employees.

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
- **OCR status** and model name.
- **Change your password** and time format.

## Demo accounts (development only)

With `server.py --demo`, the login page lists development accounts (`admin`, `manager`, `employee`,
`employee2`, `employee3`) with password `Demo-pass-2026`. Each must choose a new password at first
sign-in. Demo accounts have demo emails (`admin@shiftwise.demo`, `manager@shiftwise.demo`,
`ana@shiftwise.demo`, `ben@shiftwise.demo`, `cara@shiftwise.demo`). Never deploy a demo database.
