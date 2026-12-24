"""
Public Website Views: Landing, Pricing, Developer Docs, Auth (Login, Register, 2FA, Forgot Password),
Dynamic Logo/Media/APK Delivery, QR PNG Endpoint, and 8 Dynamic Legal Pages.
"""
import hashlib
import hmac
import mimetypes
import secrets
from datetime import timedelta
from pathlib import Path

import pyotp
from django.conf import settings
from django.contrib import messages
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from .emailer import send_templated_email
from .middleware import get_client_ip
from .models import (
    AuditLog,
    AuthOtpToken,
    Brand,
    Merchant,
    MerchantSession,
    MerchantStaff,
    SmsBridgeDevice,
    SubscriptionPlan,
)
from .seed import ensure_seeded
from .utils import generate_qr_png_bytes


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


def _establish_merchant_session(request, merchant: Merchant, staff: MerchantStaff = None) -> None:
    ip = get_client_ip(request)
    s_tok = secrets.token_hex(20)
    request.session["merchant_id"] = merchant.id
    request.session["merchant_session_token"] = s_tok
    request.session.pop("impersonated_by_vault", None)
    request.session.pop("pending_2fa_merchant_id", None)
    request.session.pop("pending_2fa_staff_id", None)

    if staff:
        request.session["staff_id"] = staff.id
        staff.last_login_at = timezone.now()
        staff.save(update_fields=["last_login_at"])
    else:
        request.session.pop("staff_id", None)
        merchant.last_login_at = timezone.now()
        merchant.last_login_ip = ip
        merchant.save(update_fields=["last_login_at", "last_login_ip"])

    MerchantSession.objects.create(
        merchant=merchant,
        staff=staff,
        session_key=s_tok,
        ip_address=ip,
        user_agent=(request.META.get("HTTP_USER_AGENT") or "")[:230],
    )


def serve_logo(request):
    cfg = ensure_seeded()
    if cfg.custom_logo_path:
        custom_file = (Path(settings.MEDIA_ROOT) / cfg.custom_logo_path).resolve()
        media_root = Path(settings.MEDIA_ROOT).resolve()
        if str(custom_file).startswith(str(media_root)) and custom_file.is_file():
            ctype = mimetypes.guess_type(str(custom_file))[0] or "image/png"
            return FileResponse(open(custom_file, "rb"), content_type=ctype)

    png_path = settings.BASE_DIR / "static" / "img" / "logo.png"
    if png_path.exists():
        return FileResponse(open(png_path, "rb"), content_type="image/png")
    jpg_path = settings.BASE_DIR / "static" / "img" / "logo.jpg"
    if jpg_path.exists():
        return FileResponse(open(jpg_path, "rb"), content_type="image/jpeg")
    raise Http404("Logo not found")


def serve_media_file(request, rel_path: str):
    media_root = Path(settings.MEDIA_ROOT).resolve()
    target = (media_root / rel_path).resolve()
    if not str(target).startswith(str(media_root)) or not target.is_file():
        raise Http404("Media file not found")
    ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
    return FileResponse(open(target, "rb"), content_type=ctype)


def download_sms_bridge_apk(request):
    cfg = ensure_seeded()
    if cfg.apk_uploaded_path:
        media_root = Path(settings.MEDIA_ROOT).resolve()
        up = (media_root / cfg.apk_uploaded_path).resolve()
        if str(up).startswith(str(media_root)) and up.is_file():
            return FileResponse(
                open(up, "rb"),
                as_attachment=True,
                filename=f"AltaslabPay-SMS-Bridge-v{cfg.apk_version_name}.apk",
                content_type="application/vnd.android.package-archive",
            )

    static_apk = settings.BASE_DIR / "static" / "apk" / "AltaslabPay-SMS-Bridge.apk"
    if static_apk.exists():
        return FileResponse(
            open(static_apk, "rb"),
            as_attachment=True,
            filename=f"AltaslabPay-SMS-Bridge-v{cfg.apk_version_name}.apk",
            content_type="application/vnd.android.package-archive",
        )
    raise Http404("SMS Bridge APK is not uploaded yet.")


def qr_image_view(request):
    data = (request.GET.get("data") or "").strip()[:900]
    if not data:
        data = "https://pay.altaslab.com"
    png_bytes = generate_qr_png_bytes(data)
    resp = HttpResponse(png_bytes, content_type="image/png")
    if request.GET.get("download") == "1":
        fname = (request.GET.get("filename") or "altaslabpay-qr.png").strip()
        safe_fname = "".join(c for c in fname if c.isalnum() or c in ("-", "_", ".")) or "altaslabpay-qr.png"
        resp["Content-Disposition"] = f'attachment; filename="{safe_fname}"'
    return resp


