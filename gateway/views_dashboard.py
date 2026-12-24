"""
Panel 2: Powerhouse Merchant Control Center (/dashboard/*)
Modules:
  1. Overview KPIs, 7d/30d/90d Revenue Charts, Method Breakdown, Smart Onboarding Checklist & Alert Banners
  2. Multi-Brand Store & Receiving Wallets Manager (Theme Color, Support Contact, Live + Sandbox API Keys)
  3. Android SMS Bridge Devices Manager (1-Click QR Code Pairing, App Version, Battery, APK Download Card)
  4. Smart Payment Links (Fixed/Custom Amount, Max Uses, Expiry, Downloadable QR) & Invoices Reconciliation Hub
     (Server-side Filters, Detailed Drawer with Raw SMS + Balance Delta + IP Log, Manual Approve w/ Audit Note,
      Reject, Mark Refunded, Resend Webhook, CSV & PDF Statement Export)
  5. Developer Sandbox, Mock SMS Simulator, WebhookDeliveryLog Table & Multi-Channel Alerts (Email/Telegram/Discord)
  6. Team / Staff RBAC Manager (Owner, Admin, Support, Viewer)
  7. Billing, Usage Meters, Profile, Change Password, 2FA (Email OTP / TOTP), Active Sessions Remote Logout & Self-Delete
"""
import csv
import json
import secrets
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import quote

import pyotp
from django.conf import settings
from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .middleware import get_client_ip
from .models import (
    AuditLog,
    Brand,
    DiscountCoupon,
    IncomingSmsLog,
    Invoice,
    Merchant,
    MerchantSession,
    MerchantStaff,
    MerchantWallet,
    PaymentLink,
    PaymentMethodCatalog,
    SmsBridgeDevice,
    SubscriptionPlan,
    WebhookDeliveryLog,
    gen_api_key,
    gen_device_key,
    gen_test_api_key,
    gen_webhook_secret,
)
from .seed import ensure_seeded
from .utils import generate_invoices_pdf_bytes
from .verifiers import (
    dispatch_invoice_webhook,
    evaluate_sms_balance_delta,
    mark_invoice_paid,
    parse_bd_payment_sms,
    try_match_incoming_sms_to_waiting_invoice,
)
from .views_public import check_password, hash_password


def merchant_login_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        ensure_seeded()
        m_id = request.session.get("merchant_id")
        if not m_id:
            return redirect("login")
        merchant = Merchant.objects.select_related("plan").filter(id=m_id).first()
        if not merchant:
            request.session.pop("merchant_id", None)
            return redirect("login")
        if merchant.is_blocked_status() and not request.session.get("impersonated_by_vault"):
            request.session.pop("merchant_id", None)
            messages.error(request, f"Your account is {merchant.status}. Please contact Live Support.")
            return redirect("login")

        staff = None
        st_id = request.session.get("staff_id")
        if st_id:
            staff = MerchantStaff.objects.filter(id=st_id, merchant=merchant, is_active=True).first()
            if not staff:
                request.session.pop("merchant_id", None)
                request.session.pop("staff_id", None)
                return redirect("login")

        request.merchant = merchant
        request.staff = staff
        request.staff_role = staff.role if staff else MerchantStaff.ROLE_OWNER
        return view_func(request, *args, **kwargs)

    return _wrapped


def _require_manage_perm(request) -> bool:
    if request.staff_role not in (MerchantStaff.ROLE_OWNER, MerchantStaff.ROLE_ADMIN):
        messages.error(request, f"Permission denied: your '{request.staff_role}' role cannot modify keys, brands, or billing.")
        return False
    return True


def _require_verify_perm(request) -> bool:
    if request.staff_role not in (MerchantStaff.ROLE_OWNER, MerchantStaff.ROLE_ADMIN, MerchantStaff.ROLE_SUPPORT):
        messages.error(request, "Permission denied: Viewer accounts are read-only.")
        return False
    return True


def _public_base_url(request, cfg) -> str:
    req_host = request.build_absolute_uri("/").rstrip("/")
    if request.get_host() in ("testserver", "127.0.0.1:8000", "localhost:8095", "127.0.0.1:8095"):
        return req_host
    return (cfg.public_domain or settings.GATEWAY_PUBLIC_URL or req_host).rstrip("/")


