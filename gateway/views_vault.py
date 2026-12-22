"""
Custom Super Admin Console (/super-vault/* — configurable via SUPER_ADMIN_PATH).
Replaces Django's default /admin with a custom glass/fintech management suite:
  1. Overview KPIs, Monthly SaaS Revenue Chart & Audit Logs
  2. 3-Mode Dynamic Crypto Stealth Switcher + Dynamic Payment Gateways & Custom SMS Regex Editor
  3. Full Merchant Manager (VIP Crypto Permission toggle, Plan Activation/Extension, Custom Quotas, Suspend, Password Reset, 1-Click Login-as-Merchant)
  4. Dynamic SaaS Plans, Discount Coupons & Default USD Exchange Rate Manager
  5. Owner Billing Wallets, Owner SMS Logs (ALP-OWNER-VAULT-KEY) & Pending Plan Upgrade Approvals
  6. Real-Time Merchant Live Support Desk
  7. System Settings (Announcement Bar EN/BN, Registration Toggle, Telegram Alerts, 1-Click SQLite Backup)
"""
import hmac
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.db.models import Sum
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .models import (
    AuditLog,
    DiscountCoupon,
    IncomingSmsLog,
    Invoice,
    Merchant,
    PaymentMethodCatalog,
    PlatformConfig,
    SubscriptionPlan,
    SupportMessage,
    SupportThread,
)
from .seed import ensure_seeded
from .verifiers import activate_plan_for_merchant, mark_invoice_paid
from .views_public import hash_password


def vault_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        ensure_seeded()
        if not request.session.get("is_vault_admin"):
            return redirect("vault_login")
        return view_func(request, *args, **kwargs)

    return _wrapped


def vault_login_view(request):
    ensure_seeded()
    if request.session.get("is_vault_admin"):
        return redirect("vault_overview")

    if request.method == "POST":
        u = (request.POST.get("username") or "").strip()
        p = request.POST.get("password") or ""
        if hmac.compare_digest(u, settings.OWNER_USERNAME) and hmac.compare_digest(p, settings.OWNER_PASSWORD):
            request.session["is_vault_admin"] = True
            AuditLog.objects.create(actor="SUPER_ADMIN", action="Logged into Super Vault")
            return redirect("vault_overview")
        messages.error(request, "Invalid Super Vault credentials.")
    return render(request, "vault/login.html")


def vault_logout_view(request):
    request.session.pop("is_vault_admin", None)
    request.session.pop("impersonated_by_vault", None)
    return redirect("landing")


@vault_required
def vault_overview(request):
    cfg = ensure_seeded()
    total_merchants = Merchant.objects.count()
    active_paid = Merchant.objects.filter(status=Merchant.STATUS_ACTIVE).count()
    trial_count = Merchant.objects.filter(status=Merchant.STATUS_TRIAL).count()
    vip_crypto_count = Merchant.objects.filter(can_use_crypto=True).count()

    saas_rev = (
        Invoice.objects.filter(is_plan_upgrade=True, status=Invoice.STATUS_PAID).aggregate(s=Sum("amount_bdt"))["s"]
        or Decimal("0.00")
    )
    platform_gmv = (
        Invoice.objects.filter(is_plan_upgrade=False, status=Invoice.STATUS_PAID).aggregate(s=Sum("amount_bdt"))["s"]
        or Decimal("0.00")
    )
    pending_upgrades = Invoice.objects.filter(
        is_plan_upgrade=True, status__in=[Invoice.STATUS_PENDING, Invoice.STATUS_REVIEW]
    ).count()
    unread_chats = SupportThread.objects.filter(unread_for_admin=True).count()

    now = timezone.now()
    labels, rev_series = [], []
    for i in range(5, -1, -1):
        dt = now - timedelta(days=30 * i)
        labels.append(dt.strftime("%b"))
        msum = (
            Invoice.objects.filter(
                is_plan_upgrade=True,
                status=Invoice.STATUS_PAID,
                paid_at__year=dt.year,
                paid_at__month=dt.month,
            ).aggregate(s=Sum("amount_bdt"))["s"]
            or Decimal("0.00")
        )
        rev_series.append(float(msum))

    audits = AuditLog.objects.all()[:12]
    return render(
        request,
        "vault/overview.html",
        {
            "vault_nav": "overview",
            "cfg": cfg,
            "total_merchants": total_merchants,
            "active_paid": active_paid,
            "trial_count": trial_count,
            "vip_crypto_count": vip_crypto_count,
            "saas_rev": saas_rev,
            "platform_gmv": platform_gmv,
            "pending_upgrades": pending_upgrades,
            "unread_chats": unread_chats,
            "chart_labels": labels,
            "chart_series": rev_series,
            "audits": audits,
        },
    )


