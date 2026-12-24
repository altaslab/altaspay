"""
JSON REST API, Drop-In UddoktaPay-Compatible Endpoints, Android SMS Bridge Webhook (/api/v1/sms/incoming),
Dynamic SMS Bridge App Sync (/api/v1/sms/config), and Upgraded Live Support Chat API (/api/chat) with Image/PDF Upload.
"""
import json
import secrets
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .middleware import get_client_ip
from .models import (
    Brand,
    IncomingSmsLog,
    Invoice,
    Merchant,
    PaymentMethodCatalog,
    SmsBridgeDevice,
    SupportMessage,
    SupportThread,
)
from .seed import ensure_seeded
from .utils import save_safe_upload
from .verifiers import (
    evaluate_sms_balance_delta,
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
def api_sms_bridge_config(request):
    """
    Dynamic Configuration Endpoint for AltaslabPay SMS Bridge Android App (`GET /api/v1/sms/config`).
    Allows Super Admin to update payment sender IDs or push APK release notices dynamically without app redeploys.
    """
    cfg = ensure_seeded()
    sender_tokens = []
    for m in PaymentMethodCatalog.objects.filter(is_active=True, is_crypto=False):
        if m.sms_senders:
            for tok in m.sms_senders.split(","):
                clean = tok.strip()
                if clean and clean.upper() not in [x.upper() for x in sender_tokens]:
                    sender_tokens.append(clean)

    base_url = (cfg.public_domain or settings.GATEWAY_PUBLIC_URL or request.build_absolute_uri("/")).rstrip("/")
    apk_url = cfg.effective_apk_url()
    if apk_url.startswith("/"):
        apk_url = f"{base_url}{apk_url}"

    return JsonResponse(
        {
            "ok": True,
            "site_name": cfg.site_name,
            "server_url": base_url,
            "allowed_senders": ",".join(sender_tokens) or "bKash,NAGAD,16216,ROCKET,upay,CellFin,IBBL,DBBL,BANK,NPSB",
            "apk_version_name": cfg.apk_version_name,
            "apk_version_code": cfg.apk_version_code,
            "apk_force_update": cfg.apk_force_update,
            "apk_download_url": apk_url,
            "apk_changelog": cfg.apk_changelog,
        }
    )


@csrf_exempt
def api_incoming_sms_bridge(request):
    """
    100% Backward & Forward Compatible with AltaslabPay SMS Bridge Android App (v3 & v4).
    Expects POST JSON: {"device_key": "...", "sender": "...", "message": "...", "battery": 95, "app_version": "4.0.0"}
    """
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "POST required"}, status=405)

    cfg = ensure_seeded()
    data = _json_body(request)
    device_key = (data.get("device_key") or request.META.get("HTTP_X_DEVICE_KEY") or "").strip()
    sender = (data.get("sender") or "MFS").strip()[:78]
    message = (data.get("message") or "").strip()
    app_ver = str(data.get("app_version") or request.META.get("HTTP_X_APP_VERSION") or "").strip()[:30]
    try:
        battery = int(data.get("battery") or 100)
    except (TypeError, ValueError):
        battery = 100

    if not device_key or not message:
        return JsonResponse({"ok": False, "error": "Missing device_key or message"}, status=400)

    is_owner = device_key == cfg.owner_sms_bridge_key
    merchant = None
    if not is_owner:
        dev = SmsBridgeDevice.objects.select_related("merchant").filter(device_key=device_key, is_active=True).first()
        if not dev:
            return JsonResponse({"ok": False, "error": "Invalid or revoked device_key"}, status=401)
        merchant = dev.merchant
        dev.last_battery = max(0, min(100, battery))
        dev.last_seen_at = timezone.now()
        dev.last_ip = get_client_ip(request)
        if app_ver:
            dev.app_version = app_ver
        dev.offline_alert_sent = False
        dev.total_sms_received += 1
        dev.save(
            update_fields=[
                "last_battery",
                "last_seen_at",
                "last_ip",
                "app_version",
                "offline_alert_sent",
                "total_sms_received",
            ]
        )

    if "PINGTEST01" in message.upper():
        return JsonResponse(
            {
                "ok": True,
                "ping": "pong",
                "matched_invoice": "HEARTBEAT-OK",
                "latest_apk_version": cfg.apk_version_name,
            }
        )

    if is_otp_or_personal_sms(message):
        return JsonResponse({"ok": True, "ignored": "otp_filtered", "matched_invoice": ""})

    method_code, amount, trx_id, parsed_balance = parse_bd_payment_sms(sender, message)
    if not trx_id or amount <= 0:
        return JsonResponse({"ok": True, "ignored": "non_payment_sms", "matched_invoice": ""})

    existing = IncomingSmsLog.objects.filter(device_key=device_key, parsed_trx_id__iexact=trx_id).first()
    if existing:
        return JsonResponse({"ok": True, "duplicate": True, "matched_invoice": existing.matched_invoice_id})

    bal_status, prev_bal, bal_note = evaluate_sms_balance_delta(
        device_key=device_key,
        method_code=method_code,
        amount=amount,
        parsed_balance=parsed_balance,
        merchant=merchant,
        trx_id=trx_id,
    )

    sms_log = IncomingSmsLog.objects.create(
        merchant=merchant,
        is_owner_vault=is_owner,
        device_key=device_key,
        sender=sender,
        raw_message=message[:1200],
        detected_method=method_code,
        parsed_amount=amount,
        parsed_trx_id=trx_id,
        parsed_balance=parsed_balance,
        previous_balance=prev_bal,
        balance_check_status=bal_status,
        balance_note=bal_note[:215],
    )

    matched_inv = try_match_incoming_sms_to_waiting_invoice(sms_log)
    return JsonResponse(
        {
            "ok": True,
            "detected_method": method_code,
            "amount_bdt": str(amount),
            "trx_id": trx_id,
            "balance_status": bal_status,
            "matched_invoice": matched_inv.invoice_id if matched_inv else "",
        }
    )