@merchant_login_required
def dashboard_overview(request):
    m = request.merchant
    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = today_start.replace(day=1)

    range_key = request.GET.get("range", "7d")
    days_count = 30 if range_key == "30d" else (90 if range_key == "90d" else 7)

    paid_qs = Invoice.objects.filter(
        merchant=m,
        is_plan_upgrade=False,
        is_sandbox=False,
        status=Invoice.STATUS_PAID,
    )
    today_bdt = paid_qs.filter(paid_at__gte=today_start).aggregate(s=Sum("amount_bdt"))["s"] or Decimal("0.00")
    month_bdt = paid_qs.filter(paid_at__gte=month_start).aggregate(s=Sum("amount_bdt"))["s"] or Decimal("0.00")
    total_bdt = paid_qs.aggregate(s=Sum("amount_bdt"))["s"] or Decimal("0.00")
    paid_count = paid_qs.count()
    pending_flagged_count = Invoice.objects.filter(
        merchant=m,
        is_plan_upgrade=False,
        status__in=[Invoice.STATUS_PENDING, Invoice.STATUS_REVIEW, Invoice.STATUS_FLAGGED],
    ).count()
    flagged_only_count = Invoice.objects.filter(
        merchant=m,
        is_plan_upgrade=False,
        status=Invoice.STATUS_FLAGGED,
    ).count()

    # Build dynamic 7d / 30d / 90d revenue series smoothly with 1 grouped query
    start_date = (now - timedelta(days=days_count - 1)).date()
    daily_rows = (
        paid_qs.filter(paid_at__date__gte=start_date)
        .values("paid_at__date")
        .annotate(day_total=Sum("amount_bdt"))
    )
    day_map = {r["paid_at__date"]: float(r["day_total"] or 0) for r in daily_rows}

    labels, series_bdt = [], []
    step = 1 if days_count <= 30 else 3
    for i in range(days_count - 1, -1, -step):
        d_end = (now - timedelta(days=i)).date()
        if step == 1:
            labels.append(d_end.strftime("%a" if days_count == 7 else "%d %b"))
            series_bdt.append(round(day_map.get(d_end, 0.0), 2))
        else:
            chunk = sum(day_map.get((now - timedelta(days=max(0, j))).date(), 0.0) for j in range(i, max(-1, i - step), -1))
            labels.append(d_end.strftime("%d %b"))
            series_bdt.append(round(chunk, 2))

    # Payment Method Breakdown
    method_rows = (
        paid_qs.values("selected_method_code")
        .annotate(total=Sum("amount_bdt"), cnt=Count("id"))
        .order_by("-total")
    )
    denom = float(total_bdt) if total_bdt > 0 else 1.0
    method_breakdown = [
        {
            "method": (r["selected_method_code"] or "other").upper(),
            "total": r["total"] or Decimal("0.00"),
            "count": r["cnt"],
            "pct": min(100, round(float(r["total"] or 0) * 100.0 / denom, 1)),
        }
        for r in method_rows
    ]

    devices = list(SmsBridgeDevice.objects.filter(merchant=m, is_active=True))
    online_devices_count = sum(1 for d in devices if d.is_online())
    offline_devices = [d for d in devices if d.last_seen_at and not d.is_online()]

    # Smart Onboarding Checklist (4 Steps)
    has_wallet = MerchantWallet.objects.filter(brand__merchant=m, is_enabled=True).exclude(account_number="").exists()
    has_device_ping = any(d.last_seen_at is not None for d in devices)
    has_sms_synced = IncomingSmsLog.objects.filter(merchant=m).exists()
    has_first_order = (
        Invoice.objects.filter(merchant=m, is_plan_upgrade=False).exists()
        or PaymentLink.objects.filter(merchant=m).exists()
    )
    checklist = [
        {"done": has_wallet, "title": "Configure Brand Receiving Wallet", "url": "/dashboard/brands/", "cta": "Add Wallet"},
        {"done": has_device_ping, "title": "Pair Android SMS Bridge (Scan QR & Ping)", "url": "/dashboard/devices/", "cta": "Pair QR"},
        {"done": has_sms_synced, "title": "Sync or Simulate First Payment SMS", "url": "/dashboard/devices/", "cta": "Test SMS"},
        {"done": has_first_order, "title": "Create Smart Payment Link or Sandbox Order", "url": "/dashboard/invoices/", "cta": "Create Link"},
    ]
    checklist_done_count = sum(1 for c in checklist if c["done"])

    recent_invoices = Invoice.objects.select_related("brand").filter(merchant=m, is_plan_upgrade=False)[:8]

    return render(
        request,
        "dashboard/overview.html",
        {
            "active_nav": "overview",
            "range_key": range_key,
            "today_bdt": today_bdt,
            "month_bdt": month_bdt,
            "total_bdt": total_bdt,
            "paid_count": paid_count,
            "pending_count": pending_flagged_count,
            "flagged_only_count": flagged_only_count,
            "chart_labels": labels,
            "chart_series": series_bdt,
            "method_breakdown": method_breakdown,
            "recent_invoices": recent_invoices,
            "devices": devices,
            "online_devices_count": online_devices_count,
            "offline_devices": offline_devices,
            "checklist": checklist,
            "checklist_done_count": checklist_done_count,
        },
    )


