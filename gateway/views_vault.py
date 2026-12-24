"""
Panel 3: Super Admin Command Center (/super-vault/* — configurable via SUPER_ADMIN_PATH)
Modules:
  1. Executive Revenue & Platform KPIs (MRR, ARR, Conversion, Churn, Online Devices, Tickets, Growth Charts)
  2. Dynamic Gateways, 3-Mode Stealth Crypto & Live SMS Regex + Balance Regex Tester
  3. Merchant CRM (Status Filters, Quotas, Extend Trial/Plan, Reset Password/2FA, Impersonate, Freeze/Suspend/Ban w/ Reason)
  4. Dynamic Subscription Plans, Coupons (% & Flat BDT, Expiry) & Default FX
  5. Owner Wallets, Owner Bridge Logs & Subscription Billing Queue
  6. Fraud, Anomaly & Abuse Monitor (Balance Delta Mismatch, Brute-Force, Replay, IP Blocklist, 1-Click Freeze)
  7. Unified Live Chat & Support Ticket Command Center (#SUP-XXXX, Image/PDF Upload & Lightbox, Private Notes, Quick Replies)
  8. 100% Dynamic Email & SMTP Command Center (Live SMTP Config, 1-Click Test Email, Editable HTML Email Templates, Logs)
  9. System Health, PostgreSQL DB Monitor, Failed Webhook Queue (Bulk Retry) & PostgreSQL SQL/JSON Backups
  10. Global Branding, Custom Logo Upload, Maintenance Mode, Dashboard Broadcasts, APK Release Manager, Admin Staff RBAC & Audit Logs
"""
import hmac
import io
import json
import os
import shutil
import subprocess
import time
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.core.management import call_command
from django.db import connection
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .emailer import send_dynamic_email_sync, send_templated_email
from .middleware import get_client_ip
from .models import (
    AuditLog,
    BlockedIp,
    CannedSupportReply,
    DiscountCoupon,
    EmailDeliveryLog,
    EmailTemplate,
    IncomingSmsLog,
    Invoice,
    Merchant,
    MerchantSession,
    PaymentMethodCatalog,
    PlatformConfig,
    SecurityAnomaly,
    SmsBridgeDevice,
    SubscriptionPlan,
    SupportMessage,
    SupportThread,
    VaultStaff,
    WebhookDeliveryLog,
)
from .seed import ensure_seeded
from .utils import save_safe_upload
from .verifiers import activate_plan_for_merchant, dispatch_invoice_webhook, mark_invoice_paid, parse_bd_payment_sms
from .views_public import check_password, hash_password


def vault_required(allowed_roles=None):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            ensure_seeded()
            if not request.session.get("is_vault_admin"):
                return redirect("vault_login")
            role = request.session.get("vault_admin_role", VaultStaff.ROLE_SUPER_ADMIN)
            request.vault_actor = request.session.get("vault_admin_user", "SUPER_ADMIN")
            request.vault_role = role
            if allowed_roles and role != VaultStaff.ROLE_SUPER_ADMIN and role not in allowed_roles:
                messages.error(request, f"Access restricted: your '{role}' admin account cannot open this module.")
                return redirect("vault_overview")
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


def _log_vault_audit(request, action: str, target: str = "", detail: str = "", before=None, after=None) -> None:
    AuditLog.objects.create(
        actor=getattr(request, "vault_actor", "SUPER_ADMIN"),
        actor_role=getattr(request, "vault_role", "SUPER_ADMIN"),
        action=action[:155],
        target_merchant=target[:135],
        ip_address=get_client_ip(request),
        before_json=json.dumps(before, default=str) if before is not None else "",
        after_json=json.dumps(after, default=str) if after is not None else "",
        detail=detail[:500],
    )


def vault_login_view(request):
    ensure_seeded()
    if request.session.get("is_vault_admin"):
        return redirect("vault_overview")

    if request.method == "POST":
        u = (request.POST.get("username") or "").strip()
        p = request.POST.get("password") or ""

        if hmac.compare_digest(u, settings.OWNER_USERNAME) and hmac.compare_digest(p, settings.OWNER_PASSWORD):
            request.session["is_vault_admin"] = True
            request.session["vault_admin_user"] = u
            request.session["vault_admin_role"] = VaultStaff.ROLE_SUPER_ADMIN
            AuditLog.objects.create(
                actor=u,
                actor_role="SUPER_ADMIN",
                action="Logged into Super Vault",
                ip_address=get_client_ip(request),
            )
            return redirect("vault_overview")

        staff = VaultStaff.objects.filter(username__iexact=u, is_active=True).first()
        if staff and check_password(p, staff.password_hash):
            request.session["is_vault_admin"] = True
            request.session["vault_admin_user"] = staff.username
            request.session["vault_admin_role"] = staff.role
            staff.last_login_at = timezone.now()
            staff.save(update_fields=["last_login_at"])
            AuditLog.objects.create(
                actor=staff.username,
                actor_role=staff.role,
                action=f"Staff Logged into Super Vault ({staff.role})",
                ip_address=get_client_ip(request),
            )
            return redirect("vault_overview")

        messages.error(request, "Invalid Super Vault credentials.")
    return render(request, "vault/login.html")


def vault_logout_view(request):
    request.session.pop("is_vault_admin", None)
    request.session.pop("vault_admin_user", None)
    request.session.pop("vault_admin_role", None)
    request.session.pop("impersonated_by_vault", None)
    return redirect("landing")


