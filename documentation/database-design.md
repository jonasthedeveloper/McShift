# Database Design

SQLite database at `data/shiftwise.db` (override with `SHIFTWISE_DB`). The schema is created by
`app/db.py` with `CREATE TABLE IF NOT EXISTS`, and a small additive migration list adds columns to
databases created by the earlier stage. On startup the migration adds `users.email` and the unique
index `idx_users_email` when missing, and creates `password_resets` if it does not exist. Existing
users are kept with `email = NULL`, and demo mode assigns demo emails to demo accounts that have none.
Foreign keys are enabled on every connection.

Timestamps are UTC text (`CURRENT_TIMESTAMP`, format `YYYY-MM-DD HH:MM:SS`). Dates are ISO
`YYYY-MM-DD`; times are 24-hour `HH:MM`. Money rates are stored as decimal text to avoid float
rounding; computed amounts use `Decimal` and round half-up to centavos.

## Entity relationships

```
users 1---N sessions
users 1---N password_resets
users 1---N notes
users 1---N shifts 1---N revisions
users 1---N overtime 1---1 overtime_approvals
users 1---N drafts (uploaded_by, published_by) ; drafts 1---1 documents
drafts 1---N publications ; rates N---1 users (set_by) ; logs N---1 users
```

## Tables

### users
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| username | TEXT UNIQUE NOT NULL COLLATE NOCASE | 3–32 characters `[A-Za-z0-9._-]` |
| name | TEXT NOT NULL | display name, also matched against uploaded schedule names |
| email | TEXT COLLATE NOCASE | optional recovery email; unique when set (partial unique index `idx_users_email`); migration column |
| role | TEXT NOT NULL CHECK | `admin`, `manager`, `employee` |
| pw | TEXT NOT NULL | `salt_hex$pbkdf2_hex` (PBKDF2-HMAC-SHA256, 310k iterations) |
| must_change | INTEGER NOT NULL DEFAULT 1 | forces password change at sign-in |
| active | INTEGER NOT NULL DEFAULT 1 | deactivated accounts cannot sign in; sessions deleted |
| created | TEXT DEFAULT CURRENT_TIMESTAMP | migration column |

### sessions
| Column | Type | Notes |
|---|---|---|
| token | TEXT PK | random URL-safe token (cookie `sid`) |
| user_id | INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE | |
| csrf | TEXT NOT NULL | per-session CSRF token |
| expires | REAL NOT NULL | Unix time; 8 hours after login; expired rows purged on login |

### password_resets
Password reset requests. Only the SHA-256 hash of each token is stored, never the token itself.
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| user_id | INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE | account that requested the reset |
| token_hash | TEXT NOT NULL UNIQUE | SHA-256 hex of the URL-safe reset token |
| expires_at | REAL NOT NULL | Unix time; 30 minutes after creation |
| used_at | TEXT | UTC timestamp when used or replaced; NULL = still active |
| created_at | TEXT DEFAULT CURRENT_TIMESTAMP | |

Indexes: `idx_resets_user(user_id, used_at)` and the unique index on `token_hash`. A new request marks earlier unused rows for the same user as used; a successful reset marks all active rows for the user as used.

### documents
Original uploaded files. `stored_name` is a random UUID plus extension; bytes live in
`storage/documents/`.
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| filename | TEXT NOT NULL | sanitized original name |
| stored_name | TEXT NOT NULL | random stored filename |
| mime | TEXT | detected/served content type |
| size | INTEGER | bytes |
| uploaded_by | INTEGER REFERENCES users(id) | |
| created | TEXT DEFAULT CURRENT_TIMESTAMP | |

### drafts
Uploaded or revised schedule batches awaiting review, and the record of reviewed rows.
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| filename | TEXT | original name or `Revision of ...` |
| rows | TEXT NOT NULL | JSON list of `{name, user_id, cells: {date: text}}`; AI drafts also store `printed_hours` and `details` per date (station, station_name, calculated_hours, blocks, confidence, reviewed flags); replaced with reviewed rows at publish |
| source | TEXT | source CSV/OCR text |
| document_id | INTEGER REFERENCES documents(id) | |
| uploaded_by | INTEGER REFERENCES users(id) | |
| published | INTEGER NOT NULL DEFAULT 0 | |
| created | TEXT DEFAULT CURRENT_TIMESTAMP | |
| published_at | TEXT | |
| published_by | INTEGER REFERENCES users(id) | |

### shifts
One row per employee per date; primary key `(user_id, day)`.
| Column | Type | Notes |
|---|---|---|
| user_id | INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE | |
| day | TEXT NOT NULL | ISO date |
| start | TEXT | `HH:MM`, NULL for rest days |
| end | TEXT | `HH:MM`, NULL when end is not listed |
| off | INTEGER NOT NULL DEFAULT 0 | 1 = rest day |
| station | TEXT | station code(s) for the day, joined with ` / ` when there are several blocks |
| break_minutes | INTEGER | printed break length in minutes |
| break_text | TEXT | printed break text |
| revision | INTEGER NOT NULL DEFAULT 1 | incremented on each content change |
| published_at | TEXT DEFAULT CURRENT_TIMESTAMP | |

Index: `idx_shifts_day(day)` for range/report queries.

### shift_blocks
One row per station assignment of an employee on a date (multiple rows for split shifts or station changes). Written at publish; the `shifts` row stays the overall day.
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| user_id | INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE | |
| day | TEXT NOT NULL | ISO date |
| seq | INTEGER NOT NULL DEFAULT 0 | block order within the day |
| start, end | TEXT | `HH:MM` time-in and time-out of this block |
| station | TEXT | printed station code (never auto-corrected) |
| station_name | TEXT | guide name from `stations`, or `UNKNOWN STATION` |
| break_minutes | INTEGER | |
| break_text | TEXT | |