@merchant_login_required
def dashboard_brands(request):
    cfg = ensure_seeded()
    m = request.merchant
    allow_crypto = cfg.can_merchant_use_crypto(m)

    brands = list(Brand.objects.filter(merchant=m))
    if not brands:
        brands = [Brand.objects.create(merchant=m, name=m.business_name, usd_rate=cfg.default_usd_rate)]

    selected_brand_id = request.GET.get("brand_id") or request.POST.get("brand_id")
    active_brand = next((b for b in brands if str(b.id) == str(selected_brand_id)), brands[0])

    catalog_qs = PaymentMethodCatalog.objects.filter(is_active=True)
    if not allow_crypto:
        catalog_qs = catalog_qs.filter(is_crypto=False)
    catalog = list(catalog_qs)

    if request.method == "POST":
        if not _require_manage_perm(request):
            return redirect("dashboard_brands")

        action = request.POST.get("action")
        if action == "create_brand":
            if len(brands) >= m.effective_max_brands():
                messages.error(
                    request,
                    f"Your current plan allows up to {m.effective_max_brands()} brand(s). Upgrade to add more.",
                )
                return redirect("dashboard_brands")
            new_name = (request.POST.get("name") or "").strip()
            if new_name:
                nb = Brand.objects.create(merchant=m, name=new_name, usd_rate=cfg.default_usd_rate)
                AuditLog.objects.create(
                    actor=m.email,
                    actor_role=request.staff_role,
                    action=f"Created Brand: {nb.name}",
                    target_merchant=m.email,
                    ip_address=get_client_ip(request),
                )
                messages.success(request, f"Brand '{nb.name}' created with Live & Sandbox API Keys!")
                return redirect(f"/dashboard/brands/?brand_id={nb.id}")

        elif action == "save_brand_and_wallets":
            active_brand.name = (request.POST.get("brand_name") or active_brand.name).strip()
            active_brand.logo_url = (request.POST.get("logo_url") or "").strip()
            active_brand.theme_color = (request.POST.get("theme_color") or "#1348D6").strip()[:18]
            active_brand.support_contact = (request.POST.get("support_contact") or "").strip()[:135]
            active_brand.webhook_url = (request.POST.get("webhook_url") or active_brand.webhook_url).strip()
            active_brand.success_url = (request.POST.get("success_url") or active_brand.success_url).strip()
            active_brand.cancel_url = (request.POST.get("cancel_url") or active_brand.cancel_url).strip()
            try:
                rate = Decimal((request.POST.get("usd_rate") or "122").strip())
                if rate > 0:
                    active_brand.usd_rate = rate
            except InvalidOperation:
                pass
            active_brand.save()

            for method in catalog:
                acc = (request.POST.get(f"acc_{method.code}") or "").strip()
                typ = (request.POST.get(f"type_{method.code}") or "Personal").strip()
                inst = (request.POST.get(f"inst_{method.code}") or "").strip()
                en = request.POST.get(f"en_{method.code}") == "on"

                if acc or MerchantWallet.objects.filter(brand=active_brand, method=method).exists():
                    MerchantWallet.objects.update_or_create(
                        brand=active_brand,
                        method=method,
                        defaults={
                            "account_number": acc,
                            "account_type": typ,
                            "custom_instructions": inst,
                            "is_enabled": bool(en and acc),
                        },
                    )
            messages.success(request, f"Saved brand styling, redirects & receiving wallets for '{active_brand.name}'!")
            return redirect(f"/dashboard/brands/?brand_id={active_brand.id}")

        elif action == "rotate_brand_keys":
            active_brand.api_key = gen_api_key()
            active_brand.test_api_key = gen_test_api_key()
            active_brand.webhook_secret = gen_webhook_secret()
            active_brand.save(update_fields=["api_key", "test_api_key", "webhook_secret"])
            AuditLog.objects.create(
                actor=m.email,
                actor_role=request.staff_role,
                action=f"Rotated API Keys for {active_brand.name}",
                target_merchant=m.email,
                ip_address=get_client_ip(request),
            )
            messages.success(request, f"Regenerated Live API Key, Sandbox Key & HMAC Secret for '{active_brand.name}'!")
            return redirect(f"/dashboard/brands/?brand_id={active_brand.id}")

        elif action == "delete_brand" and len(brands) > 1:
            nm = active_brand.name
            active_brand.delete()
            AuditLog.objects.create(
                actor=m.email,
                actor_role=request.staff_role,
                action=f"Deleted Brand: {nm}",
                target_merchant=m.email,
                ip_address=get_client_ip(request),
            )
            messages.success(request, f"Brand '{nm}' removed.")
            return redirect("dashboard_brands")

    existing_wallets = {w.method_id: w for w in MerchantWallet.objects.filter(brand=active_brand)}
    wallet_rows = [{"method": meth, "wallet": existing_wallets.get(meth.id)} for meth in catalog]

    return render(
        request,
        "dashboard/brands.html",
        {
            "active_nav": "brands",
            "brands": brands,
            "active_brand": active_brand,
            "wallet_rows": wallet_rows,
        },
    )


