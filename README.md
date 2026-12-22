# AltaslabPay v4 — Non-Custodial Payment Automation SaaS (Django 5)

Full-stack multi-tenant non-custodial payment verification SaaS for Bangladesh MFS, Banking & Web3 (`Django 5` + `Gunicorn` + `WhiteNoise` + companion `AltaslabPay_SMS_Bridge` Kotlin Android app).

## Quick Start (InstaBox / Ubuntu / Debian VPS)

```bash
git clone https://github.com/altaslab/altaspay.git ~/altaspay
cd ~/altaspay
bash run_instabox.sh
```

- **Public Website:** `/` (`/pricing/`, `/docs/`, `/login/`, `/register/`)
- **Merchant Control Panel:** `/dashboard/`
- **Hidden Owner Super Admin Console:** `/super-vault/` (configurable via `SUPER_ADMIN_PATH` in `.env`; `/admin` returns `404`)
- **Android SMS Bridge Endpoint:** `POST /api/v1/sms/incoming` (works directly with `AltaslabPay_SMS_Bridge`)
- **REST & UddoktaPay Drop-in API:** `POST /api/v1/invoices/create` (`/api/checkout-v2`) & `POST /api/v1/invoices/verify` (`/api/verify-payment`)