@vault_required
def vault_gateways(request):
    cfg = ensure_seeded()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "set_crypto_mode":
            mode = request.POST.get("crypto_mode")
            if mode in (
                PlatformConfig.CRYPTO_PUBLIC_ON,
                PlatformConfig.CRYPTO_VIP_ONLY,
                PlatformConfig.CRYPTO_STEALTH_OFF,
            ):
                cfg.crypto_mode = mode
                cfg.save(update_fields=["crypto_mode"])
                AuditLog.objects.create(actor="SUPER_ADMIN", action=f"Set Crypto Mode -> {mode}")
                messages.success(request, f"Crypto visibility updated to: {cfg.get_crypto_mode_display()}")
            return redirect("vault_gateways")

        elif action == "toggle_gateway":
            gw = get_object_or_404(PaymentMethodCatalog, id=request.POST.get("gateway_id"))
            gw.is_active = not gw.is_active
            gw.save(update_fields=["is_active"])
            messages.success(request, f"{gw.name} is now {'ENABLED' if gw.is_active else 'DISABLED'}.")
            return redirect("vault_gateways")

        elif action == "update_gateway":
            gw = get_object_or_404(PaymentMethodCatalog, id=request.POST.get("gateway_id"))
            gw.name = (request.POST.get("name") or gw.name).strip()
            gw.brand_color = (request.POST.get("brand_color") or gw.brand_color).strip()
            gw.badge_text = (request.POST.get("badge_text") or gw.badge_text).strip()
            gw.sms_senders = (request.POST.get("sms_senders") or "").strip()
            gw.custom_sms_regex = (request.POST.get("custom_sms_regex") or "").strip()
            gw.default_instructions = (request.POST.get("default_instructions") or "").strip()
            gw.save()
            messages.success(request, f"Updated gateway configuration for {gw.name}!")
            return redirect("vault_gateways")

        elif action == "add_gateway":
            code = (request.POST.get("code") or "").strip().lower().replace(" ", "_")
            name = (request.POST.get("name") or "").strip()
            cat = request.POST.get("category") or "mfs"
            if code and name and not PaymentMethodCatalog.objects.filter(code=code).exists():
                is_cr = cat == "crypto"
                PaymentMethodCatalog.objects.create(
                    code=code,
                    name=name,
                    category=cat,
                    brand_color=(request.POST.get("brand_color") or "#1348D6").strip(),
                    badge_text=(request.POST.get("badge_text") or "Auto Verify").strip(),
                    subtitle=(request.POST.get("subtitle") or "Custom Wallet").strip(),
                    currency_mode="USD" if is_cr else "BDT",
                    is_crypto=is_cr,
                    is_onchain_rpc=False,
                    sms_senders=(request.POST.get("sms_senders") or "").strip(),
                    custom_sms_regex=(request.POST.get("custom_sms_regex") or "").strip(),
                    default_instructions=(request.POST.get("default_instructions") or "").strip(),
                    sort_order=25,
                )
                messages.success(request, f"Added new dynamic payment gateway: {name}!")
            else:
                messages.error(request, "Provide a unique code and name for the new gateway.")
            return redirect("vault_gateways")

    gateways = PaymentMethodCatalog.objects.all()
    return render(request, "vault/gateways.html", {"vault_nav": "gateways", "cfg": cfg, "gateways": gateways})