@merchant_login_required
def dashboard_devices(request):
    cfg = ensure_seeded()
    m = request.merchant
    devices = list(SmsBridgeDevice.objects.filter(merchant=m))
    base_url = _public_base_url(request, cfg)

    if request.method == "POST":
        action = request.POST.get("action")
        if action in ("add_device", "rotate_key", "delete_device") and not _require_manage_perm(request):
            return redirect("dashboard_devices")

        if action == "add_device":
            if len(devices) >= m.effective_max_devices():
                messages.error(request, f"Your plan supports up to {m.effective_max_devices()} Android device(s).")
            else:
                dname = (request.POST.get("device_name") or "SIM Phone").strip()
                SmsBridgeDevice.objects.create(merchant=m, device_name=dname)
                messages.success(request, "New Android SMS Bridge Device Key & QR Code created!")
            return redirect("dashboard_devices")

        elif action == "rotate_key":
            dev = get_object_or_404(SmsBridgeDevice, id=request.POST.get("device_id"), merchant=m)
            dev.device_key = gen_device_key()
            dev.save(update_fields=["device_key"])
            messages.success(request, f"Rotated key & pairing QR for {dev.device_name}.")
            return redirect("dashboard_devices")

        elif action == "delete_device" and len(devices) > 1:
            dev = get_object_or_404(SmsBridgeDevice, id=request.POST.get("device_id"), merchant=m)
            dev.delete()
            messages.success(request, "Device deleted.")
            return redirect("dashboard_devices")

        elif action == "simulate_sms":
            if not _require_verify_perm(request):
                return redirect("dashboard_devices")
            sender = (request.POST.get("sender") or "bKash").strip()
            msg_body = (request.POST.get("message") or "").strip()
            is_sbx = request.POST.get("is_sandbox") == "1"
            dev = devices[0] if devices else SmsBridgeDevice.objects.create(merchant=m)
            code, amt, trx, bal = parse_bd_payment_sms(sender, msg_body)
            if not trx or amt <= 0:
                messages.error(request, "Could not detect valid Amount + TrxID (or message was blocked by OTP filter).")
            else:
                bal_status, prev_bal, bal_note = evaluate_sms_balance_delta(
                    device_key=dev.device_key,
                    method_code=code,
                    amount=amt,
                    parsed_balance=bal,
                    merchant=m,
                    trx_id=trx,
                )
                sms = IncomingSmsLog.objects.create(
                    merchant=m,
                    is_sandbox=is_sbx,
                    device_key=dev.device_key,
                    sender=sender,
                    raw_message=msg_body,
                    detected_method=code,
                    parsed_amount=amt,
                    parsed_trx_id=trx,
                    parsed_balance=bal,
                    previous_balance=prev_bal,
                    balance_check_status=bal_status,
                    balance_note=bal_note[:215],
                )
                dev.last_seen_at = timezone.now()
                dev.total_sms_received += 1
                dev.save(update_fields=["last_seen_at", "total_sms_received"])
                matched = try_match_incoming_sms_to_waiting_invoice(sms)
                if matched:
                    messages.success(request, f"SMS synced ({bal_status}) & auto-verified waiting invoice {matched.invoice_id}!")
                else:
                    messages.success(
                        request,
                        f"SMS queued (৳{amt} • TrxID {trx} • Balance Check: {bal_status}) — ready for 2-way match!",
                    )
            return redirect("dashboard_devices")

    # Precompute QR pairing URI for each device so merchant scans once inside the Android app
    device_cards = []
    for d in devices:
        pair_uri = f"altaspay://pair?url={quote(base_url, safe='')}&key={quote(d.device_key, safe='')}&name={quote(d.device_name, safe='')}"
        device_cards.append(
            {
                "obj": d,
                "pair_uri": pair_uri,
                "qr_img_url": f"/qr.png?data={quote(pair_uri, safe='')}",
            }
        )

    sms_logs = IncomingSmsLog.objects.filter(merchant=m, is_owner_vault=False)[:35]
    apk_url = cfg.effective_apk_url()

    return render(
        request,
        "dashboard/devices.html",
        {
            "active_nav": "devices",
            "devices": devices,
            "device_cards": device_cards,
            "sms_logs": sms_logs,
            "base_url": base_url,
            "webhook_endpoint": f"{base_url}/api/v1/sms/incoming",
            "apk_url": apk_url,
        },
    )


