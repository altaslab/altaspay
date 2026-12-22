"""
Hosted Customer Express Checkout Views (/pay/<invoice_id>)
Supports both Merchant Customer Invoices and Owner SaaS Plan Upgrade Invoices (PLAN-...).
Strictly enforces 3-Mode Dynamic Crypto Stealth & VIP permissions.
"""
from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .models import Invoice, MerchantWallet, PaymentMethodCatalog
from .seed import ensure_seeded
from .verifiers import mark_invoice_paid, try_two_way_sms_match_for_invoice, verify_onchain_usdt


def _available_checkout_wallets(cfg, invoice: Invoice):
    """
    Returns list of dicts describing payment channels available for this specific invoice.
    Enforces Crypto Stealth / VIP permission rules!
    """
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
            owner_map.extend([
                ("usdt_trc20", cfg.owner_usdt_trc20, "TRC20 Address"),
                ("usdt_bep20", cfg.owner_usdt_bep20, "BEP20 Address"),
            ])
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

    # Merchant Customer Invoice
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
    return channels


def checkout_pay_view(request, invoice_id: str):
    cfg = ensure_seeded()
    invoice = get_object_or_404(Invoice.objects.select_related("merchant", "brand", "target_plan"), invoice_id=invoice_id)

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
    store_logo = (
        ""
        if invoice.is_plan_upgrade
        else (invoice.brand.logo_url if invoice.brand and invoice.brand.logo_url else "")
    )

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
        },
    )


def checkout_submit_view(request, invoice_id: str):
    if request.method != "POST":
        return redirect("checkout_pay", invoice_id=invoice_id)

    cfg = ensure_seeded()
    invoice = get_object_or_404(Invoice.objects.select_related("merchant", "brand", "target_plan"), invoice_id=invoice_id)

    if invoice.status == Invoice.STATUS_PAID:
        return redirect("checkout_success", invoice_id=invoice.invoice_id)
    if invoice.status in (Invoice.STATUS_EXPIRED, Invoice.STATUS_REJECTED):
        messages.error(request, f"This invoice is {invoice.status}.")
        return redirect("checkout_pay", invoice_id=invoice.invoice_id)

    method_code = (request.POST.get("method_code") or "").strip().lower()
    proof = (request.POST.get("proof") or "").strip()
    payer_info = (request.POST.get("payer_info") or "").strip()

    if not method_code or len(proof) < 4:
        messages.error(request, "Select a payment method and enter a valid TrxID or TxHash.")
        return redirect("checkout_pay", invoice_id=invoice.invoice_id)

    channels = _available_checkout_wallets(cfg, invoice)
    picked = next((c for c in channels if c["code"] == method_code), None)
    if not picked:
        messages.error(request, "Selected payment channel is not enabled for this invoice.")
        return redirect("checkout_pay", invoice_id=invoice.invoice_id)

    # Anti-replay check: reject already-used proof on PAID invoices
    if Invoice.objects.filter(status=Invoice.STATUS_PAID, submitted_proof__iexact=proof).exclude(id=invoice.id).exists():
        messages.error(request, "This Transaction ID / TxHash has already been used on another paid order!")
        return redirect("checkout_pay", invoice_id=invoice.invoice_id)

    invoice.selected_method_code = method_code
    invoice.submitted_proof = proof.upper() if not picked["is_crypto"] else proof
    invoice.payer_info = payer_info
    invoice.save(update_fields=["selected_method_code", "submitted_proof", "payer_info"])

    # Path A: On-Chain Crypto RPC Auto-Verification (USDT TRC20 / BEP20 / Polygon)
    if picked["is_crypto"] and picked["is_onchain_rpc"]:
        ok, note = verify_onchain_usdt(method_code, proof, picked["account_number"], invoice.amount_usd)
        if ok:
            mark_invoice_paid(invoice, proof=proof, method_code=method_code, note=note)
            return redirect("checkout_success", invoice_id=invoice.invoice_id)
        messages.error(request, note)
        return redirect("checkout_pay", invoice_id=invoice.invoice_id)

    # Path B: BD MFS / Bank Two-Way SMS Bridge Auto-Match
    if not picked["is_crypto"]:
        matched_sms = try_two_way_sms_match_for_invoice(invoice)
        if matched_sms:
            return redirect("checkout_success", invoice_id=invoice.invoice_id)

    # Path C: Waiting for delayed SMS arrival OR Manual Approval (e.g., Binance Pay UID / Bank)
    invoice.status = Invoice.STATUS_REVIEW
    invoice.verification_note = (
        "Submitted — awaiting Binance/Bank verification"
        if method_code in ("binance_pay", "bank")
        else "Submitted — waiting for SMS Bridge auto-sync"
    )
    invoice.save(update_fields=["status", "verification_note"])
    messages.info(
        request,
        "Transaction ID submitted! If your payment SMS arrives within seconds, this page updates to PAID automatically.",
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
