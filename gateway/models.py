"""
AltaslabPay — Dynamic PostgreSQL SaaS Database Models
Supports 100% Super Admin UI management for Branding, SMTP Email & Templates, Payment Channels,
SMS Regex & Balance Delta Verification, Plans & Coupons, APK Releases, Fraud Shield, RBAC & Live Support.
"""
import json
import secrets
from decimal import Decimal
from django.db import models
from django.utils import timezone


def gen_api_key() -> str:
    return "ap_live_" + secrets.token_hex(18)


def gen_test_api_key() -> str:
    return "ap_test_" + secrets.token_hex(18)


def gen_webhook_secret() -> str:
    return "whsec_" + secrets.token_hex(16)


def gen_device_key() -> str:
    return "ALP-" + secrets.token_hex(3).upper() + "-" + secrets.token_hex(3).upper()


def gen_link_slug() -> str:
    return "pay-" + secrets.token_hex(4)


def gen_ticket_id() -> str:
    return "SUP-" + str(secrets.randbelow(89999) + 10000)


class PlatformConfig(models.Model):
    CRYPTO_PUBLIC_ON = "PUBLIC_ON"
    CRYPTO_VIP_ONLY = "VIP_ONLY"
    CRYPTO_STEALTH_OFF = "STEALTH_OFF"

    CRYPTO_MODE_CHOICES = [
        (CRYPTO_PUBLIC_ON, "Publicly ON (Visible on Website & All Merchants)"),
        (CRYPTO_VIP_ONLY, "Stealth VIP Only (Hidden on Website; Enabled Only for Permitted Merchants)"),
        (CRYPTO_STEALTH_OFF, "Completely OFF (100% Hidden Everywhere)"),
    ]

    singleton_id = models.PositiveSmallIntegerField(default=1, unique=True)

    # Dynamic Branding, Domain & Public Contact
    site_name = models.CharField(max_length=80, default="AltaslabPay")
    site_tagline_en = models.CharField(max_length=120, default="Non-Custodial Payment Verification SaaS")
    site_tagline_bn = models.CharField(max_length=140, default="নন-কাস্টডিয়াল পেমেন্ট ভেরিফিকেশন SaaS")
    public_domain = models.CharField(max_length=200, default="https://pay.altaslab.com")
    custom_logo_path = models.CharField(max_length=260, default="", blank=True)
    support_email = models.CharField(max_length=140, default="support@pay.altaslab.com", blank=True)
    support_telegram = models.CharField(max_length=100, default="@altaslabAdmin", blank=True)
    support_whatsapp = models.CharField(max_length=80, default="", blank=True)

    # Crypto Stealth & Default FX
    crypto_mode = models.CharField(max_length=20, choices=CRYPTO_MODE_CHOICES, default=CRYPTO_PUBLIC_ON)
    default_usd_rate = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("122.00"))

    # Top Public Announcement, Merchant Broadcast & Global Maintenance Mode
    announcement_enabled = models.BooleanField(default=True)
    announcement_en = models.CharField(
        max_length=240,
        default="0% Commission · 3-Day Free Trial · Direct-to-Wallet Payment Verification",
    )
    announcement_bn = models.CharField(
        max_length=240,
        default="০% কমিশন · ৩ দিনের ফ্রি ট্রায়াল · সরাসরি নিজের ওয়ালেটে অটোমেটিক পেমেন্ট ভেরিফিকেশন",
    )

    merchant_broadcast_enabled = models.BooleanField(default=False)
    merchant_broadcast_level = models.CharField(max_length=20, default="info")  # info, warning, emerald
    merchant_broadcast_message = models.CharField(max_length=320, default="", blank=True)

    maintenance_mode = models.BooleanField(default=False)
    maintenance_message_en = models.CharField(
        max_length=300,
        default="AltaslabPay is undergoing scheduled database maintenance. We will be back online shortly.",
    )
    maintenance_message_bn = models.CharField(
        max_length=300,
        default="নির্ধারিত সিস্টেম মেইনটেন্যান্স চলছে। খুব দ্রুত সেবা আবার চালু হবে।",
    )

    allow_registration = models.BooleanField(default=True)

    # 100% Dynamic Super Admin SMTP Email Settings (Zero hardcoded credentials in repo)
    smtp_enabled = models.BooleanField(default=False)
    smtp_host = models.CharField(max_length=160, default="", blank=True)
    smtp_port = models.PositiveIntegerField(default=587)
    smtp_use_tls = models.BooleanField(default=True)
    smtp_use_ssl = models.BooleanField(default=False)
    smtp_username = models.CharField(max_length=160, default="", blank=True)
    smtp_password = models.CharField(max_length=240, default="", blank=True)
    smtp_from_email = models.CharField(max_length=160, default="support@pay.altaslab.com", blank=True)
    smtp_from_name = models.CharField(max_length=100, default="AltaslabPay", blank=True)
    email_notify_admin_on_signup = models.BooleanField(default=True)
    email_notify_merchant_on_paid = models.BooleanField(default=True)

    # Dynamic Android SMS Bridge APK Release Manager
    apk_version_name = models.CharField(max_length=32, default="4.0.0")
    apk_version_code = models.PositiveIntegerField(default=40)
    apk_download_url = models.CharField(max_length=300, default="/download/sms-bridge.apk", blank=True)
    apk_uploaded_path = models.CharField(max_length=260, default="", blank=True)
    apk_force_update = models.BooleanField(default=False)
    apk_changelog = models.TextField(
        default="• 1-Click QR Code Device Pairing\n• 0-Second Screen-Off Payment Capture\n• Dynamic Provider Whitelist Sync from pay.altaslab.com\n• Offline Retry Queue & On-Device OTP Shield",
        blank=True,
    )

    # Owner Subscription Fee Collection Wallets
    owner_sms_bridge_key = models.CharField(max_length=80, default="ALP-OWNER-VAULT-KEY")
    owner_bkash = models.CharField(max_length=60, default="01700-000000", blank=True)
    owner_nagad = models.CharField(max_length=60, default="01800-000000", blank=True)
    owner_rocket = models.CharField(max_length=60, default="01900-0000008", blank=True)
    owner_upay = models.CharField(max_length=60, default="01600-000000", blank=True)
    owner_bank = models.CharField(max_length=140, default="", blank=True)
    owner_usdt_trc20 = models.CharField(max_length=120, default="", blank=True)
    owner_usdt_bep20 = models.CharField(max_length=120, default="", blank=True)

    # Owner Alerts, Fraud Shield & Live Chat
    telegram_bot_token = models.CharField(max_length=140, default="", blank=True)
    telegram_chat_id = models.CharField(max_length=60, default="", blank=True)
    live_chat_enabled = models.BooleanField(default=True)
    third_party_widget_code = models.TextField(default="", blank=True)

    require_balance_delta_check = models.BooleanField(default=True)
    trx_brute_force_limit = models.PositiveSmallIntegerField(default=8)
    testimonials_json = models.TextField(default="[]", blank=True)

    updated_at = models.DateTimeField(auto_now=True)

    def is_public_crypto_visible(self) -> bool:
        return self.crypto_mode == self.CRYPTO_PUBLIC_ON

    def can_merchant_use_crypto(self, merchant) -> bool:
        if self.crypto_mode == self.CRYPTO_STEALTH_OFF:
            return False
        if self.crypto_mode == self.CRYPTO_PUBLIC_ON:
            return True
        return bool(merchant and getattr(merchant, "can_use_crypto", False))

    def logo_url(self) -> str:
        if self.custom_logo_path:
            return f"/media/{self.custom_logo_path.lstrip('/')}"
        return "/static/img/logo.png"

    def effective_apk_url(self) -> str:
        if self.apk_uploaded_path:
            return f"/media/{self.apk_uploaded_path.lstrip('/')}"
        return self.apk_download_url or "/download/sms-bridge.apk"

    def parsed_testimonials(self) -> list:
        try:
            items = json.loads(self.testimonials_json or "[]")
            return items if isinstance(items, list) else []
        except Exception:
            return []