@csrf_exempt
def api_create_invoice(request):
    """
    Supports AltaslabPay Native REST (/api/v1/invoices/create),
    UddoktaPay Drop-in (/api/checkout-v2, /api/checkout),
    and Developer Sandbox Mode (when authenticated with `ap_test_...` API Key).
    """
    if request.method != "POST":
        return JsonResponse({"ok": False, "status": False, "message": "POST required"}, status=405)

    cfg = ensure_seeded()
    api_key = _extract_api_key(request)
    is_sandbox_key = api_key.startswith("ap_test_")

    if is_sandbox_key:
        brand = Brand.objects.select_related("merchant", "merchant__plan").filter(test_api_key=api_key, is_active=True).first()
    else:
        brand = Brand.objects.select_related("merchant", "merchant__plan").filter(api_key=api_key, is_active=True).first()

    if not brand:
        return JsonResponse({"ok": False, "status": False, "message": "Invalid API Key"}, status=401)

    merchant = brand.merchant
    is_sandbox = is_sandbox_key or bool(merchant.sandbox_mode)
    if not is_sandbox and not merchant.is_subscription_valid():
        return JsonResponse({"ok": False, "status": False, "message": "Merchant SaaS subscription expired"}, status=403)

    data = _json_body(request)
    if data.get("sandbox") is True:
        is_sandbox = True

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

    prefix = "SBX-" if is_sandbox else "INV-"
    inv_id = prefix + secrets.token_hex(5).upper()
    inv = Invoice.objects.create(
        invoice_id=inv_id,
        is_sandbox=is_sandbox,
        merchant=merchant,
        brand=brand,
        order_id=order_id,
        product_name=str(data.get("product_name") or meta.get("product_name") or brand.name)[:160],
        customer_name=str(data.get("full_name") or data.get("customer_name") or "Customer")[:110],
        customer_email=str(data.get("email") or data.get("customer_email") or "")[:130],
        customer_phone=str(data.get("phone") or data.get("customer_phone") or meta.get("phone") or "")[:44],
        amount_bdt=amt_bdt,
        amount_usd=amt_usd,
        currency=currency,
        metadata_json=json.dumps(meta),
        webhook_url=str(data.get("webhook_url") or brand.webhook_url or "")[:380],
        redirect_url=str(data.get("redirect_url") or brand.success_url or "")[:380],
        cancel_url=str(data.get("cancel_url") or brand.cancel_url or "")[:380],
        expires_at=timezone.now() + timedelta(hours=6),
    )

    req_host = request.build_absolute_uri("/").rstrip("/")
    base_url = req_host if ("localhost" not in req_host and "127.0.0.1" not in req_host) else (cfg.public_domain or req_host).rstrip("/")
    # Keep relative/local test hosts working seamlessly when testing locally
    if request.get_host() in ("testserver", "127.0.0.1:8000", "localhost:8095", "127.0.0.1:8095"):
        base_url = req_host
    pay_url = f"{base_url}/pay/{inv.invoice_id}/"

    return JsonResponse(
        {
            "ok": True,
            "status": True,
            "sandbox": is_sandbox,
            "message": "Sandbox invoice created" if is_sandbox else "Invoice created",
            "invoice_id": inv.invoice_id,
            "amount_bdt": str(inv.amount_bdt),
            "amount_usd": str(inv.amount_usd),
            "payment_url": pay_url,
        },
        status=201,
    )


@csrf_exempt
def api_verify_invoice(request):
    if request.method != "POST":
        return JsonResponse({"ok": False, "status": "ERROR", "message": "POST required"}, status=405)

    api_key = _extract_api_key(request)
    brand = (
        Brand.objects.select_related("merchant").filter(api_key=api_key).first()
        or Brand.objects.select_related("merchant").filter(test_api_key=api_key).first()
    )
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
            "sandbox": inv.is_sandbox,
            "status": "COMPLETED" if is_paid else inv.status,
            "payment_status": inv.status,
            "invoice_id": inv.invoice_id,
            "order_id": inv.order_id,
            "full_name": inv.customer_name,
            "email": inv.customer_email,
            "phone": inv.customer_phone,
            "amount": str(inv.amount_bdt if inv.currency == "BDT" else inv.amount_usd),
            "charged_amount": str(inv.amount_bdt),
            "amount_bdt": str(inv.amount_bdt),
            "amount_usd": str(inv.amount_usd),
            "payment_method": inv.selected_method_code,
            "transaction_id": inv.submitted_proof,
            "sender_number": inv.payer_info,
            "balance_delta_status": inv.balance_delta_status,
            "metadata": meta,
        }
    )


