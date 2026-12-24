"""
Idempotent database seeder for PlatformConfig, PaymentMethodCatalog, SubscriptionPlan,
EmailTemplate, and CannedSupportReply.
"""
import json
from decimal import Decimal
from django.conf import settings
from django.db.utils import OperationalError, ProgrammingError
from .models import (
    CannedSupportReply,
    EmailTemplate,
    PaymentMethodCatalog,
    PlatformConfig,
    SubscriptionPlan,
)

_SEEDED = False

DEFAULT_TESTIMONIALS = [
    {
        "name": "Tanvir Digital Store",
        "role": "F-Commerce & Digital Subscriptions (Sample Preview)",
        "quote": "০% গেটওয়ে ফি এবং সরাসরি নিজের বিকাশ/নগদে পেমেন্ট আসায় মাসে আমাদের প্রায় ১২,০০০ টাকা কমিশন সাশ্রয় হচ্ছে।",
    },
    {
        "name": "CloudHost BD",
        "role": "WHMCS & VPS Hosting Provider (Sample Preview)",
        "quote": "UddoktaPay drop-in API থাকার কারণে মাত্র ৫ মিনিটে আমাদের বিলিং প্যানেলে যুক্ত করেছি। অটো ভেরিফিকেশন ১ সেকেন্ডের কম সময়ে কাজ করে।",
    },
    {
        "name": "BotShop Automation",
        "role": "Telegram Auto-Delivery Shop (Sample Preview)",
        "quote": "QR স্ক্যান করেই Android SMS Bridge পেয়ার হয়েছে এবং Balance Delta চেক থাকায় ভুয়া SMS নিয়ে আর কোনো দুশ্চিন্তা নেই।",
    },
]