@merchant_login_required
def dashboard_invoices(request):
    cfg = ensure_seeded()
    m = request.merchant
    brands = list(Brand.objects.filter(merchant=m))
    base_url = _public_base_url(request, cfg)

    if request.method == "POST":
        if not _require_verify_perm(request):
            return redirect("dashboard_invoices")

        action = request.POST.get("action")
        if action == "create_smart_link":
            if not m.is_subscription_valid():
                messages.error(request, "Your subscription or trial quota has expired. Please upgrade your plan.")
                return redirect("dashboard_billing")

            brand_id = request.POST.get("brand_id")
            brand = next((b for b in brands if str(b.id) == str(brand_id)), brands[0] if brands else None)
            if not brand:
                brand = Brand.objects.create(merchant=m, name=m.business_name, usd_rate=cfg.default_usd_rate)

            title = (request.POST.get("title") or "Smart Payment Link").strip()[:155]
            desc = (request.POST.get("description") or "").strip()[:400]
            currency = (request.POST.get("currency") or "BDT").upper()
            allow_custom = request.POST.get("allow_custom_amount") == "on"
            max_uses = max(0, int(request.POST.get("max_uses") or 0))
            exp_hours = max(0, int(request.POST.get("expiry_hours") or 0))
            success_url = (request.POST.get("success_url") or "").strip()[:390]
            cancel_url = (request.POST.get("cancel_url") or "").strip()[:390]

            try:
                raw_amt = Decimal((request.POST.get("amount") or "0").strip())
            except InvalidOperation:
                raw_amt = Decimal("0")

            if not allow_custom and raw_amt <= 0:
                messages.error(request, "Enter a positive fixed amount or check 'Allow Customer to Enter Custom Amount'.")
                return redirect("dashboard_invoices")

            exp_at = (timezone.now() + timedelta(hours=exp_hours)) if exp_hours > 0 else None
            pl = PaymentLink.objects.create(
                merchant=m,
                brand=brand,
                title=title,
                description=desc,
                allow_custom_amount=allow_custom,
                amount_bdt=max(Decimal("0.00"), raw_amt),
                currency=currency,
                max_uses=max_uses,
                expires_at=exp_at,
                success_url=success_url,
                cancel_url=cancel_url,
            )
            messages.success(request, f"Smart Payment Link & QR Code created: {base_url}/link/{pl.slug}/")
            return redirect("dashboard_invoices")

        elif action == "delete_smart_link":
            PaymentLink.objects.filter(id=request.POST.get("link_id"), merchant=m).delete()
            messages.info(request, "Payment link removed.")
            return redirect("dashboard_invoices")

        elif action == "manual_approve":
            inv = get_object_or_404(Invoice, invoice_id=request.POST.get("invoice_id"), merchant=m, is_plan_upgrade=False)
            audit_note = (request.POST.get("audit_note") or "").strip()[:220]
            if len(audit_note) < 3:
                messages.error(request, "An audit note (reason/reference) is required for manual approval.")
                return redirect("dashboard_invoices")
            inv.manual_audit_note = audit_note
            inv.save(update_fields=["manual_audit_note"])
            actor_lbl = request.staff.email if request.staff else m.email
            mark_invoice_paid(
                inv,
                proof=inv.submitted_proof or "MANUAL",
                method_code=inv.selected_method_code or "manual",
                note=f"Manual Approve ({actor_lbl}): {audit_note}",
                balance_status="MANUAL",
            )
            AuditLog.objects.create(
                actor=actor_lbl,
                actor_role=request.staff_role,
                action=f"Manually Approved {inv.invoice_id}",
                target_merchant=m.email,
                ip_address=get_client_ip(request),
                detail=audit_note,
            )
            messages.success(request, f"Invoice {inv.invoice_id} approved with audit log & webhook dispatched!")
            return redirect("dashboard_invoices")

        elif action == "manual_reject":
            inv = get_object_or_404(Invoice, invoice_id=request.POST.get("invoice_id"), merchant=m, is_plan_upgrade=False)
            audit_note = (request.POST.get("audit_note") or "Rejected by merchant").strip()[:220]
            inv.status = Invoice.STATUS_REJECTED
            inv.manual_audit_note = audit_note
            inv.verification_note = audit_note
            inv.save(update_fields=["status", "manual_audit_note", "verification_note"])
            messages.info(request, f"Invoice {inv.invoice_id} marked REJECTED.")
            return redirect("dashboard_invoices")

        elif action == "mark_refunded":
            inv = get_object_or_404(Invoice, invoice_id=request.POST.get("invoice_id"), merchant=m, is_plan_upgrade=False)
            audit_note = (request.POST.get("audit_note") or "Marked refunded by merchant").strip()[:220]
            inv.status = Invoice.STATUS_REFUNDED
            inv.refunded_at = timezone.now()
            inv.manual_audit_note = audit_note
            inv.verification_note = f"Refunded: {audit_note}"
            inv.save(update_fields=["status", "refunded_at", "manual_audit_note", "verification_note"])
            dispatch_invoice_webhook(inv, event_type="payment.refunded")
            AuditLog.objects.create(
                actor=request.staff.email if request.staff else m.email,
                actor_role=request.staff_role,
                action=f"Marked Refunded {inv.invoice_id}",
                target_merchant=m.email,
                ip_address=get_client_ip(request),
                detail=audit_note,
            )
            messages.info(request, f"Invoice {inv.invoice_id} marked REFUNDED & webhook sent.")
            return redirect("dashboard_invoices")

        elif action == "resend_webhook":
            inv = get_object_or_404(Invoice, invoice_id=request.POST.get("invoice_id"), merchant=m, is_plan_upgrade=False)
            ok, code, _ = dispatch_invoice_webhook(inv)
            if ok:
                messages.success(request, f"Webhook resent (HTTP {code}) for {inv.invoice_id}!")
            else:
                messages.error(request, f"Webhook delivery failed (HTTP {code}). Check your brand Webhook URL.")
            return redirect("dashboard_invoices")

    # Fast Server-Side Search & Multi-Faceted Filtering
    status_filter = (request.GET.get("status") or "").strip().upper()
    brand_filter = (request.GET.get("brand_id") or "").strip()
    method_filter = (request.GET.get("method") or "").strip().lower()
    mode_filter = (request.GET.get("mode") or "").strip().lower()
    date_from = (request.GET.get("date_from") or "").strip()
    date_to = (request.GET.get("date_to") or "").strip()
    q = (request.GET.get("q") or "").strip()

    qs = Invoice.objects.select_related("brand", "matched_sms").filter(merchant=m, is_plan_upgrade=False)
    if status_filter in ("PAID", "PENDING", "REVIEW", "FLAGGED", "REFUNDED", "REJECTED", "EXPIRED"):
        qs = qs.filter(status=status_filter)
    if brand_filter.isdigit():
        qs = qs.filter(brand_id=int(brand_filter))
    if method_filter:
        qs = qs.filter(selected_method_code__iexact=method_filter)
    if mode_filter == "sandbox":
        qs = qs.filter(is_sandbox=True)
    elif mode_filter == "live":
        qs = qs.filter(is_sandbox=False)
    if date_from:
        try:
            dt_f = datetime.strptime(date_from, "%Y-%m-%d").date()
            qs = qs.filter(created_at__date__gte=dt_f)
        except ValueError:
            pass
    if date_to:
        try:
            dt_t = datetime.strptime(date_to, "%Y-%m-%d").date()
            qs = qs.filter(created_at__date__lte=dt_t)
        except ValueError:
            pass
    if q:
        qs = qs.filter(
            Q(invoice_id__icontains=q)
            | Q(order_id__icontains=q)
            | Q(submitted_proof__icontains=q)
            | Q(customer_name__icontains=q)
            | Q(customer_phone__icontains=q)
            | Q(customer_email__icontains=q)
            | Q(payer_info__icontains=q)
        )

    export_fmt = (request.GET.get("export") or "").strip().lower()
    if export_fmt == "csv":
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = 'attachment; filename="altaslabpay_invoices.csv"'
        writer = csv.writer(resp)
        writer.writerow(
            [
                "Invoice ID",
                "Mode",
                "Order ID",
                "Brand",
                "Customer",
                "Phone",
                "Amount BDT",
                "Amount USD",
                "Method",
                "TrxID/Proof",
                "Balance Check",
                "Status",
                "Created At",
            ]
        )
        for inv in qs[:2000]:
            writer.writerow(
                [
                    inv.invoice_id,
                    "SANDBOX" if inv.is_sandbox else "LIVE",
                    inv.order_id,
                    inv.brand.name if inv.brand else "",
                    inv.customer_name,
                    inv.customer_phone or inv.payer_info,
                    inv.amount_bdt,
                    inv.amount_usd,
                    inv.selected_method_code,
                    inv.submitted_proof,
                    inv.balance_delta_status,
                    inv.status,
                    inv.created_at.strftime("%Y-%m-%d %H:%M"),
                ]
            )
        return resp

    if export_fmt == "pdf":
        pdf_bytes = generate_invoices_pdf_bytes(cfg.site_name, m, list(qs[:500]))
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = 'attachment; filename="altaslabpay_statement.pdf"'
        return resp

    smart_links = []
    for pl in PaymentLink.objects.select_related("brand").filter(merchant=m)[:30]:
        full_url = f"{base_url}/link/{pl.slug}/"
        smart_links.append(
            {
                "obj": pl,
                "url": full_url,
                "qr_url": f"/qr.png?data={quote(full_url, safe='')}",
                "qr_download_url": f"/qr.png?data={quote(full_url, safe='')}&download=1&filename={pl.slug}-qr.png",
            }
        )

    methods = PaymentMethodCatalog.objects.filter(is_active=True)

    return render(
        request,
        "dashboard/invoices.html",
        {
            "active_nav": "invoices",
            "invoices": qs[:100],
            "smart_links": smart_links,
            "brands": brands,
            "methods": methods,
            "base_url": base_url,
            "status_filter": status_filter,
            "brand_filter": brand_filter,
            "method_filter": method_filter,
            "mode_filter": mode_filter,
            "date_from": date_from,
            "date_to": date_to,
            "search_q": q,
        },
    )


