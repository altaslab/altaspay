"""
Hosted Customer Express Checkout Views (/pay/<invoice_id>) & Shareable Smart Payment Links (/link/<slug>/)
Supports Merchant Customer Invoices, Sandbox Test Checkout, and Owner SaaS Plan Upgrades.
Enforces 3-Mode Dynamic Crypto Stealth, Balance Delta Shield, Duplicate Replay Shield & Brute-Force Rate Limiting.
"""
import secrets
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .middleware import get_client_ip
from .models import Invoice, MerchantWallet, PaymentLink, PaymentMethodCatalog, SecurityAnomaly
from .seed import ensure_seeded
from .verifiers import mark_invoice_paid, try_two_way_sms_match_for_invoice, verify_onchain_usdt


def _available_checkout_wallets(cfg, invoice: Invoice):
    allow_crypto = cfg.can_merchant_use_crypto(invoice.merchant)
    channels = []

    if invoice.is_plan_upgrade:
        owner_map = [
            ("bkash", cfg.owner_bkash, "Personal"),
            ("nagad", cfg.owner_nagad, "Personal"),
            ("rocket", cfg.owner_rocket, "Personal"),
            ("upay", cfg.owner_upay, "Personal"),
            ("bank", cfg.owner_bank, "Bank Transfer"),
        ]
        if allow_crypto:
            owner_map.extend(
                [
                    ("usdt_trc20", cfg.owner_usdt_trc20, "TRC20 Address"),
                    ("usdt_bep20", cfg.owner_usdt_bep20, "BEP20 Address"),
                ]
            )
        code_to_acc = {c: (acc, typ) for c, acc, typ in owner_map if acc}
        catalog = PaymentMethodCatalog.objects.filter(is_active=True, code__in=code_to_acc.keys())
        for m in catalog:
            if m.is_crypto and not allow_crypto:
                continue
            acc, typ = code_to_acc[m.code]
            channels.append(
                {
                    "code": m.code,
                    "name": m.name,
                    "category": m.category,
                    "color": m.brand_color,
                    "badge": m.badge_text,
                    "currency_mode": m.currency_mode,
                    "is_crypto": m.is_crypto,
                    "is_onchain_rpc": m.is_onchain_rpc,
                    "account_number": acc,
                    "account_type": typ,
                    "instructions": m.default_instructions,
                }
            )
        return channels

    if not invoice.brand:
        return channels

    qs = MerchantWallet.objects.select_related("method").filter(
        brand=invoice.brand,
        is_enabled=True,
        method__is_active=True,
    )
    for w in qs:
        if w.method.is_crypto and not allow_crypto:
            continue
        if not w.account_number.strip():
            continue
        channels.append(
            {
                "code": w.method.code,
                "name": w.method.name,
                "category": w.method.category,
                "color": w.method.brand_color,
                "badge": w.method.badge_text,
                "currency_mode": w.method.currency_mode,
                "is_crypto": w.method.is_crypto,
                "is_onchain_rpc": w.method.is_onchain_rpc,
                "account_number": w.account_number,
                "account_type": w.account_type,
                "instructions": w.custom_instructions or w.method.default_instructions,
            }
        )

    # For Sandbox invoices when merchant hasn't added wallets yet, provide safe mock wallets so developers can test right away
    if not channels and invoice.is_sandbox:
        for m in PaymentMethodCatalog.objects.filter(is_active=True, is_crypto=False)[:4]:
            channels.append(
                {
                    "code": m.code,
                    "name": m.name,
                    "category": m.category,
                    "color": m.brand_color,
                    "badge": "SANDBOX MOCK",
                    "currency_mode": "BDT",
                    "is_crypto": False,
                    "is_onchain_rpc": False,
                    "account_number": "01700-SANDBOX",
                    "account_type": "Sandbox Test",
                    "instructions": "Sandbox Mode: Click 'Simulate Instant Sandbox Payment' or submit any test TrxID.",
                }
            )
    return channels


