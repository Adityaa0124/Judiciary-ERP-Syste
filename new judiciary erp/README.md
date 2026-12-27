# Judiciary Case Management ERP

Complete, cleanly structured Judiciary ERP System built with **Flask** and **MySQL 8.0**.

## Key Features
- **Security & Auth:** Werkzeug hashed passwords (`system_users.password VARCHAR(255)`), account activation/deactivation, session CSRF protection on all POST forms, Change Password page, role-based access guards, and custom `404` / `500` pages.
- **Full Case Management (Clerk):** `SERIALIZABLE` ACID transactions with deadlock retry (`1213` + exponential backoff), search/filter/pagination, edit case details, link/unlink parties & lawyers, reschedule/update/delete hearings, printable Cause List, document upload/download, and court fee/payment tracking with receipts.
- **Judicial Workflow (Judge):** Search/filter assigned cases, upcoming 7-day hearing alerts, ownership-checked status updates (logged automatically by trigger), and court order / judgment recording.
- **Lawyer & Party Portals:** Upcoming 7-day hearing alerts and authorized read-only Case Summary view (hearings, documents download, judgments, payments, audit log).
- **Admin Portal:** Stats overview (Judges, Clerks, Lawyers, Parties, Cases), atomic user registration, activate/deactivate accounts, and searchable **System Audit Log**.
- **Analytics & Exports:** Date-range filters, interactive **Chart.js** charts, printable reports, and CSV exports (`Cases CSV` and `Audit CSV`).
- **Database Integrity:** 13 normalized tables (lowercase SQL everywhere for Windows/Linux portability), `CHECK`/`UNIQUE`/`FK` constraints, 2 automatic MySQL triggers (`trg_case_status_audit`, `trg_hearing_auto_status`), and friendly error messages.

## Folder Structure

```text
new judiciary erp/
├── app/
│   ├── __init__.py          # App factory, CSRF hook, error handlers, blueprints
│   ├── db.py                # MySQL connection helper
│   ├── utils.py             # CSRF, friendly MySQL errors, validation, pagination, uploads
│   ├── auth/routes.py       # Login, logout, change password
│   ├── admin/routes.py      # Admin dashboard, user registration, toggle active, audit log
│   ├── clerk/routes.py      # Case ACID CRUD, hearings, docs, fees, cause list
│   ├── judge/routes.py      # Judge dashboard, status updates, judgments/orders
│   ├── lawyer/routes.py     # Lawyer dashboard & upcoming alerts
│   ├── party/routes.py      # Party dashboard & upcoming alerts
│   ├── cases/routes.py      # Shared authorized case view & document download
│   ├── reports/routes.py    # Analytics dashboard & CSV exports
│   ├── static/css/style.css # Responsive + print styles
│   └── templates/           # Jinja2 templates for every module & error page
├── database/
│   └── judiciary_database.sql   # Full MySQL 8.0 schema, triggers & seed data
├── scripts/
│   ├── setup_database.py    # One-command fresh DB import + password hashing
│   ├── migrate_db.py        # Safe idempotent upgrade for existing DBs
│   └── verify_connection.py # Verifies MySQL connection & table counts
├── tests/
│   ├── smoke_test.py        # Offline tests (auth, CSRF, routes, templates)
│   └── ...                  # Task 6 ACID/lock scripts (all read .env via config.py)
├── docs/                    # Architecture & Task 6 documentation
├── .env                     # Local MySQL credentials (gitignored)
├── .env.example
├── .gitignore
├── config.py
├── README.md
├── requirements.txt
└── run.py
```

## Setup & Run

```powershell
# 1. Install dependencies
pip install -r requirements.txt

# 2. Fresh database import (also hashes seeded passwords automatically)
python scripts/setup_database.py

# Or upgrade an existing database without losing data:
python scripts/migrate_db.py

# 3. Verify connection & start app
python scripts/verify_connection.py
python run.py
```

Open `http://127.0.0.1:5000`.

## Pre-Seeded Login Credentials (Stored Hashed in MySQL)

| Role | Username | Password |
|---|---|---|
| Admin | `admin` | `admin123` |
| Clerk | `clerk_ramesh` | `clerk123` |
| Judge | `judge_rajesh` | `judge123` |
| Lawyer | `lawyer_verma` | `lawyer123` |
| Party | `party_ramesh` | `party123` |