@vault_required()
def vault_overview(request):
    cfg = ensure_seeded()
    now = timezone.now()
    total_merchants = Merchant.objects.count()
    active_paid_qs = Merchant.objects.select_related("plan").filter(status=Merchant.STATUS_ACTIVE)
    active_paid = active_paid_qs.count()
    trial_count = Merchant.objects.filter(status=Merchant.STATUS_TRIAL).count()
    vip_crypto_count = Merchant.objects.filter(can_use_crypto=True).count()

    # Calculate normalized MRR & ARR across active paid merchants
    mrr = Decimal("0.00")
    for m in active_paid_qs:
        if m.plan and m.plan.price_bdt > 0 and m.plan.duration_days > 0:
            monthly_equiv = (m.plan.price_bdt * Decimal("30")) / Decimal(str(m.plan.duration_days))
            mrr += monthly_equiv
    mrr = mrr.quantize(Decimal("0.01"))
    arr = (mrr * Decimal("12")).quantize(Decimal("0.01"))

    ever_trialed = Merchant.objects.filter(used_free_trial=True).count()
    converted_paid = Merchant.objects.filter(used_free_trial=True, status=Merchant.STATUS_ACTIVE).count()
    conversion_rate = round((converted_paid * 100.0 / ever_trialed), 1) if ever_trialed > 0 else 0.0

    expired_or_suspended = Merchant.objects.filter(
        Q(status__in=[Merchant.STATUS_SUSPENDED, Merchant.STATUS_BANNED, Merchant.STATUS_FROZEN])
        | Q(plan_expires_at__lt=now)
    ).count()
    churn_rate = round((expired_or_suspended * 100.0 / total_merchants), 1) if total_merchants > 0 else 0.0

    saas_rev = (
        Invoice.objects.filter(is_plan_upgrade=True, status=Invoice.STATUS_PAID).aggregate(s=Sum("amount_bdt"))["s"]
        or Decimal("0.00")
    )
    platform_gmv = (
        Invoice.objects.filter(is_plan_upgrade=False, is_sandbox=False, status=Invoice.STATUS_PAID).aggregate(
            s=Sum("amount_bdt")
        )["s"]
        or Decimal("0.00")
    )
    pending_upgrades = Invoice.objects.filter(
        is_plan_upgrade=True, status__in=[Invoice.STATUS_PENDING, Invoice.STATUS_REVIEW]
    ).count()
    open_tickets = SupportThread.objects.filter(status__in=[SupportThread.STATUS_OPEN, SupportThread.STATUS_WAITING]).count()
    unresolved_anomalies = SecurityAnomaly.objects.filter(is_resolved=False).count()

    online_threshold = now - timedelta(minutes=30)
    online_devices = SmsBridgeDevice.objects.filter(is_active=True, last_seen_at__gte=online_threshold).count()

    labels, rev_series, signup_series = [], [], []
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
        scnt = Merchant.objects.filter(created_at__year=dt.year, created_at__month=dt.month).count()
        rev_series.append(float(msum))
        signup_series.append(scnt)

    plan_dist = (
        Merchant.objects.values("plan__name")
        .annotate(cnt=Count("id"))
        .order_by("-cnt")
    )

    audits = AuditLog.objects.all()[:14]
    return render(
        request,
        "vault/overview.html",
        {
            "vault_nav": "overview",
            "cfg": cfg,
            "mrr": mrr,
            "arr": arr,
            "conversion_rate": conversion_rate,
            "churn_rate": churn_rate,
            "total_merchants": total_merchants,
            "active_paid": active_paid,
            "trial_count": trial_count,
            "vip_crypto_count": vip_crypto_count,
            "saas_rev": saas_rev,
            "platform_gmv": platform_gmv,
            "pending_upgrades": pending_upgrades,
            "open_tickets": open_tickets,
            "unresolved_anomalies": unresolved_anomalies,
            "online_devices": online_devices,
            "chart_labels": labels,
            "chart_series": rev_series,
            "signup_series": signup_series,
            "plan_dist": plan_dist,
            "audits": audits,
        },
    )