@merchant_login_required
def dashboard_developers(request):
    cfg = ensure_seeded()
    m = request.merchant
    brands = list(Brand.objects.filter(merchant=m))
    base_url = _public_base_url(request, cfg)

    if request.method == "POST":
        action = request.POST.get("action")
        if action in ("save_webhook", "rotate_api_key", "save_notifications", "toggle_sandbox") and not _require_manage_perm(request):
            return redirect("dashboard_developers")

        if action == "toggle_sandbox":
            m.sandbox_mode = not m.sandbox_mode
            m.save(update_fields=["sandbox_mode"])
            state_lbl = "ENABLED (Test Mode)" if m.sandbox_mode else "DISABLED (Live Production Mode)"
            messages.info(request, f"Developer Sandbox Mode is now {state_lbl}.")
            return redirect("dashboard_developers")

        elif action == "create_sandbox_invoice":
            brand = brands[0] if brands else Brand.objects.create(merchant=m, name=m.business_name, usd_rate=cfg.default_usd_rate)
            inv_id = "SBX-" + secrets.token_hex(4).upper()
            Invoice.objects.create(
                invoice_id=inv_id,
                is_sandbox=True,
                merchant=m,
                brand=brand,
                order_id="TEST-ORDER-101",
                product_name="Developer Sandbox Test Checkout",
                customer_name="Sandbox Tester",
                customer_email=m.email,
                amount_bdt=Decimal("500.00"),
                amount_usd=(Decimal("500.00") / cfg.default_usd_rate).quantize(Decimal("0.01")),
                currency="BDT",
                webhook_url=brand.webhook_url,
                redirect_url="/dashboard/developers/",
                expires_at=timezone.now() + timedelta(hours=4),
            )
            return redirect("checkout_pay", invoice_id=inv_id)

        elif action == "save_webhook":
            b = get_object_or_404(Brand, id=request.POST.get("brand_id"), merchant=m)
            b.webhook_url = (request.POST.get("webhook_url") or "").strip()
            b.success_url = (request.POST.get("success_url") or "").strip()
            b.cancel_url = (request.POST.get("cancel_url") or "").strip()
            b.save(update_fields=["webhook_url", "success_url", "cancel_url"])
            messages.success(request, f"Updated webhook & redirect URLs for {b.name}!")
            return redirect("dashboard_developers")

        elif action == "rotate_api_key":
            b = get_object_or_404(Brand, id=request.POST.get("brand_id"), merchant=m)
            b.api_key = gen_api_key()
            b.test_api_key = gen_test_api_key()
            b.webhook_secret = gen_webhook_secret()
            b.save(update_fields=["api_key", "test_api_key", "webhook_secret"])
            messages.success(request, f"Generated fresh Live + Sandbox API Keys & Webhook Secret for {b.name}!")
            return redirect("dashboard_developers")

        elif action == "retry_webhook":
            inv = get_object_or_404(Invoice, invoice_id=request.POST.get("invoice_id"), merchant=m)
            ok, code, _ = dispatch_invoice_webhook(inv)
            if ok:
                messages.success(request, f"Webhook delivered to server (HTTP {code}) for {inv.invoice_id}!")
            else:
                messages.error(request, f"Webhook retry failed (HTTP {code}). Check your endpoint URL.")
            return redirect("dashboard_developers")

        elif action == "save_notifications":
            m.email_alerts_enabled = request.POST.get("email_alerts_enabled") == "on"
            m.browser_push_enabled = request.POST.get("browser_push_enabled") == "on"
            m.telegram_bot_token = (request.POST.get("telegram_bot_token") or "").strip()
            m.telegram_chat_id = (request.POST.get("telegram_chat_id") or "").strip()
            m.discord_webhook_url = (request.POST.get("discord_webhook_url") or "").strip()
            m.save(
                update_fields=[
                    "email_alerts_enabled",
                    "browser_push_enabled",
                    "telegram_bot_token",
                    "telegram_chat_id",
                    "discord_webhook_url",
                ]
            )
            messages.success(request, "Multi-channel notification settings (Email, Telegram, Discord, Browser) saved!")
            return redirect("dashboard_developers")

    delivery_logs = WebhookDeliveryLog.objects.select_related("invoice", "brand").filter(merchant=m)[:40]

    return render(
        request,
        "dashboard/developers.html",
        {
            "active_nav": "developers",
            "brands": brands,
            "delivery_logs": delivery_logs,
            "base_url": base_url,
        },
    )


