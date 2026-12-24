# AltaslabPay — Non-Custodial Payment Verification SaaS (Django 5 + PostgreSQL)

Production multi-tenant non-custodial payment verification SaaS for Bangladesh MFS, Banking & Web3 (`https://pay.altaslab.com`), powered by **Django 5**, **PostgreSQL**, **Gunicorn**, **WhiteNoise**, and the companion **`AltaslabPay SMS Bridge v4`** Android app (`android-sms-bridge/`).

## Key Highlights

- **100% PostgreSQL Architecture:** Atomic `select_for_update()` row-level idempotency locks, composite indexes, live PostgreSQL health monitor, and 1-click `.sql` (`pg_dump`) & `.json` backups from Super Admin.
- **100% Dynamic Super Admin Command Center (`/super-vault/`):**
  - **Dynamic Email & SMTP Studio:** Configure SMTP host/port/TLS/SSL/credentials, send live test emails, and edit HTML email templates (2FA OTP, Password Reset, Welcome, Payment Verified, Support Reply, Plan Activated) directly from the UI without touching `.env` or redeploying code.
  - **Dynamic SMS Regex & Balance Delta Studio:** Edit payment channels, official sender IDs, custom SMS regex & balance regex, and test live SMS messages in real time from the browser.
  - **Dynamic Branding & APK Release Manager:** Update site name, domain (`https://pay.altaslab.com`), custom logo upload, support email (`support@pay.altaslab.com`), Maintenance Mode, Dashboard Broadcasts, and Android `.apk` releases dynamically.
  - **Executive KPIs, Merchant CRM & Fraud Shield:** MRR/ARR, Trial-to-Paid conversion, churn, Balance Delta fake-SMS flagging, brute-force IP blocklist, 1-click merchant freeze, and before/after JSON diff audit logs.
- **Powerhouse Merchant Dashboard (`/dashboard/`):**
  - 7D/30D/90D revenue analytics, channel breakdown, and Smart 4-Step Onboarding Checklist.
  - Multi-brand stores with Live (`ap_live_...`) & Sandbox (`ap_test_...`) API keys, custom theme colors, and HMAC secrets.
  - Shareable Smart Payment Links (`/link/<slug>/`) with Fixed or Custom amounts, expiry, usage limits, and downloadable QR PNGs.
  - Reconciliation Hub with Detailed Transaction Drawer (Raw SMS, Balance Delta badge, client IP log), required audit notes on manual approval, refund status, and CSV + Printable PDF Statement exports.
  - Team RBAC (`Owner`, `Admin`, `Support`, `Viewer`), 2FA (`Email OTP` & `TOTP Authenticator`), and Active Sessions with Remote Logout.
  - Upgraded Live Chat Widget with **Image & PDF uploads (`JPG`, `PNG`, `WebP`, `PDF` ≤ 5MB)**, drag-and-drop, `Ctrl+V` clipboard paste, lightbox preview, and `#SUP-XXXXX` tickets.
- **Android SMS Bridge Companion App v4.0 (`android-sms-bridge/`):**
  - 1-Click Camera QR Code Pairing & `altaspay://pair` deep-link support.
  - 0-Second Screen-Off Capture (`NotificationListenerService` + `SmsBroadcastReceiver` + `WakeLock`/`WifiLock`).
  - Dynamic sender whitelist sync (`GET /api/v1/sms/config`), offline retry queue, and strict on-device OTP filter.

## 1-Command Quick Start (Ubuntu / Debian VPS or InstaBox)

```bash
git clone https://github.com/altaslab/altaspay.git ~/altaspay
cd ~/altaspay
bash run_instabox.sh
```

- **Public Storefront:** `https://pay.altaslab.com/` (`/pricing/`, `/docs/`, `/login/`, `/register/`)
- **Merchant Dashboard:** `https://pay.altaslab.com/dashboard/`
- **Super Admin Command Center:** `https://pay.altaslab.com/super-vault/` (configurable via `SUPER_ADMIN_PATH` in `.env`; `/admin/` returns `404`)
- **Support Contact:** `support@pay.altaslab.com`