@vault_required(allowed_roles=[VaultStaff.ROLE_TECH_OPS])
def vault_gateways(request):
    cfg = ensure_seeded()
    regex_test_result = None

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "set_crypto_mode":
            mode = request.POST.get("crypto_mode")
            if mode in (
                PlatformConfig.CRYPTO_PUBLIC_ON,
                PlatformConfig.CRYPTO_VIP_ONLY,
                PlatformConfig.CRYPTO_STEALTH_OFF,
            ):
                old_mode = cfg.crypto_mode
                cfg.crypto_mode = mode
                cfg.save(update_fields=["crypto_mode"])
                _log_vault_audit(
                    request,
                    f"Set Crypto Mode -> {mode}",
                    before={"crypto_mode": old_mode},
                    after={"crypto_mode": mode},
                )
                messages.success(request, f"Crypto visibility updated to: {cfg.get_crypto_mode_display()}")
            return redirect("vault_gateways")

        elif action == "test_sms_regex":
            sample_sender = (request.POST.get("sample_sender") or "bKash").strip()
            sample_sms = (request.POST.get("sample_sms") or "").strip()
            code, amt, trx, bal = parse_bd_payment_sms(sample_sender, sample_sms)
            regex_test_result = {
                "sender": sample_sender,
                "sms": sample_sms,
                "detected_method": code or "(BLOCKED / NONE)",
                "amount": str(amt),
                "trx_id": trx or "(NOT FOUND)",
                "balance": str(bal) if bal is not None else "(NO BALANCE IN SMS)",
                "ok": bool(code and amt > 0 and trx),
            }

        elif action == "toggle_gateway":
            gw = get_object_or_404(PaymentMethodCatalog, id=request.POST.get("gateway_id"))
            gw.is_active = not gw.is_active
            gw.save(update_fields=["is_active"])
            _log_vault_audit(request, f"Toggled Gateway {gw.name} -> {'ON' if gw.is_active else 'OFF'}")
            messages.success(request, f"{gw.name} is now {'ENABLED' if gw.is_active else 'DISABLED'}.")
            return redirect("vault_gateways")

        elif action == "update_gateway":
            gw = get_object_or_404(PaymentMethodCatalog, id=request.POST.get("gateway_id"))
            before_state = {"senders": gw.sms_senders, "regex": gw.custom_sms_regex, "bal_regex": gw.balance_regex}
            gw.name = (request.POST.get("name") or gw.name).strip()
            gw.brand_color = (request.POST.get("brand_color") or gw.brand_color).strip()
            gw.badge_text = (request.POST.get("badge_text") or gw.badge_text).strip()
            gw.sms_senders = (request.POST.get("sms_senders") or "").strip()
            gw.custom_sms_regex = (request.POST.get("custom_sms_regex") or "").strip()
            gw.balance_regex = (request.POST.get("balance_regex") or "").strip()
            gw.default_instructions = (request.POST.get("default_instructions") or "").strip()
            gw.save()
            _log_vault_audit(
                request,
                f"Updated Gateway Rules: {gw.name}",
                before=before_state,
                after={"senders": gw.sms_senders, "regex": gw.custom_sms_regex, "bal_regex": gw.balance_regex},
            )
            messages.success(request, f"Updated dynamic sender & regex rules for {gw.name} (live immediately)!")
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
                    balance_regex=(request.POST.get("balance_regex") or "").strip(),
                    default_instructions=(request.POST.get("default_instructions") or "").strip(),
                    sort_order=25,
                )
                _log_vault_audit(request, f"Added Payment Channel: {name} ({code})")
                messages.success(request, f"Added new dynamic payment gateway: {name}!")
            else:
                messages.error(request, "Provide a unique code and name for the new gateway.")
            return redirect("vault_gateways")

    gateways = PaymentMethodCatalog.objects.all()
    return render(
        request,
        "vault/gateways.html",
        {
            "vault_nav": "gateways",
            "cfg": cfg,
            "gateways": gateways,
            "regex_test_result": regex_test_result,
        },
    )


@vault_required(allowed_roles=[VaultStaff.ROLE_SUPPORT, VaultStaff.ROLE_FINANCE])
def vault_merchants(request):
    plans = SubscriptionPlan.objects.filter(is_active=True)

    if request.method == "POST":
        if request.vault_role == VaultStaff.ROLE_SUPPORT and request.POST.get("action") not in ("impersonate",):
            messages.error(request, "Support Agents have read-only CRM access.")
            return redirect("vault_merchants")

        action = request.POST.get("action")
        m = get_object_or_404(Merchant, id=request.POST.get("merchant_id"))

        if action == "toggle_vip_crypto":
            m.can_use_crypto = not m.can_use_crypto
            m.save(update_fields=["can_use_crypto"])
            _log_vault_audit(
                request,
                f"VIP Crypto {'GRANTED' if m.can_use_crypto else 'REVOKED'}",
                target=m.email,
            )
            messages.success(
                request,
                f"Special Crypto Permission {'ENABLED' if m.can_use_crypto else 'REMOVED'} for {m.business_name}.",
            )

        elif action == "set_status":
            new_status = (request.POST.get("new_status") or Merchant.STATUS_ACTIVE).upper()
            reason = (request.POST.get("status_reason") or "").strip()[:230]
            if new_status in (
                Merchant.STATUS_ACTIVE,
                Merchant.STATUS_TRIAL,
                Merchant.STATUS_SUSPENDED,
                Merchant.STATUS_BANNED,
                Merchant.STATUS_FROZEN,
            ):
                old_st = m.status
                m.status = new_status
                m.status_reason = reason
                m.save(update_fields=["status", "status_reason"])
                if m.is_blocked_status():
                    MerchantSession.objects.filter(merchant=m).delete()
                _log_vault_audit(
                    request,
                    f"Merchant Status {old_st} -> {new_status}",
                    target=m.email,
                    detail=reason,
                    before={"status": old_st},
                    after={"status": new_status, "reason": reason},
                )
                messages.success(request, f"{m.business_name} status updated to {new_status}.")

        elif action == "assign_plan":
            plan = get_object_or_404(SubscriptionPlan, id=request.POST.get("plan_id"))
            activate_plan_for_merchant(m, plan, f"Assigned by {request.vault_actor}")
            _log_vault_audit(request, f"Assigned Plan: {plan.name}", target=m.email)
            messages.success(request, f"Activated {plan.name} for {m.business_name}!")

        elif action == "extend_days":
            extra_days = max(1, min(3650, int(request.POST.get("extra_days") or 7)))
            base_dt = m.plan_expires_at if (m.plan_expires_at and m.plan_expires_at > timezone.now()) else timezone.now()
            m.plan_expires_at = base_dt + timedelta(days=extra_days)
            m.save(update_fields=["plan_expires_at"])
            _log_vault_audit(request, f"Extended Subscription +{extra_days}d", target=m.email)
            messages.success(request, f"Extended {m.business_name} by +{extra_days} days!")

        elif action == "update_quotas":
            before_q = {"brands": m.custom_max_brands, "devices": m.custom_max_devices, "tx": m.custom_max_tx}
            m.custom_max_brands = max(0, int(request.POST.get("custom_max_brands") or 0))
            m.custom_max_devices = max(0, int(request.POST.get("custom_max_devices") or 0))
            m.custom_max_tx = max(0, int(request.POST.get("custom_max_tx") or 0))
            new_pw = (request.POST.get("new_password") or "").strip()
            if len(new_pw) >= 6:
                m.password_hash = hash_password(new_pw)
                MerchantSession.objects.filter(merchant=m).delete()
            if request.POST.get("reset_2fa") == "on":
                m.two_factor_mode = Merchant.TFA_NONE
                m.totp_secret = ""
            m.save()
            _log_vault_audit(
                request,
                "Updated Merchant Quotas / Security",
                target=m.email,
                before=before_q,
                after={"brands": m.custom_max_brands, "devices": m.custom_max_devices, "tx": m.custom_max_tx},
            )
            messages.success(request, f"Updated custom limits & credentials for {m.business_name}.")

        elif action == "impersonate":
            request.session["merchant_id"] = m.id
            request.session.pop("staff_id", None)
            request.session["impersonated_by_vault"] = True
            _log_vault_audit(request, "Impersonated Merchant View", target=m.email)
            return redirect("dashboard_overview")

        elif action == "delete_merchant":
            if request.vault_role != VaultStaff.ROLE_SUPER_ADMIN:
                messages.error(request, "Only Super Admin can permanently delete a merchant.")
                return redirect("vault_merchants")
            nm, em = m.business_name, m.email
            m.delete()
            _log_vault_audit(request, "Deleted Merchant Permanently", target=em, detail=nm)
            messages.info(request, f"Deleted merchant {nm}.")

        return redirect("vault_merchants")

    q = (request.GET.get("q") or "").strip()
    status_filter = (request.GET.get("status") or "").strip().upper()
    qs = Merchant.objects.select_related("plan").annotate(
        brands_cnt=Count("brands", distinct=True),
        devices_cnt=Count("devices", distinct=True),
        verified_vol=Sum(
            "invoices__amount_bdt",
            filter=Q(invoices__status=Invoice.STATUS_PAID, invoices__is_plan_upgrade=False, invoices__is_sandbox=False),
        ),
    )
    if status_filter in ("ACTIVE", "TRIAL", "SUSPENDED", "BANNED", "FROZEN"):
        qs = qs.filter(status=status_filter)
    if q:
        qs = qs.filter(Q(business_name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q))

    return render(
        request,
        "vault/merchants.html",
        {
            "vault_nav": "merchants",
            "merchants": qs[:100],
            "plans": plans,
            "search_q": q,
            "status_filter": status_filter,
        },
    )


