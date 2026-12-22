#!/usr/bin/env bash
set -e

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"

echo "🚀 Setting up AltaslabPay v4 (Django 5 Full-Stack SaaS)..."

if [ ! -d "venv" ]; then
  python3 -m venv venv || (sudo apt-get update && sudo apt-get install -y python3-venv python3-pip && python3 -m venv venv)
fi

./venv/bin/pip install -q --upgrade pip
./venv/bin/pip install -q -r requirements.txt

if [ ! -f ".env" ]; then
  cat << 'EOF' > .env
DJANGO_DEBUG=False
GATEWAY_PORT=8095
SUPER_ADMIN_PATH=/super-vault
GATEWAY_ADMIN_USER=altaslab
GATEWAY_ADMIN_PASS=sobuj00
OWNER_SMS_BRIDGE_KEY=ALP-OWNER-VAULT-KEY
EOF
  echo "✅ Created default .env (Port 8095, Hidden Admin: /super-vault)"
fi

set -a
source .env
set +a

PORT="${GATEWAY_PORT:-8095}"

./venv/bin/python manage.py makemigrations gateway --noinput
./venv/bin/python manage.py migrate --noinput
./venv/bin/python manage.py collectstatic --noinput

if command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
  sudo tee /etc/systemd/system/altaspay.service > /dev/null << SERVICE
[Unit]
Description=AltaslabPay v4 Django Payment Automation SaaS
After=network.target

[Service]
User=$USER
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=$APP_DIR/venv/bin/gunicorn altaspay_config.wsgi:application --bind 0.0.0.0:${PORT} --workers 2 --threads 4 --timeout 60
Restart=always
RestartSec=4

[Install]
WantedBy=multi-user.target
SERVICE

  sudo systemctl daemon-reload
  sudo systemctl enable altaspay
  sudo systemctl restart altaspay
  (command -v instabox-port >/dev/null 2>&1 && instabox-port publish "${PORT}") || true
  echo "✅ AltaslabPay v4 is running 24/7 via systemd on port ${PORT}!"
else
  (command -v instabox-port >/dev/null 2>&1 && instabox-port publish "${PORT}") || true
  echo "✅ Starting Gunicorn on port ${PORT}..."
  exec ./venv/bin/gunicorn altaspay_config.wsgi:application --bind "0.0.0.0:${PORT}" --workers 2 --threads 4 --timeout 60
fi