@merchant_login_required
def dashboard_team(request):
    m = request.merchant
    brands = list(Brand.objects.filter(merchant=m))

    if request.method == "POST":
        if not _require_manage_perm(request):
            return redirect("dashboard_team")

        action = request.POST.get("action")
        if action == "add_staff":
            full_name = (request.POST.get("full_name") or "").strip()[:95]
            email = (request.POST.get("email") or "").strip().lower()
            pw = request.POST.get("password") or ""
            role = request.POST.get("role") or MerchantStaff.ROLE_SUPPORT
            brand_id = request.POST.get("brand_id")
            scoped_brand = next((b for b in brands if str(b.id) == str(brand_id)), None)

            if role not in dict(MerchantStaff.ROLE_CHOICES):
                role = MerchantStaff.ROLE_SUPPORT

            if not full_name or "@" not in email or len(pw) < 6:
                messages.error(request, "Provide staff name, valid email, and password (min 6 chars).")
                return redirect("dashboard_team")

            if Merchant.objects.filter(email=email).exists() or MerchantStaff.objects.filter(email=email).exists():
                messages.error(request, "That email is already registered on another account.")
                return redirect("dashboard_team")

            MerchantStaff.objects.create(
                merchant=m,
                brand=scoped_brand,
                full_name=full_name,
                email=email,
                password_hash=hash_password(pw),
                role=role,
            )
            AuditLog.objects.create(
                actor=m.email,
                actor_role=request.staff_role,
                action=f"Added Team Staff ({role})",
                target_merchant=m.email,
                ip_address=get_client_ip(request),
                detail=f"{full_name} <{email}>",
            )
            messages.success(request, f"Invited staff member {full_name} ({role})!")
            return redirect("dashboard_team")

        elif action == "update_staff_role":
            st = get_object_or_404(MerchantStaff, id=request.POST.get("staff_id"), merchant=m)
            new_role = request.POST.get("role") or st.role
            if new_role in dict(MerchantStaff.ROLE_CHOICES):
                st.role = new_role
                st.is_active = request.POST.get("is_active") == "on"
                st.save(update_fields=["role", "is_active"])
                messages.success(request, f"Updated permissions for {st.full_name}.")
            return redirect("dashboard_team")

        elif action == "remove_staff":
            st = get_object_or_404(MerchantStaff, id=request.POST.get("staff_id"), merchant=m)
            MerchantSession.objects.filter(staff=st).delete()
            nm = st.full_name
            st.delete()
            messages.info(request, f"Removed staff member {nm}.")
            return redirect("dashboard_team")

    staff_list = MerchantStaff.objects.select_related("brand").filter(merchant=m)
    return render(
        request,
        "dashboard/team.html",
        {
            "active_nav": "team",
            "staff_list": staff_list,
            "brands": brands,
            "role_choices": MerchantStaff.ROLE_CHOICES,
        },
    )