DEFAULT_EMAIL_TEMPLATES = [
    {
        "slug": "welcome_merchant",
        "name": "Welcome New Merchant",
        "subject": "Welcome to {{site_name}} — Your 0% Fee Payment Dashboard is Ready!",
        "placeholders_hint": "{{merchant_name}}, {{merchant_email}}, {{site_name}}, {{site_url}}",
        "body_html": (
            "<div style='font-family:Inter,Arial,sans-serif;max-width:580px;margin:0 auto;padding:24px;border:1px solid #e2e8f0;border-radius:16px;'>"
            "<h2 style='color:#1348d6;margin-top:0;'>Welcome to {{site_name}}, {{merchant_name}}!</h2>"
            "<p>Your non-custodial direct-to-wallet merchant account (<b>{{merchant_email}}</b>) is active.</p>"
            "<ol style='line-height:1.8;'>"
            "<li>Add your receiving bKash, Nagad, Rocket, or Bank numbers under <b>Brands &amp; Wallets</b>.</li>"
            "<li>Install the <b>{{site_name}} SMS Bridge</b> Android app and scan your QR Pairing Code.</li>"
            "<li>Create a Smart Payment Link or connect your store via API / Sandbox.</li>"
            "</ol>"
            "<p><a href='{{site_url}}/dashboard/' style='display:inline-block;padding:11px 20px;background:#1348d6;color:#fff;text-decoration:none;border-radius:10px;font-weight:bold;'>Open Merchant Dashboard</a></p>"
            "<p style='font-size:12px;color:#64748b;'>Need help? Reply to {{support_email}} or use 24/7 Live Chat on {{site_url}}.</p>"
            "</div>"
        ),
    },
    {
        "slug": "email_2fa_otp",
        "name": "2FA Login Verification OTP",
        "subject": "{{otp_code}} is your {{site_name}} verification code",
        "placeholders_hint": "{{merchant_name}}, {{otp_code}}, {{ip_address}}, {{site_name}}",
        "body_html": (
            "<div style='font-family:Inter,Arial,sans-serif;max-width:540px;margin:0 auto;padding:24px;border:1px solid #e2e8f0;border-radius:16px;'>"
            "<h2 style='color:#0a1530;margin-top:0;'>{{site_name}} Two-Factor Security</h2>"
            "<p>Hello {{merchant_name}}, use the 6-digit verification code below to complete your sign-in:</p>"
            "<div style='font-size:28px;font-weight:900;letter-spacing:6px;padding:14px 20px;background:#f1f5fe;color:#1348d6;border-radius:12px;text-align:center;'>{{otp_code}}</div>"
            "<p style='font-size:12px;color:#64748b;margin-top:16px;'>Requested from IP: {{ip_address}} · Valid for 10 minutes.</p>"
            "</div>"
        ),
    },
    {
        "slug": "password_reset",
        "name": "Forgot Password Reset OTP",
        "subject": "Reset your {{site_name}} password (Code: {{otp_code}})",
        "placeholders_hint": "{{merchant_name}}, {{otp_code}}, {{site_name}}, {{site_url}}",
        "body_html": (
            "<div style='font-family:Inter,Arial,sans-serif;max-width:540px;margin:0 auto;padding:24px;border:1px solid #e2e8f0;border-radius:16px;'>"
            "<h2 style='color:#1348d6;margin-top:0;'>Password Reset Request</h2>"
            "<p>Enter this 6-digit reset code on the password recovery screen:</p>"
            "<div style='font-size:28px;font-weight:900;letter-spacing:6px;padding:14px 20px;background:#fef2f2;color:#dc2626;border-radius:12px;text-align:center;'>{{otp_code}}</div>"
            "<p style='font-size:12px;color:#64748b;margin-top:16px;'>If you did not request this, ignore this email—your account remains safe.</p>"
            "</div>"
        ),
    },
    {
        "slug": "payment_verified",
        "name": "Merchant Payment Verified Alert",
        "subject": "Payment Verified: ৳{{amount_bdt}} ({{invoice_id}}) via {{method}}",
        "placeholders_hint": "{{merchant_name}}, {{invoice_id}}, {{amount_bdt}}, {{method}}, {{trx_id}}, {{site_url}}",
        "body_html": (
            "<div style='font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;padding:24px;border:1px solid #e2e8f0;border-radius:16px;'>"
            "<h2 style='color:#059669;margin-top:0;'>✓ Payment Verified Instantly</h2>"
            "<p>Hello {{merchant_name}}, a direct-to-wallet payment has been verified on <b>{{site_name}}</b>:</p>"
            "<ul style='line-height:1.8;'>"
            "<li><b>Invoice:</b> {{invoice_id}}</li>"
            "<li><b>Amount:</b> ৳{{amount_bdt}}</li>"
            "<li><b>Method:</b> {{method}}</li>"
            "<li><b>TrxID / Proof:</b> <code>{{trx_id}}</code></li>"
            "</ul>"
            "<p><a href='{{site_url}}/dashboard/invoices/' style='color:#1348d6;font-weight:bold;'>View in Reconciliation Hub →</a></p>"
            "</div>"
        ),
    },
    {
        "slug": "support_reply",
        "name": "Live Support Ticket Reply",
        "subject": "[#{{ticket_id}}] New Support Reply from {{site_name}}",
        "placeholders_hint": "{{ticket_id}}, {{reply_body}}, {{site_name}}, {{site_url}}",
        "body_html": (
            "<div style='font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;padding:24px;border:1px solid #e2e8f0;border-radius:16px;'>"
            "<h3 style='color:#1348d6;margin-top:0;'>Support Desk Reply · Ticket #{{ticket_id}}</h3>"
            "<div style='padding:14px;background:#f8fafc;border-left:4px solid #1348d6;border-radius:8px;'>{{reply_body}}</div>"
            "<p style='font-size:12px;color:#64748b;margin-top:16px;'>Open Live Chat on <a href='{{site_url}}'>{{site_url}}</a> to continue the conversation.</p>"
            "</div>"
        ),
    },
    {
        "slug": "plan_activated",
        "name": "Subscription Plan Activated",
        "subject": "{{plan_name}} Activated on {{site_name}}!",
        "placeholders_hint": "{{merchant_name}}, {{plan_name}}, {{expires_at}}, {{site_name}}, {{site_url}}",
        "body_html": (
            "<div style='font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;padding:24px;border:1px solid #e2e8f0;border-radius:16px;'>"
            "<h2 style='color:#1348d6;margin-top:0;'>Subscription Activated: {{plan_name}}</h2>"
            "<p>Hello {{merchant_name}}, your <b>{{plan_name}}</b> subscription is now active until <b>{{expires_at}}</b>.</p>"
            "<p><a href='{{site_url}}/dashboard/billing/' style='color:#1348d6;font-weight:bold;'>View Billing &amp; Usage Meters →</a></p>"
            "</div>"
        ),
    },
]