def smart_payment_link_view(request, slug: str):
    cfg = ensure_seeded()
    link = get_object_or_404(PaymentLink.objects.select_related("merchant", "brand"), slug=slug)

    if not link.is_usable() or not link.merchant.is_subscription_valid():
        return render(request, "checkout/link.html", {"link": link, "is_expired": True})

    if request.method == "POST":
        cname = (request.POST.get("customer_name") or "Customer").strip()[:110]
        cphone = (request.POST.get("customer_phone") or "").strip()[:44]
        cemail = (request.POST.get("customer_email") or "").strip()[:130]

        if link.allow_custom_amount:
            try:
                raw_amt = Decimal((request.POST.get("amount") or "0").strip())
            except InvalidOperation:
                raw_amt = Decimal("0")
        else:
            raw_amt = link.amount_bdt

        if raw_amt <= 0:
            messages.error(request, "Enter a valid positive payment amount.")
            return redirect("smart_payment_link", slug=link.slug)

        rate = link.brand.usd_rate if link.brand.usd_rate > 0 else cfg.default_usd_rate
        if link.currency == "USD":
            amt_usd = raw_amt.quantize(Decimal("0.01"))
            amt_bdt = (raw_amt * rate).quantize(Decimal("0.01"))
        else:
            amt_bdt = raw_amt.quantize(Decimal("0.01"))
            amt_usd = (raw_amt / rate).quantize(Decimal("0.01"))

        inv_id = "INV-" + secrets.token_hex(5).upper()
        Invoice.objects.create(
            invoice_id=inv_id,
            merchant=link.merchant,
            brand=link.brand,
            payment_link=link,
            product_name=link.title,
            customer_name=cname,
            customer_phone=cphone,
            customer_email=cemail,
            amount_bdt=amt_bdt,
            amount_usd=amt_usd,
            currency=link.currency,
            redirect_url=link.success_url or link.brand.success_url,
            cancel_url=link.cancel_url or link.brand.cancel_url,
            customer_ip=get_client_ip(request),
            customer_user_agent=(request.META.get("HTTP_USER_AGENT") or "")[:230],
            expires_at=timezone.now() + timedelta(hours=6),
        )
        return redirect("checkout_pay", invoice_id=inv_id)

    return render(request, "checkout/link.html", {"link": link, "is_expired": False})


def checkout_pay_view(request, invoice_id: str):
    cfg = ensure_seeded()
    invoice = get_object_or_404(
        Invoice.objects.select_related("merchant", "brand", "target_plan"),
        invoice_id=invoice_id,
    )

    if invoice.status == Invoice.STATUS_PENDING and invoice.expires_at and timezone.now() > invoice.expires_at:
        invoice.status = Invoice.STATUS_EXPIRED
        invoice.save(update_fields=["status"])

    channels = _available_checkout_wallets(cfg, invoice)
    has_mfs = any(c["category"] == "mfs" for c in channels)
    has_bank = any(c["category"] == "bank" for c in channels)
    has_crypto = any(c["category"] == "crypto" for c in channels)

    store_name = (
        f"{cfg.site_name} SaaS Billing"
        if invoice.is_plan_upgrade
        else (invoice.brand.name if invoice.brand else invoice.merchant.business_name)
    )
    store_logo = "" if invoice.is_plan_upgrade else (invoice.brand.logo_url if invoice.brand and invoice.brand.logo_url else "")
    theme_color = invoice.brand.theme_color if (invoice.brand and not invoice.is_plan_upgrade) else "#1348D6"

    return render(
        request,
        "checkout/pay.html",
        {
            "invoice": invoice,
            "channels": channels,
            "has_mfs": has_mfs,
            "has_bank": has_bank,
            "has_crypto": has_crypto,
            "store_name": store_name,
            "store_logo": store_logo,
            "theme_color": theme_color,
        },
    )


