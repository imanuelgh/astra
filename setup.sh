#!/bin/bash
# ASTRA — Deployment Setup Script
# Tested on Debian 12 (Proxmox LXC)
# Run as root after cloning the repo to /opt/itdadmin

set -e
echo "=== ASTRA Setup ==="

# ── PostgreSQL ────────────────────────────────────────────────────────────────
systemctl enable postgresql && systemctl start postgresql
sleep 2

DB_PASS="${ASTRA_DB_PASS:-$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')}"

sudo -u postgres psql -c "CREATE USER itdadmin WITH PASSWORD '${DB_PASS}';" 2>/dev/null || true
sudo -u postgres psql -c "CREATE DATABASE itdadmin_db OWNER itdadmin;" 2>/dev/null || true
sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE itdadmin_db TO itdadmin;" 2>/dev/null || true
echo "PostgreSQL ready."

# ── App directory ─────────────────────────────────────────────────────────────
mkdir -p /opt/itdadmin/uploads
mkdir -p /var/log/itdadmin

# ── Python venv ───────────────────────────────────────────────────────────────
python3 -m venv /opt/itdadmin/venv
/opt/itdadmin/venv/bin/pip install --quiet --upgrade pip
/opt/itdadmin/venv/bin/pip install --quiet -r /opt/itdadmin/requirements.txt
echo "Python dependencies installed."

# ── .env ─────────────────────────────────────────────────────────────────────
SECRET_KEY=$(python3 -c "import secrets; print(secrets.token_hex(32))")
cat > /opt/itdadmin/.env <<EOF
SECRET_KEY=${SECRET_KEY}
DATABASE_URL=postgresql://itdadmin:${DB_PASS}@localhost/itdadmin_db
FLASK_ENV=production
EOF
echo "DB password: ${DB_PASS}  (save this — it is NOT stored anywhere else)"

# ── Permissions ───────────────────────────────────────────────────────────────
chown -R www-data:www-data /opt/itdadmin /var/log/itdadmin
chmod 600 /opt/itdadmin/.env

# ── Init DB ──────────────────────────────────────────────────────────────────
cd /opt/itdadmin
sudo -u www-data /opt/itdadmin/venv/bin/python init_db.py

# ── SSL ──────────────────────────────────────────────────────────────────────
# Obtain a certificate for your domain before enabling HTTPS.
# For Let's Encrypt (certbot):
#   apt install certbot python3-certbot-nginx
#   certbot --nginx -d your-domain.example.edu
# Or copy an existing wildcard cert:
#   /etc/ssl/certs/fullchain.crt  and  /etc/ssl/private/privkey.key
if [ ! -f /etc/ssl/certs/fullchain.crt ]; then
  echo "WARNING: SSL cert not found — configure Nginx manually before exposing to the internet."
fi

# ── Nginx ─────────────────────────────────────────────────────────────────────
cp /opt/itdadmin/nginx_itdadmin.conf /etc/nginx/sites-available/itdadmin
ln -sf /etc/nginx/sites-available/itdadmin /etc/nginx/sites-enabled/itdadmin
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx
echo "Nginx configured."

# ── Systemd ───────────────────────────────────────────────────────────────────
cp /opt/itdadmin/itdadmin.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable itdadmin
systemctl start itdadmin
sleep 2
systemctl status itdadmin --no-pager

echo ""
echo "=== Setup Complete ==="
echo "IMPORTANT: Log in and change all default passwords immediately."