DEFAULT_CANNED_REPLIES = [
    ("Greeting & Fast Help", "আসসালামু আলাইকুম! AltaslabPay সাপোর্টে স্বাগতম। আপনার সমস্যাটির বিবরণ বা স্ক্রিনশট দিন, আমরা এখনই চেক করছি।"),
    ("Android SMS Bridge Setup", "ড্যাশবোর্ডের 'Android SMS Bridge' মেনু থেকে সর্বশেষ APK ডাউনলোড করে QR Code স্ক্যান করলেই ১ ক্লিকে ডিভাইস পেয়ার হয়ে যাবে। Battery Saver অবশ্যই Unrestricted রাখবেন।"),
    ("Plan Upgrade Approved", "আপনার সাবস্ক্রিপশন পেমেন্ট ভেরিফাই করে প্ল্যান অ্যাক্টিভ করে দেওয়া হয়েছে! ড্যাশবোর্ড রিফ্রেশ করে চেক করুন।"),
    ("API & WooCommerce Help", "আমাদের API সম্পূর্ণ UddoktaPay drop-in কম্প্যাটিবল (/api/checkout-v2 এবং /api/verify-payment)। /docs/ পেজে রেডি কোড স্নিপেট দেওয়া আছে।"),
]

DEFAULT_METHODS = [
    {
        "code": "bkash",
        "name": "bKash",
        "category": "mfs",
        "brand_color": "#E2136E",
        "badge_text": "SMS Bridge Auto",
        "subtitle": "Personal / Agent / Merchant",
        "currency_mode": "BDT",
        "is_crypto": False,
        "is_onchain_rpc": False,
        "sms_senders": "BKASH,16247",
        "default_instructions": "Send exact BDT via bKash App (Send Money or Payment) to the number shown above, then enter the TrxID below.",
        "sort_order": 1,
    },
    {
        "code": "nagad",
        "name": "Nagad",
        "category": "mfs",
        "brand_color": "#F26B21",
        "badge_text": "SMS Bridge Auto",
        "subtitle": "Personal / Merchant",
        "currency_mode": "BDT",
        "is_crypto": False,
        "is_onchain_rpc": False,
        "sms_senders": "NAGAD,16167",
        "default_instructions": "Send exact BDT via Nagad App to the number above and submit your 8-character Nagad TxnID.",
        "sort_order": 2,
    },
    {
        "code": "rocket",
        "name": "Rocket",
        "category": "mfs",
        "brand_color": "#8C3494",
        "badge_text": "SMS Bridge Auto",
        "subtitle": "DBBL Mobile Banking",
        "currency_mode": "BDT",
        "is_crypto": False,
        "is_onchain_rpc": False,
        "sms_senders": "16216,ROCKET,DBBL",
        "default_instructions": "Send exact BDT via Rocket (*322# or App) to the number above and paste the Rocket TxnId.",
        "sort_order": 3,
    },
    {
        "code": "upay",
        "name": "Upay",
        "category": "mfs",
        "brand_color": "#0072BC",
        "badge_text": "SMS Bridge Auto",
        "subtitle": "UCB Fintech Wallet",
        "currency_mode": "BDT",
        "is_crypto": False,
        "is_onchain_rpc": False,
        "sms_senders": "UPAY,16268",
        "default_instructions": "Send exact BDT via Upay App and enter your TrxID below for instant verification.",
        "sort_order": 4,
    },
    {
        "code": "cellfin",
        "name": "CellFin",
        "category": "mfs",
        "brand_color": "#007A3D",
        "badge_text": "SMS Bridge Auto",
        "subtitle": "Islami Bank Digital Wallet",
        "currency_mode": "BDT",
        "is_crypto": False,
        "is_onchain_rpc": False,
        "sms_senders": "CELLFIN,IBBL,16259",
        "default_instructions": "Transfer exact BDT via IBBL CellFin to the merchant wallet and submit the SMS reference ID.",
        "sort_order": 5,
    },
    {
        "code": "tap",
        "name": "tap / OK Wallet",
        "category": "mfs",
        "brand_color": "#E4002B",
        "badge_text": "SMS Bridge Auto",
        "subtitle": "Instant Digital MFS",
        "currency_mode": "BDT",
        "is_crypto": False,
        "is_onchain_rpc": False,
        "sms_senders": "TAP,OKWALLET",
        "default_instructions": "Send exact BDT via tap or OK Wallet and enter the transaction reference ID.",
        "sort_order": 6,
    },
    {
        "code": "banglaqr",
        "name": "Bangla QR",
        "category": "bank",
        "brand_color": "#C81E1E",
        "badge_text": "QR + SMS Auto",
        "subtitle": "National QR Standard",
        "currency_mode": "BDT",
        "is_crypto": False,
        "is_onchain_rpc": False,
        "sms_senders": "BANGLAQR,NPSB,BANK",
        "default_instructions": "Scan the merchant Bangla QR from your banking app and enter the payment reference ID.",
        "sort_order": 7,
    },
    {
        "code": "bank",
        "name": "NPSB / Bank Transfer",
        "category": "bank",
        "brand_color": "#1D4ED8",
        "badge_text": "Bank SMS / Verify",
        "subtitle": "Islami / BRAC / City / DBBL",
        "currency_mode": "BDT",
        "is_crypto": False,
        "is_onchain_rpc": False,
        "sms_senders": "IBBL,BRAC,CITY,DBBL,EBL,MTB,NPSB,BANK",
        "default_instructions": "Make an instant NPSB bank transfer and enter your bank reference or sender account last 4 digits.",
        "sort_order": 8,
    },
    {
        "code": "usdt_trc20",
        "name": "USDT (TRC20)",
        "category": "crypto",
        "brand_color": "#26A17B",
        "badge_text": "100% TronGrid Auto",
        "subtitle": "TRON Network",
        "currency_mode": "USD",
        "is_crypto": True,
        "is_onchain_rpc": True,
        "sms_senders": "",
        "default_instructions": "Send exact USDT via TRON (TRC20) network and submit your 64-character Transaction Hash (TxHash).",
        "sort_order": 9,
    },
    {
        "code": "usdt_bep20",
        "name": "USDT (BEP20)",
        "category": "crypto",
        "brand_color": "#D99B00",
        "badge_text": "100% BSC RPC Auto",
        "subtitle": "BNB Smart Chain",
        "currency_mode": "USD",
        "is_crypto": True,
        "is_onchain_rpc": True,
        "sms_senders": "",
        "default_instructions": "Send exact USDT via BNB Smart Chain (BEP20) and paste your 0x... Transaction Hash (TxHash).",
        "sort_order": 10,
    },
    {
        "code": "usdt_polygon",
        "name": "USDT (Polygon)",
        "category": "crypto",
        "brand_color": "#8247E5",
        "badge_text": "100% Polygon RPC",
        "subtitle": "Polygon POS Network",
        "currency_mode": "USD",
        "is_crypto": True,
        "is_onchain_rpc": True,
        "sms_senders": "",
        "default_instructions": "Send exact USDT via Polygon POS network and paste your 0x... Transaction Hash (TxHash).",
        "sort_order": 11,
    },
    {
        "code": "binance_pay",
        "name": "Binance Pay UID",
        "category": "crypto",
        "brand_color": "#CA8A04",
        "badge_text": "Dashboard Approval",
        "subtitle": "Internal Zero-Fee UID",
        "currency_mode": "USD",
        "is_crypto": True,
        "is_onchain_rpc": False,
        "sms_senders": "",
        "default_instructions": "Send exact USDT via Binance Pay to the UID shown above and submit your Binance Order ID.",
        "sort_order": 12,
    },
]

