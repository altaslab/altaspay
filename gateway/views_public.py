"""
Public Website Views: Landing, Pricing, Developer Docs, Auth (Login/Register/Logout), Logo, and 8 Legal Pages.
"""
import hashlib
import hmac
import secrets
from datetime import timedelta
from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.conf import settings
from django.utils import timezone

from .models import AuditLog, Brand, Merchant, PaymentMethodCatalog, SmsBridgeDevice, SubscriptionPlan
from .seed import ensure_seeded


def hash_password(raw_pw: str) -> str:
    salt = secrets.token_hex(12)
    dk = hashlib.pbkdf2_hmac("sha256", raw_pw.encode("utf-8"), salt.encode("utf-8"), 150000).hex()
    return f"pbkdf2_sha256${salt}${dk}"


def check_password(raw_pw: str, stored: str) -> bool:
    try:
        _, salt, dk = (stored or "").split("$", 2)
        cand = hashlib.pbkdf2_hmac("sha256", raw_pw.encode("utf-8"), salt.encode("utf-8"), 150000).hex()
        return hmac.compare_digest(cand, dk)
    except Exception:
        return False


def serve_logo(request):
    logo_path = settings.BASE_DIR / "static" / "img" / "logo.jpg"
    if not logo_path.exists():
        raise Http404("Logo not found")
    return FileResponse(open(logo_path, "rb"), content_type="image/jpeg")


def landing_view(request):
    cfg = ensure_seeded()
    plans = SubscriptionPlan.objects.filter(is_active=True)

    # Marquee lists adapt dynamically to Crypto Stealth Mode!
    row1_brands = [
        {"name": "bKash", "color": "#E2136E"},
        {"name": "Nagad", "color": "#F26B21"},
        {"name": "Rocket", "color": "#8C3494"},
        {"name": "Upay", "color": "#0072BC"},
        {"name": "CellFin", "color": "#007A3D"},
        {"name": "tap", "color": "#E4002B"},
        {"name": "OK Wallet", "color": "#F58220"},
        {"name": "mCash", "color": "#1F7A3A"},
        {"name": "MYcash", "color": "#00A859"},
        {"name": "SureCash", "color": "#E30613"},
        {"name": "iPay", "color": "#5B2D8E"},
        {"name": "Pocket", "color": "#0F4C81"},
    ]
    row2_brands = [
        {"name": "Bangla QR", "color": "#C81E1E"},
        {"name": "NPSB Instant", "color": "#1D4ED8"},
        {"name": "Islami Bank", "color": "#00793A"},
        {"name": "BRAC Bank", "color": "#0B63B0"},
        {"name": "City Touch", "color": "#D2232A"},
        {"name": "DBBL Nexus", "color": "#00843D"},
        {"name": "Eastern Bank", "color": "#1E3A8A"},
        {"name": "Bank Asia", "color": "#1C5FAF"},
        {"name": "MTB", "color": "#B30838"},
        {"name": "Prime Bank", "color": "#1B7F3B"},
    ]
    if cfg.is_public_crypto_visible():
        row2_brands.extend([
            {"name": "USDT TRC20", "color": "#26A17B"},
            {"name": "USDT BEP20", "color": "#D99B00"},
            {"name": "USDT Polygon", "color": "#8247E5"},
            {"name": "Binance Pay", "color": "#CA8A04"},
        ])

    return render(
        request,
        "public/index.html",
        {
            "plans": plans,
            "row1_brands": row1_brands,
            "row2_brands": row2_brands,
        },
    )


def pricing_view(request):
    ensure_seeded()
    plans = SubscriptionPlan.objects.filter(is_active=True)
    return render(request, "public/pricing.html", {"plans": plans})


def docs_view(request):
    ensure_seeded()
    base_url = settings.GATEWAY_PUBLIC_URL or request.build_absolute_uri("/").rstrip("/")
    return render(request, "public/docs.html", {"base_url": base_url})


