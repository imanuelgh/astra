# ASTRA — Administration Digital Records & Operations System

> **ASTRA** is a comprehensive institutional administration platform designed for universities and higher education institutions in Ghana. It digitalises the full lifecycle of administrative work — from incoming letters and internal memos to financial approvals, procurement, dispatch, and executive reporting — replacing fragmented paper trails and spreadsheets with a single, auditable, role-aware system.
>
> Built originally for the University of Ghana Information Technology Directorate, ASTRA is architected to scale across departments, colleges, and directorates. Every action is logged, every document is traceable, and every workflow is enforced through configurable role-based access — giving management real-time visibility into the administrative pulse of the institution.

---

## Login Page

<p align="center">
  <img src="docs/login-preview.jpeg" alt="ASTRA Login Page" width="720"/>
</p>

> *Glassmorphism login UI with UG branding — navy/gold palette, animated depth orbs, and liquid glass card.*

## Dashboard

<p align="center">
  <img src="docs/Astra-dashboard.jpeg" alt="ASTRA Dashboard" width="720"/>
</p>

---

## What ASTRA Covers

### 📬 Correspondence Management
ASTRA tracks every letter and memo that flows through the institution — incoming and outgoing. Each piece of correspondence is assigned a unique reference number, linked to a department, tagged with its current status (received, in review, actioned, closed), and stored with its scanned attachment. Records officers can search, filter, and retrieve any document in seconds. Nothing gets lost.

### 📋 Memos & Internal Communications
Internal memoranda are authored directly in ASTRA, routed to the appropriate office, and archived against the originating department. The system maintains a full edit history and supports conditional approvals, so the chain of command is always visible and accountable.

### 🚚 Dispatch
The dispatch module manages the physical and digital movement of documents and items between departments and external parties. Each dispatch is logged with sender, recipient, delivery method, and status — providing a reliable chain-of-custody record that auditors and management can review at any time.

### 💰 Finance — CAPEX, OPEX & IGF
ASTRA consolidates the institution's financial administration into one place:
- **CAPEX / OPEX** — Capital and operational expenditure entries are recorded with supporting documentation, approval status, and budget category.
- **IGF (Internally Generated Funds)** — Income and expenditure for IGF accounts are tracked separately, with each entry linked to the relevant activity or project.
- **Mobile Money (MoMo)** — Mobile money transactions are logged and reconciled, giving finance officers a complete digital record of all MoMo-based payments and collections.

### 📦 Procurement & Purchases
Purchase requests originate in ASTRA, pass through the approval workflow, and are archived with their supporting proforma invoices and purchase orders. The procurement module tracks requisitions from initiation through delivery, giving the procurement team and management a clear view of outstanding orders and expenditure commitments.

### 🧾 Imprest Management
Staff submit imprest requests through ASTRA, which tracks the approved amount, disbursement date, and retirement documentation in one thread. Finance officers can see all outstanding imprests at a glance, chase overdue retirements, and reconcile balances without chasing paper files.

### 💵 Reimbursements & Petty Cash
Staff expense reimbursement claims are submitted with receipts attached, routed for approval, and tracked through to payment. The petty cash ledger gives a running balance with every transaction recorded — eliminating the cash-box-and-receipt-envelope approach that makes reconciliation painful.

### 🏢 Multi-Department Architecture
ASTRA is built for institutions, not single offices. Departments are configured in the system, and every record is scoped to its originating department. A finance officer in one college cannot see imprest records from another unless they hold cross-department privileges. Administrators manage their own department; superadmins see everything.

### 📊 Reports & Exports
Any module in ASTRA can be exported — filter by date range, department, status, or category, then download as **CSV**, **Excel**, or **PDF**. Management reports are generated on demand, formatted cleanly, and suitable for board packs, audit submissions, or internal reviews.

### 🔗 Secure Document Sharing
ASTRA generates time-limited sharing links for any document — allowing authorised staff to share a letter, memo, or report with an external party without granting them system access. Links expire automatically and are logged against the originating user.