class EmailTemplate(models.Model):
    slug = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    subject = models.CharField(max_length=200)
    body_html = models.TextField()
    placeholders_hint = models.CharField(max_length=240, default="", blank=True)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.name} ({self.slug})"


class EmailDeliveryLog(models.Model):
    recipient = models.CharField(max_length=160, db_index=True)
    subject = models.CharField(max_length=220)
    template_slug = models.CharField(max_length=60, default="custom")
    status = models.CharField(max_length=20, default="SENT")  # SENT or FAILED
    error_message = models.TextField(default="", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class PaymentMethodCatalog(models.Model):
    CAT_MFS = "mfs"
    CAT_BANK = "bank"
    CAT_CRYPTO = "crypto"

    CATEGORY_CHOICES = [
        (CAT_MFS, "BD Mobile Banking (MFS)"),
        (CAT_BANK, "Bank & Bangla QR"),
        (CAT_CRYPTO, "Crypto / Web3"),
    ]

    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=60)
    category = models.CharField(max_length=16, choices=CATEGORY_CHOICES, default=CAT_MFS)
    brand_color = models.CharField(max_length=20, default="#1348D6")
    badge_text = models.CharField(max_length=50, default="SMS Bridge Auto")
    subtitle = models.CharField(max_length=80, default="Personal / Merchant")
    currency_mode = models.CharField(max_length=8, default="BDT")  # BDT or USD
    is_crypto = models.BooleanField(default=False)
    is_onchain_rpc = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    sms_senders = models.CharField(max_length=180, default="", blank=True)
    custom_sms_regex = models.CharField(max_length=320, default="", blank=True)
    balance_regex = models.CharField(max_length=240, default="", blank=True)
    default_instructions = models.TextField(default="", blank=True)
    sort_order = models.PositiveIntegerField(default=10)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class SubscriptionPlan(models.Model):
    slug = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=60)
    price_bdt = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    duration_days = models.PositiveIntegerField(default=30)
    period_label = models.CharField(max_length=40, default="1 Month")
    max_brands = models.PositiveIntegerField(default=2)  # 9999 = Unlimited
    max_devices = models.PositiveIntegerField(default=2)  # 9999 = Unlimited
    max_tx = models.PositiveIntegerField(default=0)  # 0 = Unlimited
    features_text = models.TextField(default="", blank=True)
    is_trial = models.BooleanField(default=False)
    is_popular = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=10)

    class Meta:
        ordering = ["sort_order", "price_bdt"]

    def feature_list(self) -> list:
        if self.features_text.strip():
            return [x.strip() for x in self.features_text.splitlines() if x.strip()]
        b_lbl = "Unlimited Brands" if self.max_brands >= 999 else f"Up to {self.max_brands} Store Brand(s)"
        d_lbl = "Unlimited SMS Bridge Phones" if self.max_devices >= 999 else f"Up to {self.max_devices} Android Device(s)"
        t_lbl = "Unlimited 0% Fee Transactions" if self.max_tx == 0 else f"Up to {self.max_tx} Verified Orders"
        return [b_lbl, d_lbl, t_lbl, "Instant Direct-to-Wallet Settlement", "REST + UddoktaPay Drop-in API & Sandbox"]

    def __str__(self) -> str:
        return f"{self.name} (৳{self.price_bdt})"