def register_view(request):
    cfg = ensure_seeded()
    if request.session.get("merchant_id"):
        return redirect("dashboard_overview")

    if request.method == "POST":
        if not cfg.allow_registration:
            messages.error(request, "New merchant registrations are temporarily paused.")
            return redirect("register")

        bname = (request.POST.get("business_name") or "").strip()
        email = (request.POST.get("email") or "").strip().lower()
        pw = request.POST.get("password") or ""

        if not bname or not email or len(pw) < 6:
            messages.error(request, "Provide store name, valid email, and a password (min 6 chars).")
            return redirect("register")

        if Merchant.objects.filter(email=email).exists():
            messages.error(request, "An account with this email already exists. Please sign in.")
            return redirect("login")

        trial_plan = SubscriptionPlan.objects.filter(is_trial=True, is_active=True).first()
        if not trial_plan:
            trial_plan = SubscriptionPlan.objects.filter(is_active=True).order_by("price_bdt").first()

        days = trial_plan.duration_days if trial_plan else 3
        merchant = Merchant.objects.create(
            business_name=bname,
            email=email,
            password_hash=hash_password(pw),
            plan=trial_plan,
            plan_expires_at=timezone.now() + timedelta(days=days),
            used_free_trial=bool(trial_plan and trial_plan.is_trial),
            status=Merchant.STATUS_TRIAL if (trial_plan and trial_plan.is_trial) else Merchant.STATUS_ACTIVE,
        )
        # Create starter brand & starter SMS Bridge device key automatically
        Brand.objects.create(merchant=merchant, name=bname, usd_rate=cfg.default_usd_rate)
        SmsBridgeDevice.objects.create(merchant=merchant, device_name="Primary SIM Phone")
        AuditLog.objects.create(actor=email, action="Merchant Registered", detail=bname)

        request.session["merchant_id"] = merchant.id
        messages.success(request, f"Welcome to {cfg.site_name}! Your account is ready.")
        return redirect("dashboard_overview")

    return render(request, "public/auth.html", {"auth_mode": "register"})


def login_view(request):
    ensure_seeded()
    if request.session.get("merchant_id"):
        return redirect("dashboard_overview")

    if request.method == "POST":
        email = (request.POST.get("email") or "").strip().lower()
        pw = request.POST.get("password") or ""
        merchant = Merchant.objects.filter(email=email).first()
        if not merchant or not check_password(pw, merchant.password_hash):
            messages.error(request, "Invalid email or password.")
            return redirect("login")
        if merchant.status == Merchant.STATUS_SUSPENDED:
            messages.error(request, "Your merchant account is suspended. Contact Live Support.")
            return redirect("login")

        request.session["merchant_id"] = merchant.id
        request.session.pop("impersonated_by_vault", None)
        return redirect("dashboard_overview")

    return render(request, "public/auth.html", {"auth_mode": "login"})


def logout_view(request):
    was_imp = request.session.pop("impersonated_by_vault", None)
    request.session.pop("merchant_id", None)
    if was_imp and request.session.get("is_vault_admin"):
        return redirect("vault_merchants")
    return redirect("landing")


LEGAL_PAGES = {
    "terms": (
        "Terms of Service",
        "AltaslabPay operates strictly as non-custodial transaction verification software. Merchants connect their own wallet accounts and remain solely responsible for order fulfillment, tax obligations, and compliance with applicable laws in Bangladesh.",
    ),
    "privacy-policy": (
        "Privacy & On-Device OTP Filter Policy",
        "AltaslabPay respects merchant and customer privacy. Our companion Android SMS Bridge filters sender IDs locally on the phone—only payment notifications from configured MFS/Bank senders are forwarded, while personal SMS messages and OTP codes never leave the device.",
    ),
    "refund-policy": (
        "Subscription Refund Policy",
        "Direct paid SaaS subscriptions purchased without prior use of the 3-Day Free Trial qualify for a refund request within 3 days via Live Support Chat. Subscription upgrades purchased after testing the 3-Day Free Trial are non-refundable. Customer product refunds are handled directly by the respective merchant.",
    ),
    "disclaimer": (
        "Non-Custodial Software Disclosure",
        "AltaslabPay is an independent personal non-custodial SaaS software platform in Bangladesh—not a bank, MFS issuer, or custodial payment aggregator. Zero customer or merchant funds ever enter, pass through, or rest in AltaslabPay accounts.",
    ),
    "acceptable-use": (
        "Acceptable Use Policy",
        "Merchants may only use AltaslabPay for lawful digital products, e-commerce goods, software subscriptions, and legitimate services. Fraudulent, illegal, or prohibited activities result in immediate license termination.",
    ),
    "data-deletion": (
        "Instant Data Deletion Policy",
        "Every merchant has complete control over their stored data. Inside /dashboard -> Billing & Account, clicking 'Delete My Account Permanently' erases the merchant profile, brands, paired device keys, and invoice logs immediately.",
    ),
    "about": (
        "About AltaslabPay",
        "AltaslabPay is an independent non-custodial payment verification SaaS platform built in Bangladesh to help online stores, F-commerce sellers, apps, and automated bots verify direct-to-wallet payments in real time with zero transaction commission.",
    ),
    "contact": (
        "Contact & Live Support",
        "Need help with onboarding, API integration, or subscription billing? Click the '24/7 Live Support Chat' button at the bottom-right corner of any page to message our support desk directly in real time.",
    ),
}


def legal_page_view(request, page_slug: str):
    ensure_seeded()
    if page_slug not in LEGAL_PAGES:
        raise Http404("Page not found")
    title, content = LEGAL_PAGES[page_slug]
    return render(
        request,
        "public/legal.html",
        {"page_slug": page_slug, "page_title": title, "page_body": content, "all_legal": LEGAL_PAGES},
    )
