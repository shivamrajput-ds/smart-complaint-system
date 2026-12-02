# Smart Complaint Management System

A role-based complaint registration, tracking and resolution portal built with **Streamlit**, **Python** and **Microsoft SQL Server**.
Citizens file and track complaints, department staff resolve the ones assigned to them, and administrators route, monitor and analyse everything.

![Python](https://img.shields.io/badge/Python-3.10%2B-1F4E9C)
![Streamlit](https://img.shields.io/badge/Streamlit-UI-1F4E9C)
![SQL Server](https://img.shields.io/badge/SQL%20Server-Express-1F4E9C)
![License](https://img.shields.io/badge/License-MIT-1F4E9C)

> **Note:** This project runs locally and connects to Microsoft SQL Server using Windows Authentication. It is not deployed online, because a cloud host cannot reach a local SQL Server Express instance. See [Deployment](#deployment).

## Screenshots

| Login | Citizen dashboard |
|---|---|
| ![Login](assets/login.png) | ![User dashboard](assets/user-dashboard.png) |

| Admin dashboard | Complaint details |
|---|---|
| ![Admin dashboard](assets/admin-dashboard.png) | ![Complaint detail](assets/complaint-detail.png) |

## Features

| Area | What is implemented |
|---|---|
| Authentication | Registration, login/logout, bcrypt password hashing, role-based access (User / Staff / Admin), lockout after 5 failed logins, role re-validated from the database on every page run |
| Citizen | KPI dashboard, complaint form with attachments, search by Complaint ID, status filter, full details, status history, reopen (within 7 days, max 3 times), confirm-and-close |
| Staff | Sees only complaints assigned to them, filter by priority/status, update status, progress remarks, mark resolved, "previously handled" tab |
| Admin | KPI cards, 6 interactive Plotly charts, search and filters, assign staff and department, change priority, update status, internal remarks, user and staff management, SLA and insights page, CSV export |
| Workflow | Submitted → Acknowledged → Assigned → In Progress → Resolved → Closed, plus Reopened and Rejected (reason mandatory). Every change is stored in `ComplaintHistory` (previous/new status, who, remarks, timestamp) |
| Smart features | Automatic complaint ID, rule-based department recommendation, priority-based sorting, duplicate detection, resolution-time tracking, SLA deadlines and overdue monitoring, rule-based insights |

### What is and is not "smart"
- **Department recommendation** is a fixed category → department rule. It is not AI.
- **Duplicate detection** uses TF-IDF with cosine similarity (plain Python) plus a location-overlap bonus. It is classical text matching, **not machine learning**. It sits behind a `DuplicateDetector` interface (`services/duplicate_service.py`), so an ML model can replace it later.
- **Insights** are simple rule-based observations over the data.
- **Notifications** are in-app only; no e-mail or SMS is sent.

## Tech stack
Streamlit · Python 3.10+ · SQLAlchemy 2 ORM + pyodbc · Microsoft SQL Server · Pydantic v2 · bcrypt · Plotly · pandas · python-dotenv · uv

## Project structure
```
app.py            entry point: config check → DB bootstrap → session check → role-based navigation
config/           settings.py (validated .env), constants.py (workflow, SLA, categories)
database/         connection.py, models.py (7 tables), init_db.py, seed_demo.py, create_admin.py
services/         all business logic and authorisation (no Streamlit imports)
views/            Streamlit pages (thin; they call the services)
utils/            security, validators, helpers, UI theme, shared components, session
tests/            pytest suite (logic and headless UI)
assets/           screenshots
```
Authorisation is enforced in the **service layer** (not just hidden in the UI) and again by a guard at the top of every page.

**Database tables:** Users, Departments, Complaints, ComplaintAssignments, ComplaintHistory, ComplaintAttachments, Notifications — with primary and foreign keys, NOT NULL / UNIQUE / CHECK constraints, indexes and `created_at` / `updated_at` columns. A filtered unique index guarantees at most one active assignment per complaint. Attachments are stored in the database as `VARBINARY(MAX)`.

## Quick start

### Prerequisites
1. Python 3.10+
2. [uv](https://docs.astral.sh/uv/) — on Windows: `powershell -c "irm https://astral.sh/uv/install.ps1 | iex"`
3. [Microsoft ODBC Driver for SQL Server](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server) (version 17 or 18)
4. SQL Server Express (SSMS is optional, useful for browsing the data)

### 1. Clone and install
```
git clone https://github.com/shivamrajput-ds/smart-complaint-system.git
cd smart-complaint-system
uv sync
```

### 2. Prepare SQL Server
- In **SQL Server Configuration Manager**, make sure *SQL Server (SQLEXPRESS)* is running (and *SQL Server Browser* for named instances).
- Your Windows account needs a SQL Server login with the **dbcreator** role so the app can create the database (SSMS → Security → Logins → New Login). Local administrators often already have this.
- Alternatively create the database yourself in SSMS: `CREATE DATABASE SmartComplaintDB;`

### 3. Configure `.env`
Copy `.env.example` to `.env` and edit it. For SQL Server Express with Windows Authentication:
```
DB_SERVER=YOUR_PC_NAME\SQLEXPRESS
DB_NAME=SmartComplaintDB
DB_DRIVER=ODBC Driver 18 for SQL Server
DB_TRUSTED_CONNECTION=yes
DB_ENCRYPT=no
DB_TRUST_SERVER_CERTIFICATE=yes

ADMIN_EMAIL=admin@yourdomain.com
ADMIN_PASSWORD=choose-a-strong-password-1A
```
- `DB_USERNAME` and `DB_PASSWORD` can stay empty with Windows Authentication. For SQL login, set `DB_TRUSTED_CONNECTION=no` and fill them in.
- Set `DB_DRIVER` to a driver you actually have installed. List yours with:
  `uv run python -c "import pyodbc; print(pyodbc.drivers())"`
- Credentials are never hardcoded or logged, and error messages are scrubbed of the password.

### 4. Run
```
uv run streamlit run app.py
```
On first start the app creates the database (if missing), all tables, the six departments and the first administrator from `.env` (only if no admin exists yet). If SQL Server cannot be reached, the app shows the exact error returned by SQL Server/ODBC with likely fixes and a **Retry** button. It never falls back to another database.

Sign in with the `ADMIN_EMAIL` / `ADMIN_PASSWORD` you set, then change the password under **My account**. Public registration only creates *User* accounts; staff and admin accounts are created by an administrator under **Users & Staff**, or with `uv run python -m database.create_admin`.

## Demo data (optional)
```
uv run python -m database.seed_demo
```
Creates 3 staff, 5 citizens and 30 complaints with realistic history, created through the real service layer. All demo accounts use the password `Demo@12345`:

| Role | Accounts |
|---|---|
| Citizen | `citizen1@demo-portal.in` … `citizen5@demo-portal.in` |
| Staff | `rohit.staff@demo-portal.in`, `meena.staff@demo-portal.in`, `arjun.staff@demo-portal.in` |

The script refuses to run when complaints already exist unless you pass `--force`. Never use the demo accounts in a real deployment.

## Tests
```
uv run pytest
```
The suite covers password hashing, validation, upload checks, lockout, role isolation, the full complaint lifecycle, duplicate detection, SLA and analytics, headless UI runs for every role, and the "SQL Server unreachable" screen.
The tests use a throw-away in-memory database so they run without SQL Server. The application itself only ever uses SQL Server.

## Deployment
- **Local / LAN (recommended):** `uv run streamlit run app.py --server.address 0.0.0.0`, then open `http://<your-pc-ip>:8501` from another device on the same network (allow port 8501 in Windows Firewall).
- **Streamlit Community Cloud:** not possible with a local SQL Server Express and Windows Authentication. It needs a cloud-hosted SQL Server (for example Azure SQL), a SQL login (`DB_TRUSTED_CONNECTION=no`), the Microsoft ODBC driver on the host (usually a Docker image or VM) and the `.env` values supplied as secrets.

## Security
bcrypt (cost 12) · Pydantic validation on all input · parameterised queries via the SQLAlchemy ORM (search wildcards escaped) · uploads checked for extension, size (5 MB) and real file signature (PDF/PNG/JPEG) · user text is HTML-escaped when displayed · internal remarks hidden from citizens · account lockout · server-side sessions.

## Known limitations
- Sessions do not survive a browser refresh.
- Notifications are in-app only.
- Duplicate detection is word-based and can miss complaints that describe the same issue in very different words.

## Author
**Shivam Rajput** — [GitHub](https://github.com/shivamrajput-ds)

## License
Released under the [MIT License](LICENSE).