class DiscountCoupon(models.Model):
    TYPE_PERCENT = "PERCENT"
    TYPE_FLAT = "FLAT"

    code = models.CharField(max_length=32, unique=True)
    discount_type = models.CharField(max_length=12, default=TYPE_PERCENT)  # PERCENT or FLAT
    discount_value = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("10.00"))
    discount_percent = models.PositiveSmallIntegerField(default=10)
    max_uses = models.PositiveIntegerField(default=100)
    used_count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def is_valid(self) -> bool:
        if not self.is_active:
            return False
        if self.max_uses > 0 and self.used_count >= self.max_uses:
            return False
        if self.expires_at and timezone.now() > self.expires_at:
            return False
        return True

    def compute_discount(self, base_bdt: Decimal) -> Decimal:
        if self.discount_type == self.TYPE_FLAT:
            return min(base_bdt - Decimal("1.00"), max(Decimal("0.00"), self.discount_value))
        pct = self.discount_value if self.discount_value > 0 else Decimal(self.discount_percent)
        return (base_bdt * pct / Decimal("100")).quantize(Decimal("0.01"))


class Merchant(models.Model):
    STATUS_ACTIVE = "ACTIVE"
    STATUS_TRIAL = "TRIAL"
    STATUS_SUSPENDED = "SUSPENDED"
    STATUS_BANNED = "BANNED"
    STATUS_FROZEN = "FROZEN"

    TFA_NONE = "NONE"
    TFA_EMAIL = "EMAIL_OTP"
    TFA_TOTP = "TOTP"

    business_name = models.CharField(max_length=120)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=40, default="", blank=True)
    password_hash = models.CharField(max_length=256)
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.SET_NULL, null=True, blank=True)
    plan_expires_at = models.DateTimeField(null=True, blank=True)
    used_free_trial = models.BooleanField(default=True)
    paid_direct_without_trial = models.BooleanField(default=False)
    tx_used_count = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, default=STATUS_TRIAL, db_index=True)
    status_reason = models.CharField(max_length=240, default="", blank=True)

    # Dynamic Super Admin Overrides & VIP Stealth Crypto Permission
    can_use_crypto = models.BooleanField(default=False)
    custom_max_brands = models.PositiveIntegerField(default=0)
    custom_max_devices = models.PositiveIntegerField(default=0)
    custom_max_tx = models.PositiveIntegerField(default=0)

    # Security, 2FA & Sandbox
    two_factor_mode = models.CharField(max_length=16, default=TFA_NONE)
    totp_secret = models.CharField(max_length=64, default="", blank=True)
    sandbox_mode = models.BooleanField(default=False)
    last_login_at = models.DateTimeField(null=True, blank=True)
    last_login_ip = models.CharField(max_length=64, default="", blank=True)

    # Multi-Channel Notifications
    email_alerts_enabled = models.BooleanField(default=True)
    telegram_bot_token = models.CharField(max_length=140, default="", blank=True)
    telegram_chat_id = models.CharField(max_length=60, default="", blank=True)
    discord_webhook_url = models.URLField(max_length=400, default="", blank=True)
    browser_push_enabled = models.BooleanField(default=True)

    notes = models.TextField(default="", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def effective_max_brands(self) -> int:
        if self.custom_max_brands > 0:
            return self.custom_max_brands
        return self.plan.max_brands if self.plan else 1

    def effective_max_devices(self) -> int:
        if self.custom_max_devices > 0:
            return self.custom_max_devices
        return self.plan.max_devices if self.plan else 1

    def effective_max_tx(self) -> int:
        if self.custom_max_tx > 0:
            return self.custom_max_tx
        return self.plan.max_tx if self.plan else 50

    def days_remaining(self) -> int:
        if not self.plan_expires_at:
            return 0
        delta = (self.plan_expires_at - timezone.now()).total_seconds()
        return max(0, int(delta // 86400) + (1 if delta % 86400 > 0 else 0))

    def is_blocked_status(self) -> bool:
        return self.status in (self.STATUS_SUSPENDED, self.STATUS_BANNED, self.STATUS_FROZEN)

    def is_subscription_valid(self) -> bool:
        if self.is_blocked_status():
            return False
        if self.plan_expires_at and timezone.now() > self.plan_expires_at:
            return False
        max_tx = self.effective_max_tx()
        if max_tx > 0 and self.tx_used_count >= max_tx:
            return False
        return True


class Brand(models.Model):
    merchant = models.ForeignKey(Merchant, on_delete=models.CASCADE, related_name="brands")
    name = models.CharField(max_length=120)
    logo_url = models.URLField(max_length=400, default="", blank=True)
    theme_color = models.CharField(max_length=20, default="#1348D6")
    support_contact = models.CharField(max_length=140, default="", blank=True)
    api_key = models.CharField(max_length=80, unique=True, default=gen_api_key)
    test_api_key = models.CharField(max_length=80, unique=True, default=gen_test_api_key)
    webhook_secret = models.CharField(max_length=80, default=gen_webhook_secret)
    webhook_url = models.URLField(max_length=400, default="", blank=True)
    usd_rate = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("122.00"))
    success_url = models.URLField(max_length=400, default="", blank=True)
    cancel_url = models.URLField(max_length=400, default="", blank=True)
    telegram_bot_token = models.CharField(max_length=140, default="", blank=True)
    telegram_chat_id = models.CharField(max_length=60, default="", blank=True)
    discord_webhook_url = models.URLField(max_length=400, default="", blank=True)
    email_alerts_enabled = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


class MerchantStaff(models.Model):
    ROLE_OWNER = "OWNER"
    ROLE_ADMIN = "ADMIN"
    ROLE_SUPPORT = "SUPPORT"
    ROLE_VIEWER = "VIEWER"

    ROLE_CHOICES = [
        (ROLE_OWNER, "Owner (Full Access)"),
        (ROLE_ADMIN, "Admin (Brands, Devices, Orders, Webhooks)"),
        (ROLE_SUPPORT, "Support (View & Verify/Approve Orders Only)"),
        (ROLE_VIEWER, "Viewer (Read-Only Analytics & Invoices)"),
    ]

    merchant = models.ForeignKey(Merchant, on_delete=models.CASCADE, related_name="staff_members")
    brand = models.ForeignKey(Brand, on_delete=models.SET_NULL, null=True, blank=True, related_name="staff_members")
    full_name = models.CharField(max_length=100)
    email = models.EmailField(unique=True)
    password_hash = models.CharField(max_length=256)
    role = models.CharField(max_length=16, choices=ROLE_CHOICES, default=ROLE_SUPPORT)
    is_active = models.BooleanField(default=True)
    last_login_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def can_verify_orders(self) -> bool:
        return self.role in (self.ROLE_OWNER, self.ROLE_ADMIN, self.ROLE_SUPPORT)

    def can_manage_keys_or_brands(self) -> bool:
        return self.role in (self.ROLE_OWNER, self.ROLE_ADMIN)


class MerchantSession(models.Model):
    merchant = models.ForeignKey(Merchant, on_delete=models.CASCADE, related_name="active_sessions")
    staff = models.ForeignKey(MerchantStaff, on_delete=models.CASCADE, null=True, blank=True)
    session_key = models.CharField(max_length=80, unique=True, db_index=True)
    ip_address = models.CharField(max_length=64, default="", blank=True)
    user_agent = models.CharField(max_length=240, default="", blank=True)
    last_seen_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-last_seen_at"]


class AuthOtpToken(models.Model):
    PURPOSE_2FA = "LOGIN_2FA"
    PURPOSE_RESET = "PASSWORD_RESET"

    email = models.EmailField(db_index=True)
    purpose = models.CharField(max_length=24, default=PURPOSE_2FA)
    otp_code = models.CharField(max_length=12)
    ip_address = models.CharField(max_length=64, default="", blank=True)
    is_used = models.BooleanField(default=False)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    def is_valid(self) -> bool:
        return (not self.is_used) and timezone.now() <= self.expires_at


class MerchantWallet(models.Model):
    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="wallets")
    method = models.ForeignKey(PaymentMethodCatalog, on_delete=models.CASCADE)
    account_number = models.CharField(max_length=180)
    account_type = models.CharField(max_length=40, default="Personal")
    custom_instructions = models.TextField(default="", blank=True)
    is_enabled = models.BooleanField(default=True)

    class Meta:
        unique_together = [("brand", "method")]
        ordering = ["method__sort_order", "id"]


class SmsBridgeDevice(models.Model):
    merchant = models.ForeignKey(Merchant, on_delete=models.CASCADE, related_name="devices")
    device_name = models.CharField(max_length=80, default="Primary Android SIM Phone")
    device_key = models.CharField(max_length=64, unique=True, default=gen_device_key)
    app_version = models.CharField(max_length=32, default="", blank=True)
    last_ip = models.CharField(max_length=64, default="", blank=True)
    last_battery = models.IntegerField(default=100)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    total_sms_received = models.PositiveIntegerField(default=0)
    offline_alert_sent = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def is_online(self) -> bool:
        if not self.last_seen_at:
            return False
        return (timezone.now() - self.last_seen_at).total_seconds() < 1800

    def masked_key(self) -> str:
        k = self.device_key or ""
        if len(k) <= 8:
            return k
        return f"{k[:7]}••••{k[-4:]}"


class IncomingSmsLog(models.Model):
    BAL_VERIFIED = "VERIFIED"
    BAL_FIRST = "FIRST_SMS"
    BAL_MISMATCH = "MISMATCH_FLAGGED"
    BAL_UNAVAILABLE = "NO_BALANCE_TEXT"

    merchant = models.ForeignKey(Merchant, on_delete=models.CASCADE, null=True, blank=True, related_name="sms_logs")
    is_owner_vault = models.BooleanField(default=False)
    is_sandbox = models.BooleanField(default=False)
    device_key = models.CharField(max_length=80, db_index=True)
    sender = models.CharField(max_length=80)
    raw_message = models.TextField()
    detected_method = models.CharField(max_length=40, default="", blank=True)
    parsed_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    parsed_trx_id = models.CharField(max_length=80, db_index=True, default="", blank=True)

    # Balance Delta Anti-Fake-SMS Verification
    parsed_balance = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    previous_balance = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    balance_check_status = models.CharField(max_length=24, default=BAL_UNAVAILABLE)
    balance_note = models.CharField(max_length=220, default="", blank=True)

    is_claimed = models.BooleanField(default=False, db_index=True)
    matched_invoice_id = models.CharField(max_length=50, default="", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["device_key", "parsed_trx_id"]),
            models.Index(fields=["merchant", "is_claimed", "parsed_trx_id"]),
            models.Index(fields=["merchant", "detected_method", "-created_at"]),
        ]