@vault_required(allowed_roles=[VaultStaff.ROLE_FINANCE])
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
                    _log_vault_audit(request, f"Updated Default USD Rate -> ৳{rate}")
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
            p.features_text = (request.POST.get("features_text") or "").strip()
            p.is_popular = request.POST.get("is_popular") == "on"
            p.is_active = request.POST.get("is_active") == "on"
            p.save()
            _log_vault_audit(request, f"Updated Plan: {p.name} (৳{p.price_bdt})")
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
                    max_tx=max(0, int(request.POST.get("max_tx") or 0)),
                    features_text=(request.POST.get("features_text") or "").strip(),
                    sort_order=15,
                )
                _log_vault_audit(request, f"Created Plan: {name}")
                messages.success(request, f"Created new SaaS plan '{name}'!")

        elif action == "create_coupon":
            code = (request.POST.get("code") or "").strip().upper()
            dtype = (request.POST.get("discount_type") or DiscountCoupon.TYPE_PERCENT).upper()
            if dtype not in (DiscountCoupon.TYPE_PERCENT, DiscountCoupon.TYPE_FLAT):
                dtype = DiscountCoupon.TYPE_PERCENT
            try:
                dval = Decimal((request.POST.get("discount_value") or "10").strip())
            except InvalidOperation:
                dval = Decimal("10")
            uses = max(0, int(request.POST.get("max_uses") or 50))
            exp_days = max(0, int(request.POST.get("expiry_days") or 0))
            exp_at = (timezone.now() + timedelta(days=exp_days)) if exp_days > 0 else None

            if code and dval > 0:
                pct_val = min(99, max(1, int(dval))) if dtype == DiscountCoupon.TYPE_PERCENT else 0
                DiscountCoupon.objects.update_or_create(
                    code=code,
                    defaults={
                        "discount_type": dtype,
                        "discount_value": dval,
                        "discount_percent": pct_val,
                        "max_uses": uses,
                        "expires_at": exp_at,
                        "is_active": True,
                    },
                )
                _log_vault_audit(request, f"Saved Coupon: {code} ({dtype} {dval})")
                messages.success(request, f"Saved promo coupon {code}!")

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


@vault_required(allowed_roles=[VaultStaff.ROLE_FINANCE])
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
            _log_vault_audit(request, "Updated Owner Fee Collection Wallets")
            messages.success(request, "Owner subscription billing wallets & bridge key saved!")

        elif action == "approve_upgrade":
            inv = get_object_or_404(Invoice, invoice_id=request.POST.get("invoice_id"), is_plan_upgrade=True)
            mark_invoice_paid(
                inv,
                proof=inv.submitted_proof or "VAULT_APPROVED",
                method_code=inv.selected_method_code or "owner",
                note=f"Approved by {request.vault_actor}",
                balance_status="MANUAL",
            )
            _log_vault_audit(request, f"Approved Plan Upgrade {inv.invoice_id}", target=inv.merchant.email)
            messages.success(request, f"Approved plan upgrade {inv.invoice_id} for {inv.merchant.business_name}!")

        elif action == "reject_upgrade":
            inv = get_object_or_404(Invoice, invoice_id=request.POST.get("invoice_id"), is_plan_upgrade=True)
            inv.status = Invoice.STATUS_REJECTED
            inv.save(update_fields=["status"])
            _log_vault_audit(request, f"Rejected Plan Upgrade {inv.invoice_id}", target=inv.merchant.email)
            messages.info(request, f"Rejected {inv.invoice_id}.")

        return redirect("vault_billing")

    upgrade_invoices = Invoice.objects.select_related("merchant", "target_plan").filter(is_plan_upgrade=True)[:50]
    owner_sms = IncomingSmsLog.objects.filter(is_owner_vault=True)[:30]
    return render(
        request,
        "vault/billing.html",
        {"vault_nav": "billing", "cfg": cfg, "upgrade_invoices": upgrade_invoices, "owner_sms": owner_sms},
    )


