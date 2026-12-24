# AltaslabPay SMS Bridge v4.0 (Android Companion App)

24/7 Direct-to-Wallet Payment Verification Companion App for **AltaslabPay** (`https://pay.altaslab.com`).

## What's New in v4.0.0
- **1-Click QR Code Camera Pairing:** Scan the Device Pairing QR from `https://pay.altaslab.com/dashboard/devices/` (or open an `altaspay://pair?url=...&key=...` link) to auto-configure Server URL & `ALP-...` Device Key in 1 second.
- **Prominent Privacy & Consent Disclosure:** Clear first-launch consent dialog; strict on-device sender whitelist & local OTP keyword blocker ensure personal SMS & OTPs never leave the phone.
- **0-Second Screen-Off Capture:** Dual `PaymentNotificationService` (`NotificationListenerService`) + `SmsBroadcastReceiver` (`goAsync()`) + `BridgeForegroundService` (`remoteMessaging|dataSync` with `PARTIAL_WAKE_LOCK` & `WifiLock`).
- **Dynamic Server Whitelist Sync:** Automatically pulls active payment sender IDs & latest APK release notices from `GET /api/v1/sms/config`.
- **Offline Persistent Queue:** Buffers up to 250 payment receipts offline and auto-flushes as soon as internet reconnects.

## Build APK Locally or via GitHub Actions

```bash
cd android-sms-bridge
./gradlew assembleRelease
```
Upload the resulting `.apk` directly inside **Super Admin → Branding, APK & Audit → Android SMS Bridge APK Release Manager** on `https://pay.altaslab.com/super-vault/settings/` so merchants always download the latest version with zero server redeploys.
