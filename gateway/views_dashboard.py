"""
Dynamic 6-Module Merchant Dashboard (/dashboard/*)
Modules:
  1. Overview & 7-Day Revenue Analytics
  2. Multi-Brand & Receiving Wallets Configurator (Stealth Crypto aware)
  3. Android SMS Bridge Multi-Device Manager + Battery % + Live SMS Simulator
  4. Invoices, Search/Filter, Manual Approve/Reject, Payment Link Generator & CSV Export
  5. Developer API Keys, Webhook Logs & 1-Click Webhook Retry + Telegram Alerts
  6. Automated SaaS Subscription Upgrade (with Discount Coupons) & 1-Click Self-Delete
"""
import csv
import secrets
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .models import (
    AuditLog,
    Brand,
    DiscountCoupon,
    IncomingSmsLog,
    Invoice,
    Merchant,
    MerchantWallet,
    PaymentMethodCatalog,
    SmsBridgeDevice,
    SubscriptionPlan,
    gen_api_key,
    gen_device_key,
    gen_webhook_secret,
)
from .seed import ensure_seeded
from .verifiers import (
    dispatch_invoice_webhook,
    mark_invoice_paid,
    parse_bd_payment_sms,
    try_match_incoming_sms_to_waiting_invoice,
)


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
        if merchant.status == Merchant.STATUS_SUSPENDED and not request.session.get("impersonated_by_vault"):
            request.session.pop("merchant_id", None)
            messages.error(request, "Your account is suspended. Please contact Live Support.")
            return redirect("login")
        request.merchant = merchant
        return view_func(request, *args, **kwargs)

    return _wrapped