@merchant_login_required
def dashboard_billing(request):
    cfg = ensure_seeded()
    m = request.merchant
    plans = SubscriptionPlan.objects.filter(is_active=True, is_trial=False)
    cur_session_tok = request.session.get("merchant_session_token", "")

    if request.method == "POST":
        if not _require_manage_perm(request):
            return redirect("dashboard_billing")

        action = request.POST.get("action")
        if action == "start_upgrade":
            plan = get_object_or_404(SubscriptionPlan, id=request.POST.get("plan_id"), is_active=True)
            coupon_raw = (request.POST.get("coupon_code") or "").strip().upper()
            final_bdt = plan.price_bdt

            if coupon_raw:
                cp = DiscountCoupon.objects.filter(code__iexact=coupon_raw).first()
                if cp and cp.is_valid():
                    disc = cp.compute_discount(final_bdt)
                    final_bdt = max(Decimal("1.00"), final_bdt - disc)
                    cp.used_count += 1
                    cp.save(update_fields=["used_count"])
                else:
                    messages.error(request, "Invalid or expired coupon code.")
                    return redirect("dashboard_billing")

            usd_amt = (final_bdt / cfg.default_usd_rate).quantize(Decimal("0.01"))
            inv_id = "PLAN-" + secrets.token_hex(4).upper()
            Invoice.objects.create(
                invoice_id=inv_id,
                is_plan_upgrade=True,
                target_plan=plan,
                coupon_code=coupon_raw,
                merchant=m,
                product_name=f"{plan.name} SaaS Subscription ({plan.period_label})",
                amount_bdt=final_bdt,
                amount_usd=usd_amt,
                currency="BDT",
                redirect_url="/dashboard/billing/",
                expires_at=timezone.now() + timedelta(hours=12),
            )
            return redirect("checkout_pay", invoice_id=inv_id)

        elif action == "update_profile":
            m.business_name = (request.POST.get("business_name") or m.business_name).strip()[:115]
            m.phone = (request.POST.get("phone") or "").strip()[:38]
            m.save(update_fields=["business_name", "phone"])
            messages.success(request, "Profile updated!")
            return redirect("dashboard_billing")

        elif action == "change_password":
            cur_pw = request.POST.get("current_password") or ""
            new_pw = request.POST.get("new_password") or ""
            if not check_password(cur_pw, m.password_hash):
                messages.error(request, "Current password does not match.")
                return redirect("dashboard_billing")
            if len(new_pw) < 6:
                messages.error(request, "New password must be at least 6 characters.")
                return redirect("dashboard_billing")
            m.password_hash = hash_password(new_pw)
            m.save(update_fields=["password_hash"])
            MerchantSession.objects.filter(merchant=m).exclude(session_key=cur_session_tok).delete()
            messages.success(request, "Password changed and other active sessions signed out!")
            return redirect("dashboard_billing")

        elif action == "configure_2fa":
            mode = request.POST.get("two_factor_mode") or Merchant.TFA_NONE
            if mode == Merchant.TFA_NONE:
                m.two_factor_mode = Merchant.TFA_NONE
                m.save(update_fields=["two_factor_mode"])
                messages.info(request, "Two-Factor Authentication turned off.")
            elif mode == Merchant.TFA_EMAIL:
                if not cfg.smtp_enabled:
                    messages.warning(request, "Note: Platform SMTP is not yet enabled by Super Admin, so TOTP App 2FA is recommended.")
                m.two_factor_mode = Merchant.TFA_EMAIL
                m.save(update_fields=["two_factor_mode"])
                messages.success(request, "Email OTP Two-Factor Authentication enabled!")
            elif mode == Merchant.TFA_TOTP:
                if not m.totp_secret:
                    m.totp_secret = pyotp.random_base32()
                    m.save(update_fields=["totp_secret"])
                totp_code = (request.POST.get("totp_code") or "").strip().replace(" ", "")
                if not totp_code:
                    messages.info(request, "Scan the TOTP Authenticator QR below and enter the 6-digit code to activate.")
                elif pyotp.TOTP(m.totp_secret).verify(totp_code, valid_window=1):
                    m.two_factor_mode = Merchant.TFA_TOTP
                    m.save(update_fields=["two_factor_mode"])
                    messages.success(request, "Authenticator App (TOTP) 2FA verified and activated!")
                else:
                    messages.error(request, "Invalid 6-digit Authenticator code. Try again.")
            return redirect("dashboard_billing")

        elif action == "generate_totp_secret":
            m.totp_secret = pyotp.random_base32()
            m.save(update_fields=["totp_secret"])
            messages.info(request, "Generated new Authenticator secret. Scan the QR code and confirm with a 6-digit code.")
            return redirect("dashboard_billing")

        elif action == "revoke_session":
            sid = request.POST.get("session_id")
            MerchantSession.objects.filter(id=sid, merchant=m).exclude(session_key=cur_session_tok).delete()
            messages.success(request, "Remote session terminated!")
            return redirect("dashboard_billing")

        elif action == "revoke_other_sessions":
            MerchantSession.objects.filter(merchant=m).exclude(session_key=cur_session_tok).delete()
            messages.success(request, "Signed out of all other devices!")
            return redirect("dashboard_billing")

        elif action == "self_delete_account":
            if request.staff_role != MerchantStaff.ROLE_OWNER:
                messages.error(request, "Only the primary account Owner can delete the account.")
                return redirect("dashboard_billing")
            confirm_word = (request.POST.get("confirm_delete") or "").strip().upper()
            if confirm_word == "DELETE":
                email = m.email
                request.session.pop("merchant_id", None)
                request.session.pop("merchant_session_token", None)
                m.delete()
                AuditLog.objects.create(actor=email, action="Merchant Self-Deleted Account", ip_address=get_client_ip(request))
                messages.info(request, "Your merchant account and all associated records have been permanently deleted.")
                return redirect("landing")
            messages.error(request, "Type DELETE in capital letters to confirm permanent deletion.")

    totp_qr_url = ""
    if m.totp_secret:
        uri = pyotp.totp.TOTP(m.totp_secret).provisioning_uri(name=m.email, issuer_name=cfg.site_name)
        totp_qr_url = f"/qr.png?data={quote(uri, safe='')}"

    brands_used = Brand.objects.filter(merchant=m).count()
    devices_used = SmsBridgeDevice.objects.filter(merchant=m).count()
    sessions = MerchantSession.objects.filter(merchant=m)[:15]
    upgrade_history = Invoice.objects.select_related("target_plan").filter(merchant=m, is_plan_upgrade=True)[:15]

    return render(
        request,
        "dashboard/billing.html",
        {
            "active_nav": "billing",
            "plans": plans,
            "upgrade_history": upgrade_history,
            "brands_used": brands_used,
            "devices_used": devices_used,
            "sessions": sessions,
            "cur_session_tok": cur_session_tok,
            "totp_qr_url": totp_qr_url,
        },
    )