@vault_required(allowed_roles=[VaultStaff.ROLE_TECH_OPS])
def vault_fraud(request):
    cfg = ensure_seeded()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save_fraud_rules":
            cfg.require_balance_delta_check = request.POST.get("require_balance_delta_check") == "on"
            cfg.trx_brute_force_limit = max(3, min(100, int(request.POST.get("trx_brute_force_limit") or 8)))
            cfg.save(update_fields=["require_balance_delta_check", "trx_brute_force_limit"])
            _log_vault_audit(request, "Updated Fraud Shield Rules")
            messages.success(request, "Fraud Shield & rate-limit settings updated!")

        elif action == "block_ip":
            ip_val = (request.POST.get("ip_address") or "").strip()[:60]
            reason = (request.POST.get("reason") or "Blocked by Super Admin").strip()[:200]
            if ip_val:
                BlockedIp.objects.update_or_create(
                    ip_address=ip_val,
                    defaults={"reason": reason, "blocked_by": request.vault_actor, "is_active": True},
                )
                _log_vault_audit(request, f"Blocked IP: {ip_val}", detail=reason)
                messages.success(request, f"IP {ip_val} added to active blocklist!")

        elif action == "unblock_ip":
            BlockedIp.objects.filter(id=request.POST.get("block_id")).delete()
            messages.info(request, "IP unblocked.")

        elif action == "resolve_anomaly":
            an = get_object_or_404(SecurityAnomaly, id=request.POST.get("anomaly_id"))
            an.is_resolved = True
            an.save(update_fields=["is_resolved"])
            messages.success(request, "Anomaly marked resolved.")

        elif action == "freeze_merchant":
            m = get_object_or_404(Merchant, id=request.POST.get("merchant_id"))
            m.status = Merchant.STATUS_FROZEN
            m.status_reason = "Frozen by Fraud & Anomaly Monitor"
            m.save(update_fields=["status", "status_reason"])
            MerchantSession.objects.filter(merchant=m).delete()
            _log_vault_audit(request, "1-Click Froze Merchant Account", target=m.email)
            messages.warning(request, f"Froze merchant account {m.business_name} ({m.email})!")

        return redirect("vault_fraud")

    anomalies = SecurityAnomaly.objects.select_related("merchant", "invoice").all()[:60]
    blocked_ips = BlockedIp.objects.all()[:50]
    flagged_invoices = Invoice.objects.select_related("merchant", "matched_sms").filter(status=Invoice.STATUS_FLAGGED)[:30]
    return render(
        request,
        "vault/fraud.html",
        {
            "vault_nav": "fraud",
            "cfg": cfg,
            "anomalies": anomalies,
            "blocked_ips": blocked_ips,
            "flagged_invoices": flagged_invoices,
        },
    )


@vault_required(allowed_roles=[VaultStaff.ROLE_SUPPORT])
def vault_support(request):
    status_filter = (request.GET.get("status") or "").strip().upper()
    qs = SupportThread.objects.select_related("merchant").all()
    if status_filter in ("OPEN", "WAITING", "RESOLVED"):
        qs = qs.filter(status=status_filter)

    threads = list(qs[:60])
    tid = request.GET.get("thread_id") or request.POST.get("thread_id")
    active_thread = next((t for t in threads if str(t.id) == str(tid)), threads[0] if threads else None)

    if active_thread:
        if active_thread.unread_for_admin:
            active_thread.unread_for_admin = False
            active_thread.save(update_fields=["unread_for_admin"])
        active_thread.messages.filter(sender_role="visitor", is_seen=False).update(is_seen=True, seen_at=timezone.now())

    if request.method == "POST":
        action = request.POST.get("action") or "send_reply"
        if action == "add_canned":
            title = (request.POST.get("title") or "").strip()[:75]
            btxt = (request.POST.get("body_text") or "").strip()
            if title and btxt:
                CannedSupportReply.objects.create(title=title, body_text=btxt)
                messages.success(request, "Saved Quick-Reply template!")
            return redirect("vault_support")

        elif action == "delete_canned":
            CannedSupportReply.objects.filter(id=request.POST.get("canned_id")).delete()
            return redirect("vault_support")

        if active_thread:
            if action == "update_ticket_meta":
                st_val = (request.POST.get("status") or active_thread.status).upper()
                if st_val in ("OPEN", "WAITING", "RESOLVED"):
                    active_thread.status = st_val
                active_thread.admin_private_note = (request.POST.get("admin_private_note") or "").strip()
                active_thread.save(update_fields=["status", "admin_private_note", "updated_at"])
                messages.success(request, f"Updated Ticket #{active_thread.ticket_id} status & private note!")
                return redirect(f"/{settings.SUPER_ADMIN_PATH}/support/?thread_id={active_thread.id}")

            elif action == "send_reply":
                body = (request.POST.get("body") or "").strip()
                uploaded = request.FILES.get("attachment")
                att_path, att_name, att_kind = "", "", ""
                if uploaded:
                    ok, res, kind = save_safe_upload(
                        uploaded,
                        subdir="chat",
                        allowed_exts=(".jpg", ".jpeg", ".png", ".webp", ".pdf"),
                        max_bytes=5 * 1024 * 1024,
                    )
                    if not ok:
                        messages.error(request, res)
                        return redirect(f"/{settings.SUPER_ADMIN_PATH}/support/?thread_id={active_thread.id}")
                    att_path, att_name, att_kind = res, (uploaded.name or "file")[:150], kind

                if body or att_path:
                    SupportMessage.objects.create(
                        thread=active_thread,
                        sender_role="admin",
                        sender_name=request.vault_actor,
                        body=body,
                        attachment_path=att_path,
                        attachment_name=att_name,
                        attachment_type=att_kind,
                    )
                    active_thread.unread_for_admin = False
                    active_thread.unread_for_visitor = True
                    active_thread.status = SupportThread.STATUS_WAITING
                    active_thread.save(update_fields=["unread_for_admin", "unread_for_visitor", "status", "updated_at"])

                    target_email = active_thread.visitor_email or (
                        active_thread.merchant.email if active_thread.merchant else ""
                    )
                    if target_email and body:
                        send_templated_email(
                            "support_reply",
                            target_email,
                            {"ticket_id": active_thread.ticket_id, "reply_body": body},
                        )
                    messages.success(request, f"Reply sent on Ticket #{active_thread.ticket_id}!")
                return redirect(f"/{settings.SUPER_ADMIN_PATH}/support/?thread_id={active_thread.id}")

    canned_replies = CannedSupportReply.objects.all()
    return render(
        request,
        "vault/support.html",
        {
            "vault_nav": "support",
            "threads": threads,
            "active_thread": active_thread,
            "status_filter": status_filter,
            "canned_replies": canned_replies,
        },
    )