def landing_view(request):
    cfg = ensure_seeded()
    plans = SubscriptionPlan.objects.filter(is_active=True)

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
        row2_brands.extend(
            [
                {"name": "USDT TRC20", "color": "#26A17B"},
                {"name": "USDT BEP20", "color": "#D99B00"},
                {"name": "USDT Polygon", "color": "#8247E5"},
                {"name": "Binance Pay", "color": "#CA8A04"},
            ]
        )

    return render(
        request,
        "public/index.html",
        {
            "plans": plans,
            "row1_brands": row1_brands,
            "row2_brands": row2_brands,
            "testimonials": cfg.parsed_testimonials(),
        },
    )


def pricing_view(request):
    ensure_seeded()
    plans = SubscriptionPlan.objects.filter(is_active=True)
    return render(request, "public/pricing.html", {"plans": plans})


def docs_view(request):
    cfg = ensure_seeded()
    req_host = request.build_absolute_uri("/").rstrip("/")
    base_url = req_host if ("localhost" not in req_host and "127.0.0.1" not in req_host) else (cfg.public_domain or req_host).rstrip("/")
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
        phone = (request.POST.get("phone") or "").strip()[:38]
        pw = request.POST.get("password") or ""

        if not bname or not email or "@" not in email or len(pw) < 6:
            messages.error(request, "Provide store name, valid email, and a password (min 6 chars).")
            return redirect("register")

        if Merchant.objects.filter(email=email).exists() or MerchantStaff.objects.filter(email=email).exists():
            messages.error(request, "An account with this email already exists. Please sign in.")
            return redirect("login")

        trial_plan = SubscriptionPlan.objects.filter(is_trial=True, is_active=True).first()
        if not trial_plan:
            trial_plan = SubscriptionPlan.objects.filter(is_active=True).order_by("price_bdt").first()

        days = trial_plan.duration_days if trial_plan else 3
        merchant = Merchant.objects.create(
            business_name=bname,
            email=email,
            phone=phone,
            password_hash=hash_password(pw),
            plan=trial_plan,
            plan_expires_at=timezone.now() + timedelta(days=days),
            used_free_trial=bool(trial_plan and trial_plan.is_trial),
            status=Merchant.STATUS_TRIAL if (trial_plan and trial_plan.is_trial) else Merchant.STATUS_ACTIVE,
        )
        Brand.objects.create(merchant=merchant, name=bname, usd_rate=cfg.default_usd_rate)
        SmsBridgeDevice.objects.create(merchant=merchant, device_name="Primary SIM Phone")
        AuditLog.objects.create(
            actor=email,
            actor_role="MERCHANT",
            action="Merchant Registered",
            target_merchant=email,
            ip_address=get_client_ip(request),
            detail=bname,
        )

        send_templated_email(
            "welcome_merchant",
            email,
            {"merchant_name": bname, "merchant_email": email},
        )
        _establish_merchant_session(request, merchant)
        messages.success(request, f"Welcome to {cfg.site_name}! Follow the quick setup checklist below.")
        return redirect("dashboard_overview")

    return render(request, "public/auth.html", {"auth_mode": "register"})


def login_view(request):
    cfg = ensure_seeded()
    if request.session.get("merchant_id"):
        return redirect("dashboard_overview")

    if request.method == "POST":
        email = (request.POST.get("email") or "").strip().lower()
        pw = request.POST.get("password") or ""
        ip = get_client_ip(request)

        merchant = Merchant.objects.filter(email=email).first()
        staff = None
        if merchant and check_password(pw, merchant.password_hash):
            pass
        else:
            staff = MerchantStaff.objects.select_related("merchant").filter(email=email, is_active=True).first()
            if staff and check_password(pw, staff.password_hash):
                merchant = staff.merchant
            else:
                messages.error(request, "Invalid email or password.")
                return redirect("login")

        if merchant.is_blocked_status():
            reason = f" Reason: {merchant.status_reason}" if merchant.status_reason else ""
            messages.error(request, f"Your merchant account is {merchant.status}.{reason} Contact Live Support.")
            return redirect("login")

        # Check Two-Factor Authentication for primary merchant owner
        if not staff and merchant.two_factor_mode in (Merchant.TFA_EMAIL, Merchant.TFA_TOTP):
            request.session["pending_2fa_merchant_id"] = merchant.id
            if merchant.two_factor_mode == Merchant.TFA_EMAIL:
                code = f"{secrets.randbelow(900000) + 100000}"
                AuthOtpToken.objects.create(
                    email=merchant.email,
                    purpose=AuthOtpToken.PURPOSE_2FA,
                    otp_code=code,
                    ip_address=ip,
                    expires_at=timezone.now() + timedelta(minutes=10),
                )
                ok, _ = send_templated_email(
                    "email_2fa_otp",
                    merchant.email,
                    {"merchant_name": merchant.business_name, "otp_code": code, "ip_address": ip},
                    async_send=False,
                )
                if not ok and not cfg.smtp_enabled:
                    # Graceful safety fallback if Super Admin disabled SMTP after merchant turned on Email 2FA
                    _establish_merchant_session(request, merchant)
                    messages.warning(request, "Signed in (Email 2FA bypassed because platform SMTP is currently disabled).")
                    return redirect("dashboard_overview")
                messages.info(request, f"A 6-digit verification code was sent to {merchant.email}.")
            return redirect("login_2fa")

        _establish_merchant_session(request, merchant, staff=staff)
        return redirect("dashboard_overview")

    return render(request, "public/auth.html", {"auth_mode": "login"})


