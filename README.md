# ASTRA — Administration Digital Records & Operations System

> **ASTRA** is an internal web platform built for the University of Ghana Information Technology Directorate to manage administrative correspondence, financial records, procurement, dispatch, and reporting — all in one place.

---

## Login Page

<p align="center">
  <img src="docs/login-preview.png" alt="ASTRA Login Page" width="720"/>
</p>

> *Glassmorphism login UI with UG branding — navy/gold palette, animated depth orbs, and liquid glass card.*  
> *(Add `docs/login-preview.png` — screenshot from your deployment. No real credentials shown.)*

---

## Features

| Module | Description |
|---|---|
| **Letters** | Track incoming/outgoing correspondence with full audit trail |
| **Memos** | Author, route, and archive internal memoranda |
| **Dispatch** | Manage physical/digital dispatch with status tracking |
| **Finance** | CAPEX/OPEX entries, IGF income & expenditure |
| **Mobile Money** | Log and reconcile MoMo transactions |
| **Purchases** | Purchase order tracking and approval workflow |
| **Imprest** | Imprest request, retirement, and balance management |
| **Reimbursements** | Staff expense reimbursement claims |
| **Petty Cash** | Day-to-day petty cash ledger |
| **Departments** | Multi-department scoping with role-based access |
| **Reports** | Export to CSV / Excel / PDF |
| **Admin** | User management, activity logs, system backup |
| **Shared Links** | Time-limited secure document sharing |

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
- Department-scoped data isolation
- Full activity log on every write operation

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

## Roles

| Role | Access |
|---|---|
| `superadmin` | Full access, cross-department |
| `admin` | Department admin |
| `records` | Letters & Memos |
| `dispatch` | Dispatch module |
| `finance` | Finance, Imprest, Reimbursements |
| `procurement` | Purchases, Requisitions |
| `staff` | Read-only + own submissions |

Default accounts are created by `init_db.py` with placeholder passwords. **Change them immediately after first login.**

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

This is an internal institutional system. Pull requests from authorized ITD staff only.

---

## License

Internal use — University of Ghana Information Technology Directorate.  
Not for redistribution without written approval from the Director, IT Directorate.

---

<p align="center">
  Built and maintained by the UG IT Directorate NOC Team &nbsp;·&nbsp; Legon Campus, Accra, Ghana
</p>
