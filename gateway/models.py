"""
AltaslabPay v4 — Dynamic SaaS Database Models
"""
import secrets
from decimal import Decimal
from django.db import models
from django.utils import timezone


def gen_api_key() -> str:
    return "ap_live_" + secrets.token_hex(18)


def gen_webhook_secret() -> str:
    return "whsec_" + secrets.token_hex(16)


def gen_device_key() -> str:
    return "ALP-" + secrets.token_hex(3).upper() + "-" + secrets.token_hex(3).upper()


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
    site_name = models.CharField(max_length=80, default="AltaslabPay")
    crypto_mode = models.CharField(max_length=20, choices=CRYPTO_MODE_CHOICES, default=CRYPTO_PUBLIC_ON)
    default_usd_rate = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("122.00"))

    announcement_enabled = models.BooleanField(default=True)
    announcement_en = models.CharField(
        max_length=240,
        default="0% Commission · 3-Day Free Trial · Direct-to-Wallet Payment Automation",
    )
    announcement_bn = models.CharField(
        max_length=240,
        default="০% কমিশন · ৩ দিনের ফ্রি ট্রায়াল · সরাসরি নিজের ওয়ালেটে অটোমেটিক পেমেন্ট",
    )

    allow_registration = models.BooleanField(default=True)
    owner_sms_bridge_key = models.CharField(max_length=80, default="ALP-OWNER-VAULT-KEY")
    owner_bkash = models.CharField(max_length=60, default="01700-000000", blank=True)
    owner_nagad = models.CharField(max_length=60, default="01800-000000", blank=True)
    owner_rocket = models.CharField(max_length=60, default="01900-0000008", blank=True)
    owner_upay = models.CharField(max_length=60, default="01600-000000", blank=True)
    owner_bank = models.CharField(max_length=140, default="", blank=True)
    owner_usdt_trc20 = models.CharField(max_length=120, default="", blank=True)
    owner_usdt_bep20 = models.CharField(max_length=120, default="", blank=True)

    telegram_bot_token = models.CharField(max_length=140, default="", blank=True)
    telegram_chat_id = models.CharField(max_length=60, default="", blank=True)
    live_chat_enabled = models.BooleanField(default=True)
    third_party_widget_code = models.TextField(default="", blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def is_public_crypto_visible(self) -> bool:
        return self.crypto_mode == self.CRYPTO_PUBLIC_ON

    def can_merchant_use_crypto(self, merchant) -> bool:
        if self.crypto_mode == self.CRYPTO_STEALTH_OFF:
            return False
        if self.crypto_mode == self.CRYPTO_PUBLIC_ON:
            return True
        return bool(merchant and getattr(merchant, "can_use_crypto", False))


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
    sms_senders = models.CharField(max_length=160, default="", blank=True)
    custom_sms_regex = models.CharField(max_length=260, default="", blank=True)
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
    is_trial = models.BooleanField(default=False)
    is_popular = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=10)

    class Meta:
        ordering = ["sort_order", "price_bdt"]

    def __str__(self) -> str:
        return f"{self.name} (৳{self.price_bdt})"


class DiscountCoupon(models.Model):
    code = models.CharField(max_length=32, unique=True)
    discount_percent = models.PositiveSmallIntegerField(default=10)
    max_uses = models.PositiveIntegerField(default=100)
    used_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def is_valid(self) -> bool:
        return self.is_active and (self.max_uses == 0 or self.used_count < self.max_uses)