def login_2fa_view(request):
    ensure_seeded()
    m_id = request.session.get("pending_2fa_merchant_id")
    if not m_id:
        return redirect("login")
    merchant = Merchant.objects.filter(id=m_id).first()
    if not merchant:
        return redirect("login")

    if request.method == "POST":
        code = (request.POST.get("otp_code") or "").strip().replace(" ", "")
        verified = False
        if merchant.two_factor_mode == Merchant.TFA_TOTP and merchant.totp_secret:
            totp = pyotp.TOTP(merchant.totp_secret)
            verified = totp.verify(code, valid_window=1)
        elif merchant.two_factor_mode == Merchant.TFA_EMAIL:
            tok = (
                AuthOtpToken.objects.filter(
                    email=merchant.email,
                    purpose=AuthOtpToken.PURPOSE_2FA,
                    otp_code=code,
                    is_used=False,
                )
                .order_by("-created_at")
                .first()
            )
            if tok and tok.is_valid():
                tok.is_used = True
                tok.save(update_fields=["is_used"])
                verified = True

        if verified:
            _establish_merchant_session(request, merchant)
            messages.success(request, "Two-factor verification successful!")
            return redirect("dashboard_overview")
        messages.error(request, "Invalid or expired verification code.")

    return render(
        request,
        "public/auth.html",
        {"auth_mode": "2fa", "pending_merchant": merchant},
    )


def forgot_password_view(request):
    cfg = ensure_seeded()
    step = request.GET.get("step", "request")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "send_reset_otp":
            email = (request.POST.get("email") or "").strip().lower()
            merchant = Merchant.objects.filter(email=email).first()
            if not cfg.smtp_enabled:
                messages.error(
                    request,
                    f"Automated email reset is currently offline. Please contact Live Chat or {cfg.support_email} to reset your password.",
                )
                return redirect("forgot_password")

            if merchant:
                code = f"{secrets.randbelow(900000) + 100000}"
                AuthOtpToken.objects.create(
                    email=email,
                    purpose=AuthOtpToken.PURPOSE_RESET,
                    otp_code=code,
                    ip_address=get_client_ip(request),
                    expires_at=timezone.now() + timedelta(minutes=15),
                )
                send_templated_email(
                    "password_reset",
                    email,
                    {"merchant_name": merchant.business_name, "otp_code": code},
                    async_send=False,
                )
            request.session["reset_email"] = email
            messages.success(request, "If that email is registered, a 6-digit reset code has been sent.")
            return redirect("/forgot-password/?step=verify")

        elif action == "confirm_reset":
            email = (request.POST.get("email") or request.session.get("reset_email") or "").strip().lower()
            code = (request.POST.get("otp_code") or "").strip()
            new_pw = request.POST.get("new_password") or ""
            if len(new_pw) < 6:
                messages.error(request, "New password must be at least 6 characters.")
                return redirect("/forgot-password/?step=verify")

            tok = (
                AuthOtpToken.objects.filter(
                    email=email,
                    purpose=AuthOtpToken.PURPOSE_RESET,
                    otp_code=code,
                    is_used=False,
                )
                .order_by("-created_at")
                .first()
            )
            merchant = Merchant.objects.filter(email=email).first()
            if not tok or not tok.is_valid() or not merchant:
                messages.error(request, "Invalid or expired reset code.")
                return redirect("/forgot-password/?step=verify")

            tok.is_used = True
            tok.save(update_fields=["is_used"])
            merchant.password_hash = hash_password(new_pw)
            merchant.save(update_fields=["password_hash"])
            MerchantSession.objects.filter(merchant=merchant).delete()
            AuditLog.objects.create(
                actor=email,
                action="Password Reset via Email OTP",
                target_merchant=email,
                ip_address=get_client_ip(request),
            )
            messages.success(request, "Password updated! You can now sign in.")
            return redirect("login")

    return render(
        request,
        "public/auth.html",
        {
            "auth_mode": "reset_verify" if step == "verify" else "reset_request",
            "reset_email": request.session.get("reset_email", ""),
        },
    )