@vault_required(allowed_roles=[VaultStaff.ROLE_TECH_OPS])
def vault_emails(request):
    """
    100% Dynamic Super Admin SMTP Configuration, Live Test Email Sender & Editable HTML Email Templates.
    """
    cfg = ensure_seeded()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save_smtp":
            cfg.smtp_enabled = request.POST.get("smtp_enabled") == "on"
            cfg.smtp_host = (request.POST.get("smtp_host") or "").strip()
            cfg.smtp_port = max(1, min(65535, int(request.POST.get("smtp_port") or 587)))
            cfg.smtp_use_tls = request.POST.get("smtp_use_tls") == "on"
            cfg.smtp_use_ssl = request.POST.get("smtp_use_ssl") == "on"
            cfg.smtp_username = (request.POST.get("smtp_username") or "").strip()
            new_pw = request.POST.get("smtp_password") or ""
            if new_pw.strip():
                cfg.smtp_password = new_pw.strip()
            cfg.smtp_from_email = (request.POST.get("smtp_from_email") or "support@pay.altaslab.com").strip()
            cfg.smtp_from_name = (request.POST.get("smtp_from_name") or cfg.site_name).strip()
            cfg.email_notify_admin_on_signup = request.POST.get("email_notify_admin_on_signup") == "on"
            cfg.email_notify_merchant_on_paid = request.POST.get("email_notify_merchant_on_paid") == "on"
            cfg.save()
            _log_vault_audit(
                request,
                f"Updated Dynamic SMTP Settings (Enabled={cfg.smtp_enabled}, Host={cfg.smtp_host}:{cfg.smtp_port})",
            )
            messages.success(request, "Dynamic SMTP configuration saved in PostgreSQL!")

        elif action == "send_test_email":
            to_addr = (request.POST.get("test_recipient") or cfg.support_email).strip()
            ok, msg = send_dynamic_email_sync(
                recipient=to_addr,
                subject=f"[{cfg.site_name}] Live SMTP Connection Test",
                html_body=(
                    f"<div style='font-family:Inter,Arial,sans-serif;padding:20px;border:1px solid #cbd5e1;border-radius:14px;'>"
                    f"<h2 style='color:#1348d6;margin-top:0;'>✓ {cfg.site_name} Dynamic SMTP is Working!</h2>"
                    f"<p>This test email was dispatched directly from <b>{cfg.public_domain}</b> Super Admin Command Center.</p>"
                    f"<p style='font-size:12px;color:#64748b;'>SMTP Host: {cfg.smtp_host}:{cfg.smtp_port} · Sender: {cfg.smtp_from_email}</p>"
                    f"</div>"
                ),
                template_slug="smtp_test",
            )
            if ok:
                messages.success(request, f"✓ Test email sent! {msg}")
            else:
                messages.error(request, f"SMTP Test Failed: {msg}")

        elif action == "update_template":
            tmpl = get_object_or_404(EmailTemplate, id=request.POST.get("template_id"))
            tmpl.subject = (request.POST.get("subject") or tmpl.subject).strip()
            tmpl.body_html = (request.POST.get("body_html") or tmpl.body_html).strip()
            tmpl.is_active = request.POST.get("is_active") == "on"
            tmpl.save()
            _log_vault_audit(request, f"Updated Email Template: {tmpl.slug}")
            messages.success(request, f"Saved email template '{tmpl.name}'!")

        return redirect("vault_emails")

    templates = EmailTemplate.objects.all()
    logs = EmailDeliveryLog.objects.all()[:35]
    return render(
        request,
        "vault/emails.html",
        {"vault_nav": "emails", "cfg": cfg, "templates": templates, "email_logs": logs},
    )