DEFAULT_PLANS = [
    {
        "slug": "free-trial",
        "name": "3-Day Free Trial",
        "price_bdt": Decimal("0.00"),
        "duration_days": 3,
        "period_label": "3 Days",
        "max_brands": 1,
        "max_devices": 1,
        "max_tx": 50,
        "is_trial": True,
        "is_popular": False,
        "sort_order": 1,
    },
    {
        "slug": "starter-1m",
        "name": "Starter Monthly",
        "price_bdt": Decimal("150.00"),
        "duration_days": 30,
        "period_label": "1 Month",
        "max_brands": 2,
        "max_devices": 2,
        "max_tx": 0,
        "is_trial": False,
        "is_popular": False,
        "sort_order": 2,
    },
    {
        "slug": "growth-6m",
        "name": "Growth 6-Months",
        "price_bdt": Decimal("750.00"),
        "duration_days": 180,
        "period_label": "6 Months",
        "max_brands": 5,
        "max_devices": 5,
        "max_tx": 0,
        "is_trial": False,
        "is_popular": True,
        "sort_order": 3,
    },
    {
        "slug": "enterprise-12m",
        "name": "Enterprise Yearly",
        "price_bdt": Decimal("1500.00"),
        "duration_days": 365,
        "period_label": "12 Months",
        "max_brands": 9999,
        "max_devices": 9999,
        "max_tx": 0,
        "is_trial": False,
        "is_popular": False,
        "sort_order": 4,
    },
]