@vault_required
def vault_merchants(request):
    plans = SubscriptionPlan.objects.filter(is_active=True)

    if request.method == "POST":
        action = request.POST.get("action")
        m = get_object_or_404(Merchant, id=request.POST.get("merchant_id"))

        if action == "toggle_vip_crypto":
            m.can_use_crypto = not m.can_use_crypto
            m.save(update_fields=["can_use_crypto"])
            AuditLog.objects.create(
                actor="SUPER_ADMIN",
                action=f"VIP Crypto {'GRANTED' if m.can_use_crypto else 'REVOKED'}",
                detail=m.email,
            )
            messages.success(
                request,
                f"Special Crypto Permission {'ENABLED' if m.can_use_crypto else 'REMOVED'} for {m.business_name}.",
            )

        elif action == "toggle_suspend":
            m.status = Merchant.STATUS_ACTIVE if m.status == Merchant.STATUS_SUSPENDED else Merchant.STATUS_SUSPENDED
            m.save(update_fields=["status"])
            messages.success(request, f"{m.business_name} status changed to {m.status}.")

        elif action == "assign_plan":
            plan = get_object_or_404(SubscriptionPlan, id=request.POST.get("plan_id"))
            activate_plan_for_merchant(m, plan, "Assigned directly by Super Admin")
            messages.success(request, f"Activated {plan.name} for {m.business_name}!")

        elif action == "update_quotas":
            m.custom_max_brands = max(0, int(request.POST.get("custom_max_brands") or 0))
            m.custom_max_devices = max(0, int(request.POST.get("custom_max_devices") or 0))
            new_pw = (request.POST.get("new_password") or "").strip()
            if len(new_pw) >= 6:
                m.password_hash = hash_password(new_pw)
            m.save()
            messages.success(request, f"Updated custom limits/credentials for {m.business_name}.")

        elif action == "impersonate":
            request.session["merchant_id"] = m.id
            request.session["impersonated_by_vault"] = True
            return redirect("dashboard_overview")

        elif action == "delete_merchant":
            nm = m.business_name
            m.delete()
            messages.info(request, f"Deleted merchant {nm}.")

        return redirect("vault_merchants")

    q = (request.GET.get("q") or "").strip()
    qs = Merchant.objects.select_related("plan").all()
    if q:
        qs = qs.filter(business_name__icontains=q) | Merchant.objects.select_related("plan").filter(email__icontains=q)

    return render(
        request,
        "vault/merchants.html",
        {"vault_nav": "merchants", "merchants": qs[:100], "plans": plans, "search_q": q},
    )


@vault_required
def vault_plans(request):
    cfg = ensure_seeded()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save_fx":
            try:
                rate = Decimal((request.POST.get("default_usd_rate") or "122").strip())
                if rate > 0:
                    cfg.default_usd_rate = rate
                    cfg.save(update_fields=["default_usd_rate"])
                    messages.success(request, f"Default USD exchange rate updated to ৳{rate}!")
            except InvalidOperation:
                pass

        elif action == "update_plan":
            p = get_object_or_404(SubscriptionPlan, id=request.POST.get("plan_id"))
            p.name = (request.POST.get("name") or p.name).strip()
            p.period_label = (request.POST.get("period_label") or p.period_label).strip()
            try:
                p.price_bdt = Decimal((request.POST.get("price_bdt") or "0").strip())
            except InvalidOperation:
                pass
            p.duration_days = max(1, int(request.POST.get("duration_days") or p.duration_days))
            p.max_brands = max(1, int(request.POST.get("max_brands") or p.max_brands))
            p.max_devices = max(1, int(request.POST.get("max_devices") or p.max_devices))
            p.max_tx = max(0, int(request.POST.get("max_tx") or 0))
            p.is_popular = request.POST.get("is_popular") == "on"
            p.is_active = request.POST.get("is_active") == "on"
            p.save()
            messages.success(request, f"Updated plan '{p.name}'!")

        elif action == "create_plan":
            name = (request.POST.get("name") or "").strip()
            slug = (request.POST.get("slug") or "").strip().lower().replace(" ", "-")
            if name and slug and not SubscriptionPlan.objects.filter(slug=slug).exists():
                SubscriptionPlan.objects.create(
                    slug=slug,
                    name=name,
                    price_bdt=Decimal((request.POST.get("price_bdt") or "300").strip()),
                    duration_days=max(1, int(request.POST.get("duration_days") or 30)),
                    period_label=(request.POST.get("period_label") or "1 Month").strip(),
                    max_brands=max(1, int(request.POST.get("max_brands") or 3)),
                    max_devices=max(1, int(request.POST.get("max_devices") or 3)),
                    max_tx=0,
                    sort_order=15,
                )
                messages.success(request, f"Created new SaaS plan '{name}'!")

        elif action == "create_coupon":
            code = (request.POST.get("code") or "").strip().upper()
            pct = min(99, max(1, int(request.POST.get("discount_percent") or 10)))
            uses = max(0, int(request.POST.get("max_uses") or 50))
            if code:
                DiscountCoupon.objects.update_or_create(
                    code=code, defaults={"discount_percent": pct, "max_uses": uses, "is_active": True}
                )
                messages.success(request, f"Saved discount coupon {code} ({pct}% OFF)!")

        elif action == "delete_coupon":
            DiscountCoupon.objects.filter(id=request.POST.get("coupon_id")).delete()
            messages.info(request, "Coupon removed.")

        return redirect("vault_plans")

    plans = SubscriptionPlan.objects.all()
    coupons = DiscountCoupon.objects.all()
    return render(
        request,
        "vault/plans.html",
        {"vault_nav": "plans", "cfg": cfg, "plans": plans, "coupons": coupons},
    )