@vault_required(allowed_roles=[VaultStaff.ROLE_TECH_OPS])
def vault_system(request):
    """
    Live System Health (CPU/RAM/Disk), PostgreSQL Database Engine Telemetry,
    Failed Webhook Queue with Bulk Retry, and PostgreSQL Database Backups.
    """
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "bulk_retry_webhooks":
            failed_invs = (
                Invoice.objects.filter(
                    is_plan_upgrade=False,
                    status=Invoice.STATUS_PAID,
                    webhook_delivered=False,
                )
                .exclude(webhook_url="", brand__webhook_url="")[:25]
            )
            ok_cnt, total_cnt = 0, 0
            for inv in failed_invs:
                total_cnt += 1
                ok, _, _ = dispatch_invoice_webhook(inv)
                if ok:
                    ok_cnt += 1
            _log_vault_audit(request, f"Bulk Retried Failed Webhooks ({ok_cnt}/{total_cnt} succeeded)")
            messages.success(request, f"Bulk webhook retry completed: {ok_cnt} of {total_cnt} delivered!")
            return redirect("vault_system")

    # Gather CPU load, RAM & Disk safely without extra third-party OS daemons
    load_avg = os.getloadavg() if hasattr(os, "getloadavg") else (0.0, 0.0, 0.0)
    mem_total_mb, mem_used_mb, mem_pct = 0, 0, 0
    try:
        meminfo = {}
        with open("/proc/meminfo", "r") as f:
            for line in f:
                parts = line.split(":")
                if len(parts) == 2:
                    meminfo[parts[0].strip()] = int(parts[1].strip().split()[0])
        total_kb = meminfo.get("MemTotal", 0)
        avail_kb = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
        if total_kb > 0:
            mem_total_mb = total_kb // 1024
            mem_used_mb = (total_kb - avail_kb) // 1024
            mem_pct = round((total_kb - avail_kb) * 100.0 / total_kb, 1)
    except Exception:
        pass

    du = shutil.disk_usage(settings.BASE_DIR)
    disk_total_gb = round(du.total / (1024**3), 1)
    disk_used_gb = round(du.used / (1024**3), 1)
    disk_pct = round(du.used * 100.0 / du.total, 1) if du.total else 0

    # PostgreSQL / DB Live Health Check
    db_vendor = connection.vendor
    db_version = ""
    pg_connections = 0
    t0 = time.monotonic()
    try:
        with connection.cursor() as cur:
            if db_vendor == "postgresql":
                cur.execute("SELECT version();")
                db_version = (cur.fetchone() or [""])[0].split(" on ")[0]
                cur.execute("SELECT count(*) FROM pg_stat_activity;")
                pg_connections = (cur.fetchone() or [0])[0]
            else:
                cur.execute("SELECT sqlite_version();")
                db_version = "SQLite " + str((cur.fetchone() or [""])[0])
    except Exception as exc:
        db_version = f"Error: {exc}"
    db_latency_ms = round((time.monotonic() - t0) * 1000, 2)

    failed_webhooks = WebhookDeliveryLog.objects.select_related("invoice", "merchant").filter(is_success=False)[:35]
    recent_webhooks = WebhookDeliveryLog.objects.select_related("invoice", "merchant").all()[:25]

    return render(
        request,
        "vault/system.html",
        {
            "vault_nav": "system",
            "load_1m": round(load_avg[0], 2),
            "load_5m": round(load_avg[1], 2),
            "mem_total_mb": mem_total_mb,
            "mem_used_mb": mem_used_mb,
            "mem_pct": mem_pct,
            "disk_total_gb": disk_total_gb,
            "disk_used_gb": disk_used_gb,
            "disk_pct": disk_pct,
            "db_vendor": db_vendor.upper(),
            "db_name": str(settings.DATABASES["default"].get("NAME", "")),
            "db_version": db_version,
            "pg_connections": pg_connections,
            "db_latency_ms": db_latency_ms,
            "failed_webhooks": failed_webhooks,
            "recent_webhooks": recent_webhooks,
        },
    )