Index: `idx_shift_blocks_user(user_id, day)`.

### stations
Station dictionary seeded from the supplied People Scheduler Stations Guide (Combined). It can be extended by an administrator without changing OCR code.
| Column | Type | Notes |
|---|---|---|
| code | TEXT PRIMARY KEY | printed station code, e.g. `GRFINI` |
| name | TEXT | station name from the guide (may be blank, e.g. `MCBA`) |
| area | TEXT | guide section, e.g. `Production Area / Grill Breakfast` |
| active | INTEGER NOT NULL DEFAULT 1 | inactive rows are ignored by lookups |
| source | TEXT | `People Scheduler Stations Guide - Combined` or `Administrator` |
| updated | TEXT DEFAULT CURRENT_TIMESTAMP | |

### revisions
Change history written whenever publishing changes an existing shift.
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| user_id | INTEGER REFERENCES users(id) | |
| day | TEXT | |
| old_start, old_end, old_off | TEXT, TEXT, INTEGER | previous values |
| new_start, new_end, new_off | TEXT, TEXT, INTEGER | new values |
| changed_by | INTEGER REFERENCES users(id) | |
| changed_at | TEXT DEFAULT CURRENT_TIMESTAMP | |

### publications
One row per successful publish action.
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| draft_id | INTEGER REFERENCES drafts(id) | |
| filename | TEXT | |
| published_by | INTEGER REFERENCES users(id) | |
| employees | INTEGER | distinct employees in the batch |
| entries | INTEGER | shift cells published |
| updates | INTEGER | existing cells that changed |
| created | TEXT DEFAULT CURRENT_TIMESTAMP | |

### overtime
Employee extension requests. At most one `pending` or `approved` row per `(user_id, day)` through the partial unique index `one_active`.
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| ref | TEXT | reference such as `OT-2026-00001` |
| user_id | INTEGER NOT NULL REFERENCES users(id) | |
| day | TEXT NOT NULL | duty date |
| start | TEXT | original shift start |
| old_end | TEXT | original shift end |
| ext_start | TEXT | extension start |
| new_end | TEXT | extension end |
| minutes | INTEGER | additional minutes |
| reason | TEXT | employee's reason |
| status | TEXT NOT NULL DEFAULT 'pending' CHECK | `pending`, `approved`, `rejected`, `cancelled` |
| remarks | TEXT | manager remarks / rejection reason |
| manager_id | INTEGER REFERENCES users(id) | deciding manager |
| signature | TEXT | PNG data URL kept for display; file copy stored separately |
| created | TEXT DEFAULT CURRENT_TIMESTAMP | |
| decided | TEXT | decision/cancel timestamp |

Index: `idx_overtime_status(status)`.

### overtime_approvals
Immutable approval/rejection record with the signature fingerprint.
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| overtime_id | INTEGER REFERENCES overtime(id) | |
| manager_id | INTEGER REFERENCES users(id) | |
| manager_name | TEXT | name at signing time |
| decision | TEXT | `approved` or `rejected` |
| remarks | TEXT | |
| signature_path | TEXT | PNG filename under `storage/signatures/` (approved only) |
| signature_sha | TEXT | SHA-256 hex of the PNG bytes |
| ref | TEXT | overtime reference |
| ext_minutes | INTEGER | approved/decided extension minutes |
| created | TEXT DEFAULT CURRENT_TIMESTAMP | |

### rates
Effective-dated pay rates; the applicable row for a date is the one with the latest `effective` on or before that date.
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| effective | TEXT NOT NULL | ISO date; one row per effective date (replaced on save) |
| hourly | TEXT NOT NULL | PHP per hour as decimal text (seed: `94.375` effective 2000-01-01) |
| overtime | TEXT | optional PHP per hour for approved overtime; NULL = not set |
| set_by | INTEGER REFERENCES users(id) | |
| created | TEXT DEFAULT CURRENT_TIMESTAMP | |

### notes
In-app notifications.
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| user_id | INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE | |
| text | TEXT NOT NULL | |
| type | TEXT NOT NULL DEFAULT 'general' | `schedule_new`, `schedule_update`, `reminder`, `approval_required`, `ot_submitted`, `ot_approved`, `ot_rejected`, `announcement`, `general` |
| read | INTEGER NOT NULL DEFAULT 0 | |
| created | TEXT DEFAULT CURRENT_TIMESTAMP | |

Index: `idx_notes_user(user_id, read)`.

### logs
Activity/audit trail shown to administrators and exported in the Activity Log report.
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| user_id | INTEGER REFERENCES users(id) | NULL = system |
| action | TEXT NOT NULL | e.g. `Signed in`, `Published schedule`, `Approved overtime request` |
| details | TEXT | short description (max 500 characters) |
| created | TEXT DEFAULT CURRENT_TIMESTAMP | |

Index: `idx_logs_created(id)`.

### settings
Key/value store. Defaults: `org_name=McShift`, `announcement=`, `announcement_at=`,
`reminder_hours=24`, `demo=0`. Demo mode sets `demo=1` and `/api/health` reports it; the Sign In
page does not show development accounts.

Settings keys added by the McShift update (no schema change):

- `employment_<user_id>` = `Part-Time` or `Full-Time`. This is the employee's employment
  classification. It is shown separately from the account role and never grants or removes
  permissions. When the key is absent, the account is shown as `Full-Time`.

## Data retention notes

- Original uploads and signature PNGs are plain files under `storage/`; database rows store their
  names and hashes. Back up `data/shiftwise.db` together with `storage/` to keep documents and
  signature images.
- Deleting an employee is not supported; accounts are deactivated so history stays intact.
- The demo database must never be deployed. Use a separate `SHIFTWISE_DB` path in production.