@vault_required
def vault_billing(request):
    cfg = ensure_seeded()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save_owner_wallets":
            cfg.owner_sms_bridge_key = (request.POST.get("owner_sms_bridge_key") or cfg.owner_sms_bridge_key).strip()
            cfg.owner_bkash = (request.POST.get("owner_bkash") or "").strip()
            cfg.owner_nagad = (request.POST.get("owner_nagad") or "").strip()
            cfg.owner_rocket = (request.POST.get("owner_rocket") or "").strip()
            cfg.owner_upay = (request.POST.get("owner_upay") or "").strip()
            cfg.owner_bank = (request.POST.get("owner_bank") or "").strip()
            cfg.owner_usdt_trc20 = (request.POST.get("owner_usdt_trc20") or "").strip()
            cfg.owner_usdt_bep20 = (request.POST.get("owner_usdt_bep20") or "").strip()
            cfg.save()
            messages.success(request, "Owner subscription billing wallets & bridge key saved!")

        elif action == "approve_upgrade":
            inv = get_object_or_404(Invoice, invoice_id=request.POST.get("invoice_id"), is_plan_upgrade=True)
            mark_invoice_paid(inv, proof=inv.submitted_proof or "VAULT_APPROVED", method_code=inv.selected_method_code or "owner", note="Approved by Super Admin")
            messages.success(request, f"Approved plan upgrade {inv.invoice_id} for {inv.merchant.business_name}!")

        elif action == "reject_upgrade":
            inv = get_object_or_404(Invoice, invoice_id=request.POST.get("invoice_id"), is_plan_upgrade=True)
            inv.status = Invoice.STATUS_REJECTED
            inv.save(update_fields=["status"])
            messages.info(request, f"Rejected {inv.invoice_id}.")

        return redirect("vault_billing")

    upgrade_invoices = Invoice.objects.select_related("merchant", "target_plan").filter(is_plan_upgrade=True)[:40]
    owner_sms = IncomingSmsLog.objects.filter(is_owner_vault=True)[:25]
    return render(
        request,
        "vault/billing.html",
        {"vault_nav": "billing", "cfg": cfg, "upgrade_invoices": upgrade_invoices, "owner_sms": owner_sms},
    )


@vault_required
def vault_support(request):
    threads = list(SupportThread.objects.all()[:40])
    tid = request.GET.get("thread_id") or request.POST.get("thread_id")
    active_thread = next((t for t in threads if str(t.id) == str(tid)), threads[0] if threads else None)

    if active_thread and active_thread.unread_for_admin:
        active_thread.unread_for_admin = False
        active_thread.save(update_fields=["unread_for_admin"])

    if request.method == "POST" and active_thread:
        body = (request.POST.get("body") or "").strip()
        if body:
            SupportMessage.objects.create(thread=active_thread, sender_role="admin", body=body)
            active_thread.unread_for_admin = False
            active_thread.save(update_fields=["unread_for_admin", "updated_at"])
            messages.success(request, "Reply sent to live chat!")
            return redirect(f"/{settings.SUPER_ADMIN_PATH}/support/?thread_id={active_thread.id}")

    return render(
        request,
        "vault/support.html",
        {"vault_nav": "support", "threads": threads, "active_thread": active_thread},
    )


@vault_required
def vault_settings(request):
    cfg = ensure_seeded()
    if request.method == "POST":
        cfg.site_name = (request.POST.get("site_name") or "AltaslabPay").strip()
        cfg.announcement_enabled = request.POST.get("announcement_enabled") == "on"
        cfg.announcement_en = (request.POST.get("announcement_en") or "").strip()
        cfg.announcement_bn = (request.POST.get("announcement_bn") or "").strip()
        cfg.allow_registration = request.POST.get("allow_registration") == "on"
        cfg.live_chat_enabled = request.POST.get("live_chat_enabled") == "on"
        cfg.telegram_bot_token = (request.POST.get("telegram_bot_token") or "").strip()
        cfg.telegram_chat_id = (request.POST.get("telegram_chat_id") or "").strip()
        cfg.third_party_widget_code = (request.POST.get("third_party_widget_code") or "").strip()
        cfg.save()
        messages.success(request, "Platform settings updated!")
        return redirect("vault_settings")

    return render(request, "vault/settings.html", {"vault_nav": "settings", "cfg": cfg})


@vault_required
def vault_backup_db(request):
    db_path = settings.DATABASES["default"]["NAME"]
    if not str(db_path).endswith((".sqlite3", ".db")) or not settings.BASE_DIR.joinpath(db_path).exists():
        raise Http404("SQLite file backup applies to SQLite mode only.")
    full_path = settings.BASE_DIR.joinpath(db_path)
    return FileResponse(open(full_path, "rb"), as_attachment=True, filename="altaslabpay_backup.sqlite3")