### 🛡️ Admin, Audit & Backup
The admin panel provides full user management, role assignment, and department configuration. Every create, edit, delete, and login event is written to the activity log with timestamp and IP address — giving security and compliance teams a complete audit trail. System backups (database + uploads) can be triggered and downloaded from within the interface.

---

## Tech Stack

- **Backend** — Python 3.12, Flask 3.0, SQLAlchemy 2.0, Flask-Login, Flask-Migrate
- **Database** — PostgreSQL 15
- **Server** — Gunicorn 22 (4 workers), Nginx reverse proxy
- **Auth** — bcrypt password hashing, CSRF protection (Flask-WTF)
- **Reports** — openpyxl (Excel), ReportLab (PDF)
- **OS** — Debian 12 (Proxmox LXC container)

---

## Security

- All secrets loaded from `.env` — never hardcoded
- HTTPS-only (TLS 1.2/1.3, HSTS)
- `SESSION_COOKIE_SECURE`, `SESSION_COOKIE_HTTPONLY`, `SameSite=Lax`
- Role-based access control (superadmin / admin / records / dispatch / finance / procurement / staff)
- Department-scoped data isolation — users only see their own department's records
- Full activity log on every write operation with IP address capture

---

## Roles

| Role | Access |
|---|---|
| `superadmin` | Full access across all departments |
| `admin` | Department-level administration |
| `records` | Letters & Memos |
| `dispatch` | Dispatch module |
| `finance` | Finance, IGF, MoMo, Imprest, Petty Cash, Reimbursements |
| `procurement` | Purchases & Requisitions |
| `staff` | Read-only + own submissions |

Default accounts are created by `init_db.py` with placeholder passwords. **Change them immediately after first login.**

---

## Quick Start

### 1. Clone

```bash
git clone https://github.com/imanuelgh/astra.git
cd astra
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env — set SECRET_KEY and DATABASE_URL with your real DB password
```

### 3. Automated setup (Debian/Ubuntu)

```bash
chmod +x setup.sh
sudo ./setup.sh
```

This will:
- Create the PostgreSQL user and database
- Install Python dependencies into a venv
- Generate a random `SECRET_KEY` and write `.env`
- Configure Nginx and systemd

### 4. Manual setup

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
flask db upgrade          # if using flask-migrate
python init_db.py         # creates tables + default accounts
gunicorn --bind 127.0.0.1:8000 app:app
```

---

## Nginx

A ready-made Nginx config is included at `nginx_itdadmin.conf`. Update the `server_name` and SSL cert paths for your domain, then:

```bash
cp nginx_itdadmin.conf /etc/nginx/sites-available/astra
ln -s /etc/nginx/sites-available/astra /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
```

---

## Systemd Service

```bash
cp itdadmin.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now itdadmin
```

---

## Project Structure

```
astra/
├── app.py                  # Flask application — all routes
├── models.py               # SQLAlchemy models
├── config.py               # Configuration (reads from .env)
├── init_db.py              # One-time DB init + default users
├── requirements.txt        # Python dependencies
├── setup.sh                # Full deployment script
├── nginx_itdadmin.conf     # Nginx site config
├── itdadmin.service        # systemd unit
├── .env.example            # Environment variable template
└── templates/
    ├── login.html          # Glassmorphism login page
    ├── base.html           # Shared layout
    ├── dashboard.html
    ├── letters/
    ├── memos/
    ├── dispatch/
    ├── finance/
    ├── imprest/
    ├── momo/
    ├── purchases/
    ├── reimbursements/
    ├── reports/
    ├── admin/
    └── ...
```

---

## Contributing

This is an internal institutional system. Pull requests from authorized staff only.

---

## License

Built for university administration in Ghana.  
Not for redistribution without written approval from the originating institution.

---

<p align="center">
  Built and maintained by the UG IT Directorate NOC Team &nbsp;·&nbsp; Legon Campus, Accra, Ghana
</p>
