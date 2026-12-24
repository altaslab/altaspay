#!/usr/bin/env bash
set -e

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"

echo "🚀 Setting up AltaslabPay (Django 5 + PostgreSQL Production SaaS)..."

if ! command -v psql >/dev/null 2>&1; then
  echo "📦 Installing PostgreSQL server & Python venv packages..."
  sudo apt-get update -qq
  sudo apt-get install -y postgresql postgresql-contrib libpq-dev python3-venv python3-pip
fi

sudo systemctl enable postgresql >/dev/null 2>&1 || true
sudo systemctl start postgresql >/dev/null 2>&1 || sudo service postgresql start || true

DB_NAME="${POSTGRES_DB:-altaspay_db}"
DB_USER="${POSTGRES_USER:-altaspay}"
DB_PASS="${POSTGRES_PASSWORD:-$(openssl rand -hex 16)}"

sudo -u postgres psql -tc "SELECT 1 FROM pg_roles WHERE rolname='${DB_USER}'" | grep -q 1 || \
  sudo -u postgres psql -c "CREATE USER ${DB_USER} WITH PASSWORD '${DB_PASS}';"

sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname='${DB_NAME}'" | grep -q 1 || \
  sudo -u postgres psql -c "CREATE DATABASE ${DB_NAME} OWNER ${DB_USER};"

sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE ${DB_NAME} TO ${DB_USER};" >/dev/null 2>&1 || true

if [ ! -d "venv" ]; then
  python3 -m venv venv
fi

./venv/bin/pip install -q --upgrade pip
./venv/bin/pip install -q -r requirements.txt

if [ ! -f ".env" ]; then
  SECRET_VAL="$(openssl rand -hex 32)"
  cat << EOF > .env
DJANGO_SECRET_KEY=${SECRET_VAL}
DJANGO_DEBUG=False
GATEWAY_PORT=8095
GATEWAY_PUBLIC_URL=https://pay.altaslab.com
DATABASE_URL=postgresql://${DB_USER}:${DB_PASS}@127.0.0.1:5432/${DB_NAME}
SUPER_ADMIN_PATH=/super-vault
GATEWAY_ADMIN_USER=altaslab
GATEWAY_ADMIN_PASS=sobuj00
OWNER_SMS_BRIDGE_KEY=ALP-OWNER-VAULT-KEY
EOF
  chmod 600 .env
  echo "✅ Generated production .env connected to PostgreSQL (${DB_NAME}) for https://pay.altaslab.com"
fi

set -a
source .env
set +a

PORT="${GATEWAY_PORT:-8095}"

./venv/bin/python manage.py migrate --noinput
./venv/bin/python manage.py collectstatic --noinput

if command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
  sudo tee /etc/systemd/system/altaspay.service > /dev/null << SERVICE
[Unit]
Description=AltaslabPay Django 5 + PostgreSQL Payment Verification SaaS
After=network.target postgresql.service

[Service]
User=$USER
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=$APP_DIR/venv/bin/gunicorn altaspay_config.wsgi:application --bind 0.0.0.0:${PORT} --workers 3 --threads 4 --timeout 60
Restart=always
RestartSec=4

[Install]
WantedBy=multi-user.target
SERVICE

  sudo systemctl daemon-reload
  sudo systemctl enable altaspay
  sudo systemctl restart altaspay
  (command -v instabox-port >/dev/null 2>&1 && instabox-port publish "${PORT}") || true
  echo "✅ AltaslabPay (PostgreSQL) is running 24/7 via systemd on port ${PORT}!"
else
  (command -v instabox-port >/dev/null 2>&1 && instabox-port publish "${PORT}") || true
  echo "✅ Starting Gunicorn (PostgreSQL) on port ${PORT}..."
  exec ./venv/bin/gunicorn altaspay_config.wsgi:application --bind "0.0.0.0:${PORT}" --workers 3 --threads 4 --timeout 60
fi