def ensure_seeded() -> PlatformConfig:
    global _SEEDED
    try:
        cfg, _ = PlatformConfig.objects.get_or_create(
            singleton_id=1,
            defaults={
                "site_name": "AltaslabPay",
                "public_domain": getattr(settings, "GATEWAY_PUBLIC_URL", "https://pay.altaslab.com") or "https://pay.altaslab.com",
                "support_email": "support@pay.altaslab.com",
                "support_telegram": "@altaslabAdmin",
                "smtp_from_email": "support@pay.altaslab.com",
                "smtp_from_name": "AltaslabPay",
                "crypto_mode": PlatformConfig.CRYPTO_PUBLIC_ON,
                "owner_sms_bridge_key": getattr(settings, "DEFAULT_OWNER_BRIDGE_KEY", "ALP-OWNER-VAULT-KEY"),
                "testimonials_json": json.dumps(DEFAULT_TESTIMONIALS, ensure_ascii=False),
            },
        )
        if not cfg.testimonials_json or cfg.testimonials_json == "[]":
            cfg.testimonials_json = json.dumps(DEFAULT_TESTIMONIALS, ensure_ascii=False)
            cfg.save(update_fields=["testimonials_json"])

        if not _SEEDED:
            if not PaymentMethodCatalog.objects.exists():
                for item in DEFAULT_METHODS:
                    PaymentMethodCatalog.objects.get_or_create(code=item["code"], defaults=item)
            if not SubscriptionPlan.objects.exists():
                for p in DEFAULT_PLANS:
                    SubscriptionPlan.objects.get_or_create(slug=p["slug"], defaults=p)
            if not EmailTemplate.objects.exists():
                for tmpl in DEFAULT_EMAIL_TEMPLATES:
                    EmailTemplate.objects.get_or_create(slug=tmpl["slug"], defaults=tmpl)
            if not CannedSupportReply.objects.exists():
                for idx, (title, body) in enumerate(DEFAULT_CANNED_REPLIES, start=1):
                    CannedSupportReply.objects.create(title=title, body_text=body, sort_order=idx * 5)
            _SEEDED = True
        return cfg
    except (OperationalError, ProgrammingError):
        return PlatformConfig(
            site_name="AltaslabPay",
            public_domain="https://pay.altaslab.com",
            support_email="support@pay.altaslab.com",
            crypto_mode=PlatformConfig.CRYPTO_PUBLIC_ON,
        )