class PaymentLink(models.Model):
    slug = models.SlugField(max_length=48, unique=True, default=gen_link_slug, db_index=True)
    merchant = models.ForeignKey(Merchant, on_delete=models.CASCADE, related_name="payment_links")
    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="payment_links")
    title = models.CharField(max_length=160)
    description = models.TextField(default="", blank=True)
    allow_custom_amount = models.BooleanField(default=False)
    amount_bdt = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    currency = models.CharField(max_length=10, default="BDT")
    max_uses = models.PositiveIntegerField(default=0)  # 0 = Unlimited
    used_count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(null=True, blank=True)
    success_url = models.URLField(max_length=400, default="", blank=True)
    cancel_url = models.URLField(max_length=400, default="", blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def is_usable(self) -> bool:
        if not self.is_active:
            return False
        if self.max_uses > 0 and self.used_count >= self.max_uses:
            return False
        if self.expires_at and timezone.now() > self.expires_at:
            return False
        return True


class Invoice(models.Model):
    STATUS_PENDING = "PENDING"
    STATUS_REVIEW = "REVIEW"
    STATUS_PAID = "PAID"
    STATUS_FLAGGED = "FLAGGED"
    STATUS_REFUNDED = "REFUNDED"
    STATUS_REJECTED = "REJECTED"
    STATUS_EXPIRED = "EXPIRED"

    invoice_id = models.CharField(max_length=48, unique=True, db_index=True)
    is_plan_upgrade = models.BooleanField(default=False)
    is_sandbox = models.BooleanField(default=False, db_index=True)
    target_plan = models.ForeignKey(SubscriptionPlan, on_delete=models.SET_NULL, null=True, blank=True)
    coupon_code = models.CharField(max_length=32, default="", blank=True)
    payment_link = models.ForeignKey(PaymentLink, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoices")

    merchant = models.ForeignKey(Merchant, on_delete=models.CASCADE, related_name="invoices")
    brand = models.ForeignKey(Brand, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoices")
    matched_sms = models.ForeignKey(IncomingSmsLog, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoices")

    order_id = models.CharField(max_length=100, default="", blank=True)
    product_name = models.CharField(max_length=180, default="Online Payment")
    customer_name = models.CharField(max_length=120, default="Customer", blank=True)
    customer_email = models.CharField(max_length=140, default="", blank=True)
    customer_phone = models.CharField(max_length=48, default="", blank=True)

    amount_bdt = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    amount_usd = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    currency = models.CharField(max_length=10, default="BDT")

    status = models.CharField(max_length=16, default=STATUS_PENDING, db_index=True)
    selected_method_code = models.CharField(max_length=40, default="", blank=True)
    submitted_proof = models.CharField(max_length=160, default="", blank=True, db_index=True)
    payer_info = models.CharField(max_length=120, default="", blank=True)
    verification_note = models.CharField(max_length=240, default="", blank=True)
    manual_audit_note = models.CharField(max_length=240, default="", blank=True)
    balance_delta_status = models.CharField(max_length=28, default="UNCHECKED", blank=True)

    customer_ip = models.CharField(max_length=64, default="", blank=True)
    customer_user_agent = models.CharField(max_length=240, default="", blank=True)

    metadata_json = models.TextField(default="{}", blank=True)
    webhook_url = models.URLField(max_length=400, default="", blank=True)
    redirect_url = models.URLField(max_length=400, default="", blank=True)
    cancel_url = models.URLField(max_length=400, default="", blank=True)

    webhook_delivered = models.BooleanField(default=False)
    webhook_http_code = models.IntegerField(default=0)
    webhook_response = models.TextField(default="", blank=True)
    webhook_attempts = models.PositiveSmallIntegerField(default=0)

    paid_at = models.DateTimeField(null=True, blank=True)
    refunded_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["merchant", "status", "-created_at"]),
            models.Index(fields=["status", "submitted_proof"]),
            models.Index(fields=["merchant", "is_plan_upgrade", "-created_at"]),
        ]


class WebhookDeliveryLog(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="webhook_logs")
    merchant = models.ForeignKey(Merchant, on_delete=models.CASCADE, related_name="webhook_logs")
    brand = models.ForeignKey(Brand, on_delete=models.SET_NULL, null=True, blank=True)
    event_type = models.CharField(max_length=48, default="payment.verified")
    target_url = models.URLField(max_length=400)
    request_payload = models.TextField(default="", blank=True)
    http_status = models.IntegerField(default=0)
    response_preview = models.TextField(default="", blank=True)
    latency_ms = models.PositiveIntegerField(default=0)
    attempt_number = models.PositiveSmallIntegerField(default=1)
    is_success = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class SupportThread(models.Model):
    STATUS_OPEN = "OPEN"
    STATUS_WAITING = "WAITING"
    STATUS_RESOLVED = "RESOLVED"

    ticket_id = models.CharField(max_length=24, unique=True, default=gen_ticket_id, db_index=True)
    session_token = models.CharField(max_length=64, unique=True, db_index=True)
    merchant = models.ForeignKey(Merchant, on_delete=models.SET_NULL, null=True, blank=True)
    visitor_label = models.CharField(max_length=120, default="Visitor")
    visitor_email = models.CharField(max_length=140, default="", blank=True)
    status = models.CharField(max_length=16, default=STATUS_OPEN, db_index=True)
    admin_private_note = models.TextField(default="", blank=True)
    unread_for_admin = models.BooleanField(default=True)
    unread_for_visitor = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]


class SupportMessage(models.Model):
    thread = models.ForeignKey(SupportThread, on_delete=models.CASCADE, related_name="messages")
    sender_role = models.CharField(max_length=16, default="visitor")  # visitor or admin
    sender_name = models.CharField(max_length=80, default="", blank=True)
    body = models.TextField(default="", blank=True)
    attachment_path = models.CharField(max_length=260, default="", blank=True)
    attachment_name = models.CharField(max_length=160, default="", blank=True)
    attachment_type = models.CharField(max_length=20, default="", blank=True)  # image or pdf
    is_seen = models.BooleanField(default=False)
    seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def attachment_url(self) -> str:
        if not self.attachment_path:
            return ""
        return f"/media/{self.attachment_path.lstrip('/')}"


class CannedSupportReply(models.Model):
    title = models.CharField(max_length=80)
    body_text = models.TextField()
    sort_order = models.PositiveSmallIntegerField(default=10)

    class Meta:
        ordering = ["sort_order", "id"]


class SecurityAnomaly(models.Model):
    TYPE_BALANCE_MISMATCH = "FAKE_SMS_BALANCE_MISMATCH"
    TYPE_BRUTE_FORCE = "TRX_BRUTE_FORCE"
    TYPE_REPLAY = "DUPLICATE_TRX_REPLAY"
    TYPE_RATE_LIMIT = "API_ABUSE"

    SEV_MEDIUM = "MEDIUM"
    SEV_HIGH = "HIGH"
    SEV_CRITICAL = "CRITICAL"

    merchant = models.ForeignKey(Merchant, on_delete=models.SET_NULL, null=True, blank=True, related_name="anomalies")
    invoice = models.ForeignKey(Invoice, on_delete=models.SET_NULL, null=True, blank=True)
    anomaly_type = models.CharField(max_length=40, db_index=True)
    severity = models.CharField(max_length=16, default=SEV_HIGH)
    ip_address = models.CharField(max_length=64, default="", blank=True, db_index=True)
    detail = models.TextField()
    is_resolved = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class BlockedIp(models.Model):
    ip_address = models.CharField(max_length=64, unique=True, db_index=True)
    reason = models.CharField(max_length=220, default="Blocked by Fraud Shield")
    blocked_by = models.CharField(max_length=80, default="SUPER_ADMIN")
    expires_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class VaultStaff(models.Model):
    ROLE_SUPER_ADMIN = "SUPER_ADMIN"
    ROLE_SUPPORT = "SUPPORT_AGENT"
    ROLE_FINANCE = "FINANCE"
    ROLE_TECH_OPS = "TECH_OPS"

    ROLE_CHOICES = [
        (ROLE_SUPER_ADMIN, "Super Admin (Full Control)"),
        (ROLE_SUPPORT, "Support Agent (Tickets & Read-Only Merchant View)"),
        (ROLE_FINANCE, "Finance (Billing Approvals, Plans & Coupons)"),
        (ROLE_TECH_OPS, "Tech Ops (System Health, Gateways, Webhooks & APK)"),
    ]

    username = models.CharField(max_length=64, unique=True)
    password_hash = models.CharField(max_length=256)
    role = models.CharField(max_length=24, choices=ROLE_CHOICES, default=ROLE_SUPPORT)
    totp_secret = models.CharField(max_length=64, default="", blank=True)
    is_active = models.BooleanField(default=True)
    last_login_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["username"]


class AuditLog(models.Model):
    actor = models.CharField(max_length=100)
    actor_role = models.CharField(max_length=32, default="", blank=True)
    action = models.CharField(max_length=160)
    target_merchant = models.CharField(max_length=140, default="", blank=True)
    ip_address = models.CharField(max_length=64, default="", blank=True)
    before_json = models.TextField(default="", blank=True)
    after_json = models.TextField(default="", blank=True)
    detail = models.TextField(default="", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
