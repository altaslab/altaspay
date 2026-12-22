"""
JSON REST API, Drop-In UddoktaPay-Compatible Endpoints, Android SMS Bridge Webhook (/api/v1/sms/incoming),
and Built-in Live Support Chat API (/api/chat).
"""
import json
import secrets
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .models import Brand, IncomingSmsLog, Invoice, Merchant, SmsBridgeDevice, SupportMessage, SupportThread
from .seed import ensure_seeded
from .verifiers import (
    is_otp_or_personal_sms,
    parse_bd_payment_sms,
    send_telegram_notification,
    try_match_incoming_sms_to_waiting_invoice,
)


def _extract_api_key(request) -> str:
    for header in ("HTTP_X_API_KEY", "HTTP_RT_UDDOKTAPAY_API_KEY", "HTTP_AUTHORIZATION"):
        val = (request.META.get(header) or "").strip()
        if val:
            if val.lower().startswith("bearer "):
                return val[7:].strip()
            return val
    return ""


def _json_body(request) -> dict:
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return {}


@csrf_exempt
def api_incoming_sms_bridge(request):
    """
    100% Backward & Forward Compatible with AltaslabPay_SMS_Bridge Android App (WebhookDispatcher.kt).
    Expects POST JSON: {"device_key": "...", "sender": "...", "message": "...", "battery": 95}
    """
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "POST required"}, status=405)

    cfg = ensure_seeded()
    data = _json_body(request)
    device_key = (data.get("device_key") or request.META.get("HTTP_X_DEVICE_KEY") or "").strip()
    sender = (data.get("sender") or "MFS").strip()
    message = (data.get("message") or "").strip()
    battery = int(data.get("battery") or 100)

    if not device_key or not message:
        return JsonResponse({"ok": False, "error": "Missing device_key or message"}, status=400)

    if is_otp_or_personal_sms(message):
        return JsonResponse({"ok": True, "ignored": "otp_filtered", "matched_invoice": ""})

    # Check if Owner Vault Key or Merchant Device Key
    is_owner = device_key == cfg.owner_sms_bridge_key
    merchant = None
    if not is_owner:
        dev = SmsBridgeDevice.objects.select_related("merchant").filter(device_key=device_key, is_active=True).first()
        if not dev:
            return JsonResponse({"ok": False, "error": "Invalid or revoked device_key"}, status=401)
        merchant = dev.merchant
        dev.last_battery = max(0, min(100, battery))
        dev.last_seen_at = timezone.now()
        dev.total_sms_received += 1
        dev.save(update_fields=["last_battery", "last_seen_at", "total_sms_received"])

    # Ping test check from Android App button ("TrxID PINGTEST01")
    if "PINGTEST01" in message.upper():
        return JsonResponse({"ok": True, "ping": "pong", "matched_invoice": "HEARTBEAT-OK"})

    method_code, amount, trx_id = parse_bd_payment_sms(sender, message)
    if not trx_id or amount <= 0:
        return JsonResponse({"ok": True, "ignored": "non_payment_sms", "matched_invoice": ""})

    # Deduplicate identical TrxID in SMS queue
    existing = IncomingSmsLog.objects.filter(device_key=device_key, parsed_trx_id__iexact=trx_id).first()
    if existing:
        return JsonResponse({"ok": True, "duplicate": True, "matched_invoice": existing.matched_invoice_id})

    sms_log = IncomingSmsLog.objects.create(
        merchant=merchant,
        is_owner_vault=is_owner,
        device_key=device_key,
        sender=sender,
        raw_message=message[:1000],
        detected_method=method_code,
        parsed_amount=amount,
        parsed_trx_id=trx_id,
    )

    matched_inv = try_match_incoming_sms_to_waiting_invoice(sms_log)
    return JsonResponse(
        {
            "ok": True,
            "detected_method": method_code,
            "amount_bdt": str(amount),
            "trx_id": trx_id,
            "matched_invoice": matched_inv.invoice_id if matched_inv else "",
        }
    )