@merchant_login_required
def dashboard_overview(request):
    m = request.merchant
    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    paid_qs = Invoice.objects.filter(merchant=m, is_plan_upgrade=False, status=Invoice.STATUS_PAID)
    today_bdt = paid_qs.filter(paid_at__gte=today_start).aggregate(s=Sum("amount_bdt"))["s"] or Decimal("0.00")
    total_bdt = paid_qs.aggregate(s=Sum("amount_bdt"))["s"] or Decimal("0.00")
    paid_count = paid_qs.count()
    pending_count = Invoice.objects.filter(
        merchant=m, is_plan_upgrade=False, status__in=[Invoice.STATUS_PENDING, Invoice.STATUS_REVIEW]
    ).count()

    # Build 7-day chart series
    labels, series_bdt = [], []
    for i in range(6, -1, -1):
        day = (now - timedelta(days=i)).date()
        labels.append(day.strftime("%a"))
        day_sum = (
            paid_qs.filter(paid_at__date=day).aggregate(s=Sum("amount_bdt"))["s"] or Decimal("0.00")
        )
        series_bdt.append(float(day_sum))

    recent_invoices = Invoice.objects.filter(merchant=m, is_plan_upgrade=False)[:8]
    devices = SmsBridgeDevice.objects.filter(merchant=m)

    return render(
        request,
        "dashboard/overview.html",
        {
            "active_nav": "overview",
            "today_bdt": today_bdt,
            "total_bdt": total_bdt,
            "paid_count": paid_count,
            "pending_count": pending_count,
            "chart_labels": labels,
            "chart_series": series_bdt,
            "recent_invoices": recent_invoices,
            "devices": devices,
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
        action = request.POST.get("action")
        if action == "create_brand":
            if len(brands) >= m.effective_max_brands():
                messages.error(request, f"Your current plan allows up to {m.effective_max_brands()} brand(s). Upgrade to add more.")
                return redirect("dashboard_brands")
            new_name = (request.POST.get("name") or "").strip()
            if new_name:
                nb = Brand.objects.create(merchant=m, name=new_name, usd_rate=cfg.default_usd_rate)
                messages.success(request, f"Brand '{nb.name}' created with dedicated API Key!")
                return redirect(f"/dashboard/brands/?brand_id={nb.id}")

        elif action == "save_brand_and_wallets":
            active_brand.name = (request.POST.get("brand_name") or active_brand.name).strip()
            active_brand.logo_url = (request.POST.get("logo_url") or "").strip()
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
            messages.success(request, f"Saved receiving wallets & settings for '{active_brand.name}'!")
            return redirect(f"/dashboard/brands/?brand_id={active_brand.id}")

        elif action == "delete_brand" and len(brands) > 1:
            active_brand.delete()
            messages.success(request, "Brand removed.")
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
    m = request.merchant
    devices = list(SmsBridgeDevice.objects.filter(merchant=m))

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "add_device":
            if len(devices) >= m.effective_max_devices():
                messages.error(request, f"Your plan supports up to {m.effective_max_devices()} Android device(s).")
            else:
                dname = (request.POST.get("device_name") or "SIM Phone").strip()
                SmsBridgeDevice.objects.create(merchant=m, device_name=dname)
                messages.success(request, "New Android SMS Bridge Device Key created!")
            return redirect("dashboard_devices")

        elif action == "rotate_key":
            dev = get_object_or_404(SmsBridgeDevice, id=request.POST.get("device_id"), merchant=m)
            dev.device_key = gen_device_key()
            dev.save(update_fields=["device_key"])
            messages.success(request, f"Rotated key for {dev.device_name}.")
            return redirect("dashboard_devices")

        elif action == "delete_device" and len(devices) > 1:
            dev = get_object_or_404(SmsBridgeDevice, id=request.POST.get("device_id"), merchant=m)
            dev.delete()
            messages.success(request, "Device deleted.")
            return redirect("dashboard_devices")

        elif action == "simulate_sms":
            sender = (request.POST.get("sender") or "bKash").strip()
            msg_body = (request.POST.get("message") or "").strip()
            dev = devices[0] if devices else SmsBridgeDevice.objects.create(merchant=m)
            code, amt, trx = parse_bd_payment_sms(sender, msg_body)
            if not trx or amt <= 0:
                messages.error(request, "Could not detect valid Amount + TrxID (or message was blocked by OTP filter).")
            else:
                sms = IncomingSmsLog.objects.create(
                    merchant=m,
                    device_key=dev.device_key,
                    sender=sender,
                    raw_message=msg_body,
                    detected_method=code,
                    parsed_amount=amt,
                    parsed_trx_id=trx,
                )
                dev.last_seen_at = timezone.now()
                dev.total_sms_received += 1
                dev.save(update_fields=["last_seen_at", "total_sms_received"])
                matched = try_match_incoming_sms_to_waiting_invoice(sms)
                if matched:
                    messages.success(request, f"SMS synced & instantly auto-verified waiting invoice {matched.invoice_id}!")
                else:
                    messages.success(request, f"SMS queued (৳{amt} • TrxID {trx}) — ready for 2-way checkout match!")
            return redirect("dashboard_devices")

    sms_logs = IncomingSmsLog.objects.filter(merchant=m, is_owner_vault=False)[:30]
    base_url = settings.GATEWAY_PUBLIC_URL or request.build_absolute_uri("/").rstrip("/")

    return render(
        request,
        "dashboard/devices.html",
        {
            "active_nav": "devices",
            "devices": devices,
            "sms_logs": sms_logs,
            "webhook_endpoint": f"{base_url}/api/v1/sms/incoming",
        },
    )


@merchant_login_required
def dashboard_invoices(request):
    cfg = ensure_seeded()
    m = request.merchant
    brands = list(Brand.objects.filter(merchant=m))

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_link":
            if not m.is_subscription_valid():
                messages.error(request, "Your subscription or trial quota has expired. Please upgrade your plan.")
                return redirect("dashboard_billing")

            brand_id = request.POST.get("brand_id")
            brand = next((b for b in brands if str(b.id) == str(brand_id)), brands[0] if brands else None)
            title = (request.POST.get("product_name") or "Payment Link").strip()
            currency = (request.POST.get("currency") or "BDT").upper()
            try:
                raw_amt = Decimal((request.POST.get("amount") or "0").strip())
            except InvalidOperation:
                raw_amt = Decimal("0")

            if raw_amt <= 0:
                messages.error(request, "Enter a valid positive amount.")
                return redirect("dashboard_invoices")

            rate = brand.usd_rate if (brand and brand.usd_rate > 0) else cfg.default_usd_rate
            if currency == "USD":
                amt_usd = raw_amt.quantize(Decimal("0.01"))
                amt_bdt = (raw_amt * rate).quantize(Decimal("0.01"))
            else:
                amt_bdt = raw_amt.quantize(Decimal("0.01"))
                amt_usd = (raw_amt / rate).quantize(Decimal("0.01"))

            inv_id = "INV-" + secrets.token_hex(4).upper()
            Invoice.objects.create(
                invoice_id=inv_id,
                merchant=m,
                brand=brand,
                product_name=title,
                amount_bdt=amt_bdt,
                amount_usd=amt_usd,
                currency=currency,
                expires_at=timezone.now() + timedelta(hours=24),
            )
            messages.success(request, f"Created Payment Link {inv_id}!")
            return redirect("dashboard_invoices")

        elif action == "manual_approve":
            inv = get_object_or_404(Invoice, invoice_id=request.POST.get("invoice_id"), merchant=m, is_plan_upgrade=False)
            mark_invoice_paid(
                inv,
                proof=inv.submitted_proof or "MANUAL",
                method_code=inv.selected_method_code or "manual",
                note="Manually approved by merchant",
            )
            messages.success(request, f"Invoice {inv.invoice_id} marked PAID & webhook triggered!")
            return redirect("dashboard_invoices")

        elif action == "manual_reject":
            inv = get_object_or_404(Invoice, invoice_id=request.POST.get("invoice_id"), merchant=m, is_plan_upgrade=False)
            inv.status = Invoice.STATUS_REJECTED
            inv.verification_note = "Rejected by merchant"
            inv.save(update_fields=["status", "verification_note"])
            messages.info(request, f"Invoice {inv.invoice_id} marked REJECTED.")
            return redirect("dashboard_invoices")

    status_filter = (request.GET.get("status") or "").strip().upper()
    q = (request.GET.get("q") or "").strip()

    qs = Invoice.objects.select_related("brand").filter(merchant=m, is_plan_upgrade=False)
    if status_filter in ("PAID", "PENDING", "REVIEW", "REJECTED", "EXPIRED"):
        qs = qs.filter(status=status_filter)
    if q:
        qs = qs.filter(invoice_id__icontains=q) | Invoice.objects.filter(
            merchant=m, is_plan_upgrade=False, submitted_proof__icontains=q
        )

    if request.GET.get("export") == "csv":
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = 'attachment; filename="altaslabpay_invoices.csv"'
        writer = csv.writer(resp)
        writer.writerow(["Invoice ID", "Order ID", "Brand", "Amount BDT", "Amount USD", "Method", "TrxID/Proof", "Status", "Created At"])
        for inv in qs[:1000]:
            writer.writerow([
                inv.invoice_id,
                inv.order_id,
                inv.brand.name if inv.brand else "",
                inv.amount_bdt,
                inv.amount_usd,
                inv.selected_method_code,
                inv.submitted_proof,
                inv.status,
                inv.created_at.strftime("%Y-%m-%d %H:%M"),
            ])
        return resp

    return render(
        request,
        "dashboard/invoices.html",
        {
            "active_nav": "invoices",
            "invoices": qs[:80],
            "brands": brands,
            "status_filter": status_filter,
            "search_q": q,
        },
    )


@merchant_login_required
def dashboard_developers(request):
    m = request.merchant
    brands = list(Brand.objects.filter(merchant=m))

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save_webhook":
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
            b.webhook_secret = gen_webhook_secret()
            b.save(update_fields=["api_key", "webhook_secret"])
            messages.success(request, f"Generated fresh API Key & Webhook Secret for {b.name}!")
            return redirect("dashboard_developers")

        elif action == "retry_webhook":
            inv = get_object_or_404(Invoice, invoice_id=request.POST.get("invoice_id"), merchant=m, status=Invoice.STATUS_PAID)
            ok, code, _ = dispatch_invoice_webhook(inv)
            if ok:
                messages.success(request, f"Webhook delivered to server (HTTP {code}) for {inv.invoice_id}!")
            else:
                messages.error(request, f"Webhook retry failed (HTTP {code}). Check your endpoint URL.")
            return redirect("dashboard_developers")

        elif action == "save_telegram":
            m.telegram_bot_token = (request.POST.get("telegram_bot_token") or "").strip()
            m.telegram_chat_id = (request.POST.get("telegram_chat_id") or "").strip()
            m.save(update_fields=["telegram_bot_token", "telegram_chat_id"])
            messages.success(request, "Telegram instant payment alert settings saved!")
            return redirect("dashboard_developers")

    webhook_logs = Invoice.objects.filter(merchant=m, is_plan_upgrade=False, status=Invoice.STATUS_PAID)[:20]
    base_url = settings.GATEWAY_PUBLIC_URL or request.build_absolute_uri("/").rstrip("/")

    return render(
        request,
        "dashboard/developers.html",
        {
            "active_nav": "developers",
            "brands": brands,
            "webhook_logs": webhook_logs,
            "base_url": base_url,
        },
    )


@merchant_login_required
def dashboard_billing(request):
    cfg = ensure_seeded()
    m = request.merchant
    plans = SubscriptionPlan.objects.filter(is_active=True, is_trial=False)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "start_upgrade":
            plan = get_object_or_404(SubscriptionPlan, id=request.POST.get("plan_id"), is_active=True)
            coupon_raw = (request.POST.get("coupon_code") or "").strip().upper()
            final_bdt = plan.price_bdt

            if coupon_raw:
                cp = DiscountCoupon.objects.filter(code__iexact=coupon_raw).first()
                if cp and cp.is_valid():
                    disc = (final_bdt * Decimal(cp.discount_percent) / Decimal("100")).quantize(Decimal("0.01"))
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

        elif action == "self_delete_account":
            confirm_word = (request.POST.get("confirm_delete") or "").strip().upper()
            if confirm_word == "DELETE":
                email = m.email
                request.session.pop("merchant_id", None)
                m.delete()
                AuditLog.objects.create(actor=email, action="Merchant Self-Deleted Account")
                messages.info(request, "Your merchant account and all associated records have been permanently deleted.")
                return redirect("landing")
            messages.error(request, "Type DELETE in capital letters to confirm permanent deletion.")

    upgrade_history = Invoice.objects.select_related("target_plan").filter(merchant=m, is_plan_upgrade=True)[:15]
    return render(
        request,
        "dashboard/billing.html",
        {
            "active_nav": "billing",
            "plans": plans,
            "upgrade_history": upgrade_history,
        },
    )