@csrf_exempt
def api_live_chat(request):
    """
    Upgraded Live Chat Widget Endpoint (/api/chat):
    Supports persistent #SUP-XXXXX Ticket IDs, Sent/Delivered/Seen status, Quick Replies,
    and Image/PDF File Uploads (JPG, PNG, WebP, PDF up to 5MB via multipart/form-data).
    """
    cfg = ensure_seeded()
    if not cfg.live_chat_enabled:
        return JsonResponse({"ok": False, "messages": []})

    tok = request.session.get("support_chat_token")
    if not tok:
        tok = secrets.token_hex(16)
        request.session["support_chat_token"] = tok

    m_id = request.session.get("merchant_id")
    merchant = Merchant.objects.filter(id=m_id).first() if m_id else None
    label = f"{merchant.business_name} ({merchant.email})" if merchant else f"Guest-{tok[:6].upper()}"

    thread, _ = SupportThread.objects.get_or_create(
        session_token=tok,
        defaults={
            "merchant": merchant,
            "visitor_label": label,
            "visitor_email": merchant.email if merchant else "",
        },
    )
    if merchant and not thread.merchant_id:
        thread.merchant = merchant
        thread.visitor_label = label
        thread.visitor_email = merchant.email
        thread.save(update_fields=["merchant", "visitor_label", "visitor_email"])

    if request.method == "POST":
        uploaded = request.FILES.get("attachment")
        if request.content_type and "multipart/form-data" in request.content_type:
            body = (request.POST.get("body") or "").strip()[:1000]
            visitor_email = (request.POST.get("visitor_email") or "").strip()[:130]
        else:
            data = _json_body(request)
            body = (data.get("body") or "").strip()[:1000]
            visitor_email = (data.get("visitor_email") or "").strip()[:130]

        if visitor_email and "@" in visitor_email and not thread.visitor_email:
            thread.visitor_email = visitor_email
            thread.save(update_fields=["visitor_email"])

        att_path, att_name, att_kind = "", "", ""
        if uploaded:
            ok, res, kind = save_safe_upload(
                uploaded,
                subdir="chat",
                allowed_exts=(".jpg", ".jpeg", ".png", ".webp", ".pdf"),
                max_bytes=5 * 1024 * 1024,
            )
            if not ok:
                return JsonResponse({"ok": False, "error": res}, status=400)
            att_path = res
            att_name = (uploaded.name or "attachment")[:150]
            att_kind = kind

        if body or att_path:
            SupportMessage.objects.create(
                thread=thread,
                sender_role="visitor",
                sender_name=merchant.business_name if merchant else "Visitor",
                body=body,
                attachment_path=att_path,
                attachment_name=att_name,
                attachment_type=att_kind,
            )
            thread.unread_for_admin = True
            if thread.status == SupportThread.STATUS_RESOLVED:
                thread.status = SupportThread.STATUS_OPEN
            thread.save(update_fields=["unread_for_admin", "status", "updated_at"])

            if cfg.telegram_bot_token and cfg.telegram_chat_id:
                att_note = f"\n📎 Attachment: {att_name}" if att_name else ""
                send_telegram_notification(
                    cfg.telegram_bot_token,
                    cfg.telegram_chat_id,
                    f"💬 <b>Live Support [#{thread.ticket_id}]</b>\nFrom: {thread.visitor_label}\n{body}{att_note}",
                )

    # Mark admin replies as Seen when visitor polls
    now = timezone.now()
    thread.messages.filter(sender_role="admin", is_seen=False).update(is_seen=True, seen_at=now)
    if thread.unread_for_visitor:
        thread.unread_for_visitor = False
        thread.save(update_fields=["unread_for_visitor"])

    msgs = [
        {
            "id": msg.id,
            "role": msg.sender_role,
            "sender_name": msg.sender_name or ("Support Desk" if msg.sender_role == "admin" else "You"),
            "body": msg.body,
            "attachment_url": msg.attachment_url(),
            "attachment_name": msg.attachment_name,
            "attachment_type": msg.attachment_type,
            "seen": msg.is_seen,
            "time": timezone.localtime(msg.created_at).strftime("%I:%M %p"),
        }
        for msg in thread.messages.all()[:80]
    ]
    return JsonResponse(
        {
            "ok": True,
            "ticket_id": thread.ticket_id,
            "status": thread.status,
            "visitor_email": thread.visitor_email,
            "messages": msgs,
        }
    )