def logout_view(request):
    was_imp = request.session.pop("impersonated_by_vault", None)
    s_tok = request.session.pop("merchant_session_token", None)
    if s_tok:
        MerchantSession.objects.filter(session_key=s_tok).delete()
    request.session.pop("merchant_id", None)
    request.session.pop("staff_id", None)
    if was_imp and request.session.get("is_vault_admin"):
        return redirect("vault_merchants")
    return redirect("landing")


LEGAL_PAGES = {
    "terms": (
        "Terms of Service",
        "{{site_name}} operates strictly as non-custodial transaction verification software. Merchants connect their own wallet accounts and remain solely responsible for order fulfillment, customer refunds, tax obligations, and compliance with applicable laws in Bangladesh.",
    ),
    "privacy-policy": (
        "Privacy & On-Device OTP Filter Policy",
        "{{site_name}} respects merchant and customer privacy. Our companion Android SMS Bridge filters sender IDs locally on the phone—only payment notifications from configured MFS/Bank senders are forwarded, while personal SMS messages and OTP codes never leave the device.",
    ),
    "refund-policy": (
        "Subscription Refund Policy",
        "Direct paid SaaS subscriptions purchased without prior use of the 3-Day Free Trial qualify for a refund request within 3 days via Live Support Chat or {{support_email}}. Subscription upgrades purchased after testing the 3-Day Free Trial are non-refundable. Customer product refunds are handled directly by the respective merchant.",
    ),
    "disclaimer": (
        "Non-Custodial Software Disclosure",
        "{{site_name}} is an independent non-custodial payment verification SaaS software platform in Bangladesh—not a bank, MFS issuer, PSO/PSP, or custodial payment aggregator. Zero customer or merchant funds ever enter, pass through, or rest in {{site_name}} accounts.",
    ),
    "acceptable-use": (
        "Acceptable Use Policy",
        "Merchants may only use {{site_name}} for lawful digital products, e-commerce goods, software subscriptions, and legitimate services. Fraudulent, illegal, gambling, or prohibited activities result in immediate account freeze and license termination.",
    ),
    "data-deletion": (
        "Instant Data Deletion Policy",
        "Every merchant has complete control over their stored data. Inside /dashboard/billing/ -> Danger Zone, clicking 'Delete My Account Permanently' erases the merchant profile, brands, paired device keys, and invoice logs immediately, or email {{support_email}} for manual erasure.",
    ),
    "about": (
        "About {{site_name}}",
        "{{site_name}} ({{public_domain}}) is a non-custodial payment verification SaaS platform built for Bangladeshi online stores, F-commerce sellers, SaaS apps, and automated Telegram bots to verify direct-to-wallet payments in real time with 0% transaction commission.",
    ),
    "contact": (
        "Contact & 24/7 Live Support",
        "Need help with onboarding, API integration, or subscription billing? Click the 'Live Chat' button at the bottom-right corner of any page (supports instant screenshot & PDF sharing), email us at {{support_email}}, or message {{support_telegram}} on Telegram.",
    ),
}


def legal_page_view(request, page_slug: str):
    cfg = ensure_seeded()
    if page_slug not in LEGAL_PAGES:
        raise Http404("Page not found")
    raw_title, raw_body = LEGAL_PAGES[page_slug]
    repl = {
        "{{site_name}}": cfg.site_name,
        "{{support_email}}": cfg.support_email or "support@pay.altaslab.com",
        "{{support_telegram}}": cfg.support_telegram or "@altaslabAdmin",
        "{{public_domain}}": cfg.public_domain or "https://pay.altaslab.com",
    }
    for k, v in repl.items():
        raw_title = raw_title.replace(k, v)
        raw_body = raw_body.replace(k, v)

    return render(
        request,
        "public/legal.html",
        {"page_slug": page_slug, "page_title": raw_title, "page_body": raw_body, "all_legal": LEGAL_PAGES},
    )