def checkout_submit_view(request, invoice_id: str):
    if request.method != "POST":
        return redirect("checkout_pay", invoice_id=invoice_id)

    cfg = ensure_seeded()
    ip = get_client_ip(request)
    ua = (request.META.get("HTTP_USER_AGENT") or "")[:230]
    invoice = get_object_or_404(
        Invoice.objects.select_related("merchant", "brand", "target_plan"),
        invoice_id=invoice_id,
    )

    if invoice.status == Invoice.STATUS_PAID:
        return redirect("checkout_success", invoice_id=invoice.invoice_id)
    if invoice.status in (Invoice.STATUS_EXPIRED, Invoice.STATUS_REJECTED, Invoice.STATUS_REFUNDED):
        messages.error(request, f"This invoice is {invoice.status}.")
        return redirect("checkout_pay", invoice_id=invoice.invoice_id)

    # Developer Sandbox 1-Click Instant Test Payment
    if invoice.is_sandbox and request.POST.get("sandbox_instant") == "1":
        method_code = (request.POST.get("method_code") or "bkash").strip().lower()
        fake_trx = "SBX" + secrets.token_hex(4).upper()
        invoice.customer_ip = ip
        invoice.customer_user_agent = ua
        invoice.payer_info = "01700000000"
        invoice.save(update_fields=["customer_ip", "customer_user_agent", "payer_info"])
        mark_invoice_paid(
            invoice,
            proof=fake_trx,
            method_code=method_code,
            note="Sandbox Test Mode instant verification",
            balance_status="SANDBOX",
        )
        return redirect("checkout_success", invoice_id=invoice.invoice_id)

    # Brute-force rate-limit check per IP (unverified REVIEW/FLAGGED submissions in last 15 min)
    window_start = timezone.now() - timedelta(minutes=15)
    recent_unmatched = Invoice.objects.filter(
        customer_ip=ip,
        status__in=[Invoice.STATUS_REVIEW, Invoice.STATUS_FLAGGED],
        created_at__gte=window_start,
    ).count()
    if recent_unmatched >= max(4, cfg.trx_brute_force_limit):
        SecurityAnomaly.objects.create(
            merchant=invoice.merchant,
            invoice=invoice,
            anomaly_type=SecurityAnomaly.TYPE_BRUTE_FORCE,
            severity=SecurityAnomaly.SEV_HIGH,
            ip_address=ip,
            detail=f"IP {ip} exceeded TrxID submission limit ({recent_unmatched} unverified attempts in 15m).",
        )
        messages.error(request, "Too many unverified TrxID attempts from your IP. Wait 15 minutes or contact support.")
        return redirect("checkout_pay", invoice_id=invoice.invoice_id)

    method_code = (request.POST.get("method_code") or "").strip().lower()
    proof = (request.POST.get("proof") or "").strip()
    payer_info = (request.POST.get("payer_info") or "").strip()[:115]

    if not method_code or len(proof) < 4:
        messages.error(request, "Select a payment method and enter a valid TrxID or TxHash.")
        return redirect("checkout_pay", invoice_id=invoice.invoice_id)

    channels = _available_checkout_wallets(cfg, invoice)
    picked = next((c for c in channels if c["code"] == method_code), None)
    if not picked:
        messages.error(request, "Selected payment channel is not enabled for this invoice.")
        return redirect("checkout_pay", invoice_id=invoice.invoice_id)

    # Duplicate Replay Shield across all PAID orders
    if Invoice.objects.filter(status=Invoice.STATUS_PAID, submitted_proof__iexact=proof).exclude(id=invoice.id).exists():
        SecurityAnomaly.objects.create(
            merchant=invoice.merchant,
            invoice=invoice,
            anomaly_type=SecurityAnomaly.TYPE_REPLAY,
            severity=SecurityAnomaly.SEV_MEDIUM,
            ip_address=ip,
            detail=f"Blocked duplicate TrxID replay attempt '{proof}' on invoice {invoice.invoice_id}.",
        )
        messages.error(request, "This Transaction ID / TxHash has already been used on another paid order!")
        return redirect("checkout_pay", invoice_id=invoice.invoice_id)

    invoice.selected_method_code = method_code
    invoice.submitted_proof = proof.upper() if not picked["is_crypto"] else proof
    invoice.payer_info = payer_info
    invoice.customer_ip = ip
    invoice.customer_user_agent = ua
    if payer_info and not invoice.customer_phone:
        invoice.customer_phone = payer_info[:45]
    invoice.save(
        update_fields=[
            "selected_method_code",
            "submitted_proof",
            "payer_info",
            "customer_ip",
            "customer_user_agent",
            "customer_phone",
        ]
    )

    # Path A: On-Chain Crypto RPC Auto-Verification
    if picked["is_crypto"] and picked["is_onchain_rpc"]:
        ok, note = verify_onchain_usdt(method_code, proof, picked["account_number"], invoice.amount_usd)
        if ok:
            mark_invoice_paid(invoice, proof=proof, method_code=method_code, note=note, balance_status="ONCHAIN")
            return redirect("checkout_success", invoice_id=invoice.invoice_id)
        messages.error(request, note)
        return redirect("checkout_pay", invoice_id=invoice.invoice_id)

    # Path B: BD MFS / Bank Two-Way SMS Bridge Auto-Match (with PostgreSQL lock & Balance Delta check)
    if not picked["is_crypto"]:
        matched_sms = try_two_way_sms_match_for_invoice(invoice)
        if matched_sms:
            return redirect("checkout_success", invoice_id=invoice.invoice_id)
        if invoice.status == Invoice.STATUS_FLAGGED:
            messages.warning(
                request,
                "Your payment proof requires quick manual review by the store due to a balance verification flag.",
            )
            return redirect("checkout_pay", invoice_id=invoice.invoice_id)

    # Path C: Waiting for delayed SMS arrival OR Manual Approval
    invoice.status = Invoice.STATUS_REVIEW
    invoice.verification_note = (
        "Submitted — awaiting Binance/Bank verification"
        if method_code in ("binance_pay", "bank")
        else "Submitted — waiting for SMS Bridge auto-sync"
    )
    invoice.save(update_fields=["status", "verification_note"])
    messages.info(
        request,
        "Transaction ID submitted! As soon as the payment SMS arrives, this screen updates to PAID automatically.",
    )
    return redirect("checkout_pay", invoice_id=invoice.invoice_id)


def checkout_poll_status(request, invoice_id: str):
    invoice = get_object_or_404(Invoice, invoice_id=invoice_id)
    return JsonResponse(
        {
            "invoice_id": invoice.invoice_id,
            "status": invoice.status,
            "redirect_url": invoice.redirect_url or f"/success/{invoice.invoice_id}/",
        }
    )


def checkout_status_screen(request, invoice_id: str, outcome: str):
    ensure_seeded()
    invoice = get_object_or_404(Invoice.objects.select_related("merchant", "brand"), invoice_id=invoice_id)
    if outcome not in ("success", "failed", "cancel"):
        raise Http404()
    if outcome == "cancel" and invoice.status == Invoice.STATUS_PENDING:
        invoice.status = Invoice.STATUS_EXPIRED
        invoice.save(update_fields=["status"])
    return render(request, "checkout/status.html", {"invoice": invoice, "outcome": outcome})