@csrf_exempt
def api_create_invoice(request):
    """
    Supports both AltaslabPay Native REST (/api/v1/invoices/create)
    and Drop-in UddoktaPay v1/v2 (/api/checkout-v2, /api/checkout).
    """
    if request.method != "POST":
        return JsonResponse({"ok": False, "status": False, "message": "POST required"}, status=405)

    cfg = ensure_seeded()
    api_key = _extract_api_key(request)
    brand = Brand.objects.select_related("merchant", "merchant__plan").filter(api_key=api_key, is_active=True).first()
    if not brand:
        return JsonResponse({"ok": False, "status": False, "message": "Invalid API Key"}, status=401)

    merchant = brand.merchant
    if not merchant.is_subscription_valid():
        return JsonResponse({"ok": False, "status": False, "message": "Merchant SaaS subscription expired"}, status=403)

    data = _json_body(request)
    try:
        raw_amount = Decimal(str(data.get("amount", "0")).strip())
    except (InvalidOperation, ValueError):
        raw_amount = Decimal("0")

    if raw_amount <= 0:
        return JsonResponse({"ok": False, "status": False, "message": "Amount must be positive"}, status=400)

    currency = str(data.get("currency") or "BDT").upper()
    rate = brand.usd_rate if brand.usd_rate > 0 else cfg.default_usd_rate
    if currency == "USD":
        amt_usd = raw_amount.quantize(Decimal("0.01"))
        amt_bdt = (raw_amount * rate).quantize(Decimal("0.01"))
    else:
        amt_bdt = raw_amount.quantize(Decimal("0.01"))
        amt_usd = (raw_amount / rate).quantize(Decimal("0.01"))

    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    order_id = str(data.get("order_id") or meta.get("order_id") or "")[:90]

    inv_id = "INV-" + secrets.token_hex(5).upper()
    inv = Invoice.objects.create(
        invoice_id=inv_id,
        merchant=merchant,
        brand=brand,
        order_id=order_id,
        product_name=str(data.get("product_name") or meta.get("product_name") or brand.name)[:160],
        customer_name=str(data.get("full_name") or data.get("customer_name") or "Customer")[:110],
        customer_email=str(data.get("email") or data.get("customer_email") or "")[:130],
        amount_bdt=amt_bdt,
        amount_usd=amt_usd,
        currency=currency,
        metadata_json=json.dumps(meta),
        webhook_url=str(data.get("webhook_url") or brand.webhook_url or "")[:380],
        redirect_url=str(data.get("redirect_url") or brand.success_url or "")[:380],
        cancel_url=str(data.get("cancel_url") or brand.cancel_url or "")[:380],
        expires_at=timezone.now() + timedelta(hours=6),
    )

    base_url = settings.GATEWAY_PUBLIC_URL or request.build_absolute_uri("/").rstrip("/")
    pay_url = f"{base_url}/pay/{inv.invoice_id}/"

    return JsonResponse(
        {
            "ok": True,
            "status": True,
            "message": "Invoice created",
            "invoice_id": inv.invoice_id,
            "amount_bdt": str(inv.amount_bdt),
            "amount_usd": str(inv.amount_usd),
            "payment_url": pay_url,
        },
        status=201,
    )


@csrf_exempt
def api_verify_invoice(request):
    """
    Supports both /api/v1/invoices/verify and UddoktaPay /api/verify-payment.
    """
    if request.method != "POST":
        return JsonResponse({"ok": False, "status": "ERROR", "message": "POST required"}, status=405)

    api_key = _extract_api_key(request)
    brand = Brand.objects.select_related("merchant").filter(api_key=api_key).first()
    if not brand:
        return JsonResponse({"ok": False, "status": "ERROR", "message": "Invalid API Key"}, status=401)

    data = _json_body(request)
    inv_id = str(data.get("invoice_id") or "").strip()
    inv = Invoice.objects.filter(invoice_id=inv_id, merchant=brand.merchant).first()
    if not inv:
        return JsonResponse({"ok": False, "status": "ERROR", "message": "Invoice not found"}, status=404)

    try:
        meta = json.loads(inv.metadata_json or "{}")
    except Exception:
        meta = {}

    is_paid = inv.status == Invoice.STATUS_PAID
    return JsonResponse(
        {
            "ok": True,
            "status": "COMPLETED" if is_paid else inv.status,
            "payment_status": inv.status,
            "invoice_id": inv.invoice_id,
            "order_id": inv.order_id,
            "full_name": inv.customer_name,
            "email": inv.customer_email,
            "amount": str(inv.amount_bdt if inv.currency == "BDT" else inv.amount_usd),
            "charged_amount": str(inv.amount_bdt),
            "amount_bdt": str(inv.amount_bdt),
            "amount_usd": str(inv.amount_usd),
            "payment_method": inv.selected_method_code,
            "transaction_id": inv.submitted_proof,
            "sender_number": inv.payer_info,
            "metadata": meta,
        }
    )


@csrf_exempt
def api_live_chat(request):
    cfg = ensure_seeded()
    if not cfg.live_chat_enabled:
        return JsonResponse({"ok": False, "messages": []})

    tok = request.session.get("support_chat_token")
    if not tok:
        tok = secrets.token_hex(16)
        request.session["support_chat_token"] = tok

    m_id = request.session.get("merchant_id")
    merchant = Merchant.objects.filter(id=m_id).first() if m_id else None
    label = f"{merchant.business_name} ({merchant.email})" if merchant else f"Visitor-{tok[:6]}"

    thread, _ = SupportThread.objects.get_or_create(
        session_token=tok,
        defaults={"merchant": merchant, "visitor_label": label},
    )
    if merchant and not thread.merchant_id:
        thread.merchant = merchant
        thread.visitor_label = label
        thread.save(update_fields=["merchant", "visitor_label"])

    if request.method == "POST":
        data = _json_body(request)
        body = (data.get("body") or "").strip()[:800]
        if body:
            SupportMessage.objects.create(thread=thread, sender_role="visitor", body=body)
            thread.unread_for_admin = True
            thread.save(update_fields=["unread_for_admin", "updated_at"])
            if cfg.telegram_bot_token and cfg.telegram_chat_id:
                send_telegram_notification(
                    cfg.telegram_bot_token,
                    cfg.telegram_chat_id,
                    f"💬 <b>Live Support Message</b>\nFrom: {thread.visitor_label}\n{body}",
                )

    msgs = [
        {
            "role": msg.sender_role,
            "body": msg.body,
            "time": msg.created_at.strftime("%H:%M"),
        }
        for msg in thread.messages.all()[:50]
    ]
    return JsonResponse({"ok": True, "messages": msgs})