class Merchant(models.Model):
    STATUS_ACTIVE = "ACTIVE"
    STATUS_TRIAL = "TRIAL"
    STATUS_SUSPENDED = "SUSPENDED"

    business_name = models.CharField(max_length=120)
    email = models.EmailField(unique=True)
    password_hash = models.CharField(max_length=256)
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.SET_NULL, null=True, blank=True)
    plan_expires_at = models.DateTimeField(null=True, blank=True)
    used_free_trial = models.BooleanField(default=True)
    paid_direct_without_trial = models.BooleanField(default=False)
    tx_used_count = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, default=STATUS_TRIAL)

    # Dynamic Super Admin Overrides & VIP Stealth Crypto Permission
    can_use_crypto = models.BooleanField(default=False)
    custom_max_brands = models.PositiveIntegerField(default=0)  # 0 = use plan default
    custom_max_devices = models.PositiveIntegerField(default=0)  # 0 = use plan default

    telegram_bot_token = models.CharField(max_length=140, default="", blank=True)
    telegram_chat_id = models.CharField(max_length=60, default="", blank=True)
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
        return self.plan.max_tx if self.plan else 50

    def days_remaining(self) -> int:
        if not self.plan_expires_at:
            return 0
        delta = (self.plan_expires_at - timezone.now()).total_seconds()
        return max(0, int(delta // 86400) + (1 if delta % 86400 > 0 else 0))

    def is_subscription_valid(self) -> bool:
        if self.status == self.STATUS_SUSPENDED:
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
    api_key = models.CharField(max_length=80, unique=True, default=gen_api_key)
    webhook_secret = models.CharField(max_length=80, default=gen_webhook_secret)
    webhook_url = models.URLField(max_length=400, default="", blank=True)
    usd_rate = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("122.00"))
    success_url = models.URLField(max_length=400, default="", blank=True)
    cancel_url = models.URLField(max_length=400, default="", blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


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
    last_battery = models.IntegerField(default=100)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    total_sms_received = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def is_online(self) -> bool:
        if not self.last_seen_at:
            return False
        return (timezone.now() - self.last_seen_at).total_seconds() < 3600


class IncomingSmsLog(models.Model):
    merchant = models.ForeignKey(Merchant, on_delete=models.CASCADE, null=True, blank=True, related_name="sms_logs")
    is_owner_vault = models.BooleanField(default=False)
    device_key = models.CharField(max_length=80, db_index=True)
    sender = models.CharField(max_length=80)
    raw_message = models.TextField()
    detected_method = models.CharField(max_length=40, default="", blank=True)
    parsed_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    parsed_trx_id = models.CharField(max_length=80, db_index=True, default="", blank=True)
    is_claimed = models.BooleanField(default=False)
    matched_invoice_id = models.CharField(max_length=50, default="", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Invoice(models.Model):
    STATUS_PENDING = "PENDING"
    STATUS_REVIEW = "REVIEW"
    STATUS_PAID = "PAID"
    STATUS_REJECTED = "REJECTED"
    STATUS_EXPIRED = "EXPIRED"

    invoice_id = models.CharField(max_length=48, unique=True, db_index=True)
    is_plan_upgrade = models.BooleanField(default=False)
    target_plan = models.ForeignKey(SubscriptionPlan, on_delete=models.SET_NULL, null=True, blank=True)
    coupon_code = models.CharField(max_length=32, default="", blank=True)

    merchant = models.ForeignKey(Merchant, on_delete=models.CASCADE, related_name="invoices")
    brand = models.ForeignKey(Brand, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoices")

    order_id = models.CharField(max_length=100, default="", blank=True)
    product_name = models.CharField(max_length=180, default="Online Payment")
    customer_name = models.CharField(max_length=120, default="Customer", blank=True)
    customer_email = models.CharField(max_length=140, default="", blank=True)

    amount_bdt = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    amount_usd = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    currency = models.CharField(max_length=10, default="BDT")

    status = models.CharField(max_length=16, default=STATUS_PENDING, db_index=True)
    selected_method_code = models.CharField(max_length=40, default="", blank=True)
    submitted_proof = models.CharField(max_length=160, default="", blank=True, db_index=True)
    payer_info = models.CharField(max_length=120, default="", blank=True)
    verification_note = models.CharField(max_length=240, default="", blank=True)

    metadata_json = models.TextField(default="{}", blank=True)
    webhook_url = models.URLField(max_length=400, default="", blank=True)
    redirect_url = models.URLField(max_length=400, default="", blank=True)
    cancel_url = models.URLField(max_length=400, default="", blank=True)

    webhook_delivered = models.BooleanField(default=False)
    webhook_http_code = models.IntegerField(default=0)
    webhook_response = models.TextField(default="", blank=True)
    webhook_attempts = models.PositiveSmallIntegerField(default=0)

    paid_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class SupportThread(models.Model):
    session_token = models.CharField(max_length=64, unique=True, db_index=True)
    merchant = models.ForeignKey(Merchant, on_delete=models.SET_NULL, null=True, blank=True)
    visitor_label = models.CharField(max_length=120, default="Visitor")
    unread_for_admin = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]


class SupportMessage(models.Model):
    thread = models.ForeignKey(SupportThread, on_delete=models.CASCADE, related_name="messages")
    sender_role = models.CharField(max_length=16, default="visitor")  # visitor or admin
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class AuditLog(models.Model):
    actor = models.CharField(max_length=80)
    action = models.CharField(max_length=160)
    detail = models.TextField(default="", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