@vault_required()
def vault_settings(request):
    cfg = ensure_seeded()
    if request.method == "POST":
        action = request.POST.get("action") or "save_general"

        if action == "save_general":
            cfg.site_name = (request.POST.get("site_name") or "AltaslabPay").strip()
            cfg.site_tagline_en = (request.POST.get("site_tagline_en") or cfg.site_tagline_en).strip()
            cfg.site_tagline_bn = (request.POST.get("site_tagline_bn") or cfg.site_tagline_bn).strip()
            cfg.public_domain = (request.POST.get("public_domain") or "https://pay.altaslab.com").strip().rstrip("/")
            cfg.support_email = (request.POST.get("support_email") or "support@pay.altaslab.com").strip()
            cfg.support_telegram = (request.POST.get("support_telegram") or "@altaslabAdmin").strip()
            cfg.support_whatsapp = (request.POST.get("support_whatsapp") or "").strip()

            logo_file = request.FILES.get("custom_logo")
            if logo_file:
                ok, res, _ = save_safe_upload(
                    logo_file,
                    subdir="branding",
                    allowed_exts=(".png", ".jpg", ".jpeg", ".webp"),
                    max_bytes=4 * 1024 * 1024,
                )
                if ok:
                    cfg.custom_logo_path = res
                else:
                    messages.error(request, res)

            cfg.announcement_enabled = request.POST.get("announcement_enabled") == "on"
            cfg.announcement_en = (request.POST.get("announcement_en") or "").strip()
            cfg.announcement_bn = (request.POST.get("announcement_bn") or "").strip()

            cfg.merchant_broadcast_enabled = request.POST.get("merchant_broadcast_enabled") == "on"
            cfg.merchant_broadcast_level = (request.POST.get("merchant_broadcast_level") or "info").strip()
            cfg.merchant_broadcast_message = (request.POST.get("merchant_broadcast_message") or "").strip()

            cfg.maintenance_mode = request.POST.get("maintenance_mode") == "on"
            cfg.maintenance_message_en = (request.POST.get("maintenance_message_en") or cfg.maintenance_message_en).strip()
            cfg.maintenance_message_bn = (request.POST.get("maintenance_message_bn") or cfg.maintenance_message_bn).strip()

            cfg.allow_registration = request.POST.get("allow_registration") == "on"
            cfg.live_chat_enabled = request.POST.get("live_chat_enabled") == "on"
            cfg.telegram_bot_token = (request.POST.get("telegram_bot_token") or "").strip()
            cfg.telegram_chat_id = (request.POST.get("telegram_chat_id") or "").strip()
            cfg.third_party_widget_code = (request.POST.get("third_party_widget_code") or "").strip()

            t_json = (request.POST.get("testimonials_json") or "").strip()
            if t_json:
                try:
                    parsed = json.loads(t_json)
                    if isinstance(parsed, list):
                        cfg.testimonials_json = json.dumps(parsed, ensure_ascii=False)
                except Exception:
                    messages.warning(request, "Testimonials JSON had invalid syntax—kept previous testimonials.")

            cfg.save()
            _log_vault_audit(request, "Updated Global Branding, Broadcast & Maintenance Settings")
            messages.success(request, "Global branding, domain, broadcast & maintenance settings updated!")

        elif action == "save_apk_release":
            cfg.apk_version_name = (request.POST.get("apk_version_name") or cfg.apk_version_name).strip()
            cfg.apk_version_code = max(1, int(request.POST.get("apk_version_code") or cfg.apk_version_code))
            cfg.apk_download_url = (request.POST.get("apk_download_url") or "/download/sms-bridge.apk").strip()
            cfg.apk_force_update = request.POST.get("apk_force_update") == "on"
            cfg.apk_changelog = (request.POST.get("apk_changelog") or "").strip()

            apk_file = request.FILES.get("apk_file")
            if apk_file:
                ok, res, _ = save_safe_upload(
                    apk_file,
                    subdir="apk",
                    allowed_exts=(".apk",),
                    max_bytes=25 * 1024 * 1024,
                )
                if ok:
                    cfg.apk_uploaded_path = res
                else:
                    messages.error(request, res)
                    return redirect("vault_settings")

            cfg.save()
            _log_vault_audit(request, f"Published Android SMS Bridge Release v{cfg.apk_version_name}")
            messages.success(request, f"Published Android SMS Bridge APK v{cfg.apk_version_name}!")

        elif action == "add_vault_staff":
            uname = (request.POST.get("username") or "").strip().lower()
            pw = request.POST.get("password") or ""
            role = request.POST.get("role") or VaultStaff.ROLE_SUPPORT
            if uname and len(pw) >= 6 and not VaultStaff.objects.filter(username__iexact=uname).exists():
                VaultStaff.objects.create(username=uname, password_hash=hash_password(pw), role=role)
                _log_vault_audit(request, f"Added Admin Staff: {uname} ({role})")
                messages.success(request, f"Created Super Vault admin staff '{uname}' ({role})!")
            else:
                messages.error(request, "Provide unique username and password (min 6 chars).")

        elif action == "delete_vault_staff":
            VaultStaff.objects.filter(id=request.POST.get("staff_id")).delete()
            messages.info(request, "Removed admin staff member.")

        return redirect("vault_settings")

    vault_staff = VaultStaff.objects.all()
    audits = AuditLog.objects.all()[:40]
    return render(
        request,
        "vault/settings.html",
        {
            "vault_nav": "settings",
            "cfg": cfg,
            "vault_staff": vault_staff,
            "role_choices": VaultStaff.ROLE_CHOICES,
            "audits": audits,
        },
    )


@vault_required()
def vault_backup_db(request):
    """
    Exports a portable database backup for PostgreSQL (SQL via pg_dump or full Django JSON snapshot).
    """
    fmt = (request.GET.get("format") or "json").lower()
    stamp = timezone.now().strftime("%Y%m%d_%H%M")

    if fmt == "sql" and connection.vendor == "postgresql":
        db_cfg = settings.DATABASES["default"]
        pg_dump_bin = shutil.which("pg_dump") or "/usr/lib/postgresql/15/bin/pg_dump"
        if os.path.exists(pg_dump_bin):
            env = os.environ.copy()
            if db_cfg.get("PASSWORD"):
                env["PGPASSWORD"] = str(db_cfg["PASSWORD"])
            cmd = [
                pg_dump_bin,
                "-h",
                str(db_cfg.get("HOST") or "127.0.0.1"),
                "-p",
                str(db_cfg.get("PORT") or "5432"),
                "-U",
                str(db_cfg.get("USER") or "altaspay"),
                "--no-owner",
                "--no-acl",
                str(db_cfg.get("NAME") or "altaspay_db"),
            ]
            res = subprocess.run(cmd, env=env, capture_output=True, timeout=30)
            if res.returncode == 0 and res.stdout:
                _log_vault_audit(request, "Downloaded PostgreSQL .sql Backup")
                resp = HttpResponse(res.stdout, content_type="application/sql")
                resp["Content-Disposition"] = f'attachment; filename="altaslabpay_pg_{stamp}.sql"'
                return resp

    buf = io.StringIO()
    call_command("dumpdata", "gateway", indent=2, stdout=buf)
    _log_vault_audit(request, "Downloaded Database JSON Snapshot Backup")
    resp = HttpResponse(buf.getvalue(), content_type="application/json")
    resp["Content-Disposition"] = f'attachment; filename="altaslabpay_backup_{stamp}.json"'
    return resp
