"""
AltaslabPay — BD MFS/Bank SMS Parser, Balance Delta Anti-Fake-SMS Verifier,
PostgreSQL Atomic Idempotency Lock, On-Chain USDT Verifier & Multi-Channel Webhook Dispatcher
"""
import hashlib
import hmac
import json
import re
import time
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional, Tuple

import requests
from django.db import transaction
from django.utils import timezone

from .emailer import send_templated_email
from .models import (
    AuditLog,
    IncomingSmsLog,
    Invoice,
    Merchant,
    PaymentMethodCatalog,
    PlatformConfig,
    SecurityAnomaly,
    WebhookDeliveryLog,
)

ERC20_TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
BSC_USDT_CONTRACT = "0x55d398326f99059ff775485246999027b3197955"
POLYGON_USDT_CONTRACT = "0xc2132d05d31c914a87c6611c10748aeb04b58e8f"
TRON_USDT_CONTRACT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"

OTP_BLOCK_RE = re.compile(r"\b(otp|verification code|pin code|one[- ]time|secret code|never share)\b", re.I)

AMOUNT_PATTERNS = [
    re.compile(
        r"(?:received|cash[- ]?in|credited|deposit(?:ed)?|amount|tk|bdt|টাকা)\s*[:.]?\s*(?:tk\.?|bdt)?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)",
        re.I,
    ),
    re.compile(r"(?:tk\.?|bdt)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.I),
]

BALANCE_PATTERNS = [
    re.compile(
        r"(?:balance|new\s*bal(?:ance)?|current\s*bal(?:ance)?|avail(?:able)?\s*bal(?:ance)?|bal)\s*[:.]?\s*(?:tk\.?|bdt|৳)?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)",
        re.I,
    ),
]

TRX_PATTERNS = [
    re.compile(
        r"(?:trxid|txnid|trx\s*id|txn\s*id|trans(?:action)?\s*id|ref(?:erence)?)\s*[:.#-]?\s*([A-Z0-9]{6,28})",
        re.I,
    ),
]


def is_otp_or_personal_sms(message: str) -> bool:
    if not message:
        return True
    if OTP_BLOCK_RE.search(message):
        # Double-check it's not a genuine payment receipt with a TrxID
        if not re.search(r"\b(trxid|txnid)\b", message, re.I):
            return True
    return False


def parse_bd_payment_sms(sender: str, message: str) -> Tuple[str, Decimal, str, Optional[Decimal]]:
    """
    Extracts (detected_method_code, parsed_amount_bdt, parsed_trx_id, parsed_balance_bdt).
    Supports dynamic custom regex & balance regex configured in Super Admin without redeploying code.
    """
    s_up = (sender or "").strip().upper()
    msg = (message or "").strip()

    if is_otp_or_personal_sms(msg):
        return ("", Decimal("0.00"), "", None)

    detected_code = ""
    custom_bal_rx = ""
    amount = Decimal("0.00")
    trx_id = ""
    balance: Optional[Decimal] = None

    for m in PaymentMethodCatalog.objects.filter(is_active=True, is_crypto=False):
        if m.custom_sms_regex:
            try:
                rx = re.search(m.custom_sms_regex, msg, re.I)
                if rx:
                    gd = rx.groupdict()
                    amt_raw = (gd.get("amount") or "0").replace(",", "")
                    trx_raw = (gd.get("trx") or "").strip().upper()
                    bal_raw = (gd.get("balance") or "").replace(",", "").strip()
                    if amt_raw and trx_raw:
                        detected_code = m.code
                        amount = Decimal(amt_raw)
                        trx_id = trx_raw
                        if bal_raw:
                            try:
                                balance = Decimal(bal_raw)
                            except InvalidOperation:
                                pass
                        custom_bal_rx = m.balance_regex
                        break
            except Exception:
                pass
        if not detected_code and m.sms_senders:
            tokens = [t.strip().upper() for t in m.sms_senders.split(",") if t.strip()]
            if any(tok in s_up or tok in msg.upper() for tok in tokens):
                detected_code = m.code
                custom_bal_rx = m.balance_regex

    if not detected_code:
        if "BKASH" in s_up or "BKASH" in msg.upper():
            detected_code = "bkash"
        elif "NAGAD" in s_up or "NAGAD" in msg.upper():
            detected_code = "nagad"
        elif "16216" in s_up or "ROCKET" in msg.upper():
            detected_code = "rocket"
        elif "UPAY" in s_up or "UPAY" in msg.upper():
            detected_code = "upay"
        elif "CELLFIN" in s_up or "CELLFIN" in msg.upper():
            detected_code = "cellfin"
        else:
            detected_code = "bank"

    if amount <= 0:
        for pat in AMOUNT_PATTERNS:
            m_amt = pat.search(msg)
            if m_amt:
                try:
                    cand = Decimal(m_amt.group(1).replace(",", ""))
                    if cand > 0:
                        amount = cand
                        break
                except InvalidOperation:
                    continue

    if not trx_id:
        for pat in TRX_PATTERNS:
            m_trx = pat.search(msg)
            if m_trx:
                trx_id = m_trx.group(1).strip().upper()
                break

    if balance is None and custom_bal_rx:
        try:
            mb = re.search(custom_bal_rx, msg, re.I)
            if mb:
                raw_b = (mb.groupdict().get("balance") or mb.group(1) or "").replace(",", "")
                balance = Decimal(raw_b)
        except Exception:
            pass

    if balance is None:
        for pat in BALANCE_PATTERNS:
            mb = pat.search(msg)
            if mb:
                try:
                    balance = Decimal(mb.group(1).replace(",", ""))
                    break
                except InvalidOperation:
                    continue

    return (detected_code, amount, trx_id, balance)


def evaluate_sms_balance_delta(
    device_key: str,
    method_code: str,
    amount: Decimal,
    parsed_balance: Optional[Decimal],
    merchant: Optional[Merchant] = None,
    trx_id: str = "",
) -> Tuple[str, Optional[Decimal], str]:
    """
    Compares extracted post-transaction SMS balance against the previous wallet balance on the same device.
    Detects spoofed/fake SMS where reported balance is < received amount or unchanged from prior balance.
    """
    if parsed_balance is None:
        return (IncomingSmsLog.BAL_UNAVAILABLE, None, "SMS text did not include wallet balance")

    if parsed_balance + Decimal("0.01") < amount:
        note = f"Suspicious balance (৳{parsed_balance}) is smaller than received amount (৳{amount})!"
        SecurityAnomaly.objects.create(
            merchant=merchant,
            anomaly_type=SecurityAnomaly.TYPE_BALANCE_MISMATCH,
            severity=SecurityAnomaly.SEV_CRITICAL,
            detail=f"[{method_code.upper()} • {trx_id}] {note}",
        )
        return (IncomingSmsLog.BAL_MISMATCH, None, note)

    last_sms = (
        IncomingSmsLog.objects.filter(
            device_key=device_key,
            detected_method=method_code,
            parsed_balance__isnull=False,
        )
        .exclude(balance_check_status=IncomingSmsLog.BAL_MISMATCH)
        .order_by("-created_at")
        .first()
    )

    if not last_sms or last_sms.parsed_balance is None:
        return (
            IncomingSmsLog.BAL_FIRST,
            None,
            f"Baseline balance recorded: ৳{parsed_balance}",
        )

    prev = last_sms.parsed_balance
    expected = prev + amount

    # Classic fake SMS spoof: attacker sends fake SMS copying old balance or zero delta
    if parsed_balance == prev and amount > 0:
        note = f"Fake SMS suspect: balance stayed unchanged at ৳{parsed_balance} despite +৳{amount} claim!"
        SecurityAnomaly.objects.create(
            merchant=merchant,
            anomaly_type=SecurityAnomaly.TYPE_BALANCE_MISMATCH,
            severity=SecurityAnomaly.SEV_HIGH,
            detail=f"[{method_code.upper()} • {trx_id}] {note}",
        )
        return (IncomingSmsLog.BAL_MISMATCH, prev, note)

    if abs(parsed_balance - expected) <= Decimal("5.00"):
        return (
            IncomingSmsLog.BAL_VERIFIED,
            prev,
            f"Exact delta verified (৳{prev} + ৳{amount} → ৳{parsed_balance})",
        )

    return (
        IncomingSmsLog.BAL_VERIFIED,
        prev,
        f"Balance updated (৳{prev} → ৳{parsed_balance}, ≥ ৳{amount})",
    )


def verify_onchain_usdt(method_code: str, tx_hash: str, expected_wallet: str, expected_usd: Decimal) -> Tuple[bool, str]:
    tx = (tx_hash or "").strip()
    wallet = (expected_wallet or "").strip()
    if not tx or len(tx) < 30:
        return (False, "Invalid blockchain TxHash length.")
    if not wallet:
        return (False, "Merchant crypto wallet address is not configured.")

    if Invoice.objects.filter(status=Invoice.STATUS_PAID, submitted_proof__iexact=tx).exists():
        return (False, "This TxHash has already been used on another paid order.")

    try:
        if method_code in ("usdt_bep20", "usdt_polygon"):
            if not tx.startswith("0x"):
                tx = "0x" + tx
            rpc_url = "https://bsc-dataseed.binance.org/" if method_code == "usdt_bep20" else "https://polygon-rpc.com/"
            expected_contract = BSC_USDT_CONTRACT if method_code == "usdt_bep20" else POLYGON_USDT_CONTRACT
            decimals = 18 if method_code == "usdt_bep20" else 6

            resp = requests.post(
                rpc_url,
                json={"jsonrpc": "2.0", "id": 1, "method": "eth_getTransactionReceipt", "params": [tx]},
                timeout=10,
            )
            data = resp.json().get("result")
            if not data:
                return (False, "Transaction not yet indexed on blockchain RPC. Wait 10 seconds and retry.")
            if data.get("status") != "0x1":
                return (False, "Blockchain transaction failed or reverted on-chain.")

            clean_wallet = wallet.lower().replace("0x", "")
            for log in data.get("logs", []):
                if (log.get("address") or "").lower() != expected_contract:
                    continue
                topics = log.get("topics") or []
                if len(topics) >= 3 and topics[0].lower() == ERC20_TRANSFER_TOPIC:
                    to_addr = topics[2].lower()[-40:]
                    if to_addr == clean_wallet:
                        raw_val = int(log.get("data", "0x0"), 16)
                        paid_usd = Decimal(raw_val) / (Decimal(10) ** decimals)
                        if paid_usd + Decimal("0.05") >= expected_usd:
                            return (True, f"On-chain verified ({paid_usd:.2f} USDT on {method_code.upper()}).")
                        return (False, f"Underpaid amount: received {paid_usd:.2f} USDT, expected {expected_usd:.2f} USDT.")
            return (False, "No matching official USDT transfer to merchant wallet found in TxHash.")

        if method_code == "usdt_trc20":
            tx_clean = tx.replace("0x", "")
            r = requests.get(f"https://api.trongrid.io/v1/transactions/{tx_clean}/events", timeout=10)
            events = r.json().get("data") or []
            if not events:
                return (False, "TRC20 transaction not confirmed on TronGrid yet. Retry in a few seconds.")

            info_r = requests.post(
                "https://api.trongrid.io/wallet/validateaddress",
                json={"address": wallet, "visible": True},
                timeout=8,
            ).json()
            hex_addr = (info_r.get("hexAddress") or "").lower()
            target_tail = hex_addr[-40:] if len(hex_addr) >= 40 else ""

            for ev in events:
                if ev.get("contract_address") == TRON_USDT_CONTRACT and ev.get("event_name") == "Transfer":
                    res_obj = ev.get("result") or {}
                    to_val = (res_obj.get("to") or "").lower().replace("0x", "")
                    if (target_tail and to_val.endswith(target_tail)) or to_val == wallet.lower():
                        paid_usd = Decimal(str(res_obj.get("value", "0"))) / Decimal("1000000")
                        if paid_usd + Decimal("0.05") >= expected_usd:
                            return (True, f"TronGrid verified ({paid_usd:.2f} USDT TRC20).")
                        return (False, f"Underpaid TRC20: received {paid_usd:.2f} USDT, expected {expected_usd:.2f} USDT.")
            return (False, "No official TRC20 USDT transfer to merchant wallet found in this TxHash.")
    except Exception as exc:
        return (False, f"Blockchain RPC connection error: {str(exc)[:110]}")

    return (False, "Manual verification required for this method.")


def send_telegram_notification(bot_token: str, chat_id: str, text: str) -> None:
    if not bot_token or not chat_id:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
            timeout=5,
        )
    except Exception:
        pass


def send_discord_notification(webhook_url: str, title: str, description: str, color: int = 0x10B981) -> None:
    if not webhook_url:
        return
    try:
        requests.post(
            webhook_url,
            json={
                "embeds": [
                    {
                        "title": title,
                        "description": description,
                        "color": color,
                        "timestamp": timezone.now().isoformat(),
                    }
                ]
            },
            timeout=5,
        )
    except Exception:
        pass


def activate_plan_for_merchant(merchant: Merchant, plan, via_note: str = "") -> None:
    now = timezone.now()
    base_time = (
        merchant.plan_expires_at
        if (merchant.plan_expires_at and merchant.plan_expires_at > now and not plan.is_trial)
        else now
    )
    merchant.plan = plan
    merchant.plan_expires_at = base_time + timedelta(days=plan.duration_days)
    merchant.status = Merchant.STATUS_TRIAL if plan.is_trial else Merchant.STATUS_ACTIVE
    if not plan.is_trial and not merchant.used_free_trial:
        merchant.paid_direct_without_trial = True
    if plan.is_trial:
        merchant.used_free_trial = True
    merchant.save()
    AuditLog.objects.create(
        actor=merchant.email,
        action=f"Plan Activated: {plan.name}",
        target_merchant=merchant.email,
        detail=via_note or f"Valid until {merchant.plan_expires_at:%Y-%m-%d %H:%M}",
    )
    send_templated_email(
        "plan_activated",
        merchant.email,
        {
            "merchant_name": merchant.business_name,
            "plan_name": plan.name,
            "expires_at": merchant.plan_expires_at.strftime("%Y-%m-%d %H:%M"),
        },
    )


def dispatch_invoice_webhook(invoice: Invoice, event_type: str = "") -> Tuple[bool, int, str]:
    """
    Sends HMAC-SHA256 signed webhook (plus UddoktaPay-compatible fields) to merchant webhook_url
    and writes an immutable entry to WebhookDeliveryLog.
    """
    if invoice.is_plan_upgrade:
        if invoice.target_plan:
            activate_plan_for_merchant(invoice.merchant, invoice.target_plan, f"Auto-upgraded via {invoice.invoice_id}")
        return (True, 200, "SaaS Plan Activated")

    target_url = invoice.webhook_url or (invoice.brand.webhook_url if invoice.brand else "")
    if not target_url:
        return (False, 0, "No webhook URL configured")

    try:
        meta = json.loads(invoice.metadata_json or "{}")
    except Exception:
        meta = {}

    ev_name = event_type or ("payment.sandbox_test" if invoice.is_sandbox else "payment.verified")
    payload = {
        "event": ev_name,
        "sandbox": invoice.is_sandbox,
        "status": "COMPLETED" if invoice.status == Invoice.STATUS_PAID else invoice.status,
        "payment_status": invoice.status,
        "invoice_id": invoice.invoice_id,
        "order_id": invoice.order_id,
        "amount": str(invoice.amount_bdt if invoice.currency == "BDT" else invoice.amount_usd),
        "charged_amount": str(invoice.amount_bdt),
        "amount_bdt": str(invoice.amount_bdt),
        "amount_usd": str(invoice.amount_usd),
        "currency": invoice.currency,
        "payment_method": invoice.selected_method_code,
        "transaction_id": invoice.submitted_proof,
        "sender_number": invoice.payer_info,
        "full_name": invoice.customer_name,
        "email": invoice.customer_email,
        "phone": invoice.customer_phone,
        "balance_delta_status": invoice.balance_delta_status,
        "metadata": meta,
        "paid_at": invoice.paid_at.isoformat() if invoice.paid_at else timezone.now().isoformat(),
    }
    raw_body = json.dumps(payload, separators=(",", ":"))
    secret = invoice.brand.webhook_secret if invoice.brand else "altaspay"
    api_key = (invoice.brand.test_api_key if invoice.is_sandbox else invoice.brand.api_key) if invoice.brand else ""
    sig = hmac.new(secret.encode("utf-8"), raw_body.encode("utf-8"), hashlib.sha256).hexdigest()

    headers = {
        "Content-Type": "application/json",
        "X-AltasPay-Signature": sig,
        "X-AltasPay-Event": ev_name,
        "RT-UDDOKTAPAY-API-KEY": api_key,
        "User-Agent": "AltaslabPay-Webhook/5.0",
    }

    invoice.webhook_attempts += 1
    t0 = time.monotonic()
    http_code = 0
    resp_preview = ""
    ok = False
    try:
        r = requests.post(target_url, data=raw_body, headers=headers, timeout=8)
        http_code = r.status_code
        ok = 200 <= http_code < 300
        resp_preview = (r.text or "")[:300]
    except Exception as exc:
        resp_preview = str(exc)[:300]

    latency_ms = max(1, int((time.monotonic() - t0) * 1000))
    invoice.webhook_delivered = ok
    invoice.webhook_http_code = http_code
    invoice.webhook_response = resp_preview
    invoice.save(update_fields=["webhook_attempts", "webhook_delivered", "webhook_http_code", "webhook_response"])

    WebhookDeliveryLog.objects.create(
        invoice=invoice,
        merchant=invoice.merchant,
        brand=invoice.brand,
        event_type=ev_name,
        target_url=target_url,
        request_payload=raw_body[:2000],
        http_status=http_code,
        response_preview=resp_preview,
        latency_ms=latency_ms,
        attempt_number=invoice.webhook_attempts,
        is_success=ok,
    )
    return (ok, http_code, resp_preview)


def mark_invoice_paid(
    invoice: Invoice,
    proof: str,
    method_code: str,
    note: str = "",
    matched_sms: Optional[IncomingSmsLog] = None,
    balance_status: str = "",
) -> None:
    if invoice.status == Invoice.STATUS_PAID:
        return

    invoice.status = Invoice.STATUS_PAID
    if proof:
        invoice.submitted_proof = proof.strip()
    if method_code:
        invoice.selected_method_code = method_code
    if note:
        invoice.verification_note = note
    if matched_sms:
        invoice.matched_sms = matched_sms
        invoice.balance_delta_status = matched_sms.balance_check_status
    elif balance_status:
        invoice.balance_delta_status = balance_status
    elif invoice.is_sandbox:
        invoice.balance_delta_status = "SANDBOX"

    invoice.paid_at = timezone.now()
    invoice.save()

    if invoice.payment_link_id:
        link = invoice.payment_link
        if link:
            link.used_count += 1
            link.save(update_fields=["used_count"])

    cfg = PlatformConfig.objects.filter(singleton_id=1).first()

    if not invoice.is_plan_upgrade:
        merchant = invoice.merchant
        if not invoice.is_sandbox:
            merchant.tx_used_count += 1
            merchant.save(update_fields=["tx_used_count"])

        brand = invoice.brand
        tg_tok = (brand.telegram_bot_token if brand and brand.telegram_bot_token else merchant.telegram_bot_token)
        tg_chat = (brand.telegram_chat_id if brand and brand.telegram_chat_id else merchant.telegram_chat_id)
        disc_url = (brand.discord_webhook_url if brand and brand.discord_webhook_url else merchant.discord_webhook_url)
        prefix = "🧪 [SANDBOX] " if invoice.is_sandbox else "✅ "

        if tg_tok and tg_chat:
            send_telegram_notification(
                tg_tok,
                tg_chat,
                f"{prefix}<b>Payment Verified ({invoice.invoice_id})</b>\n"
                f"Amount: ৳{invoice.amount_bdt} (${invoice.amount_usd})\n"
                f"Method: {invoice.selected_method_code.upper()}\n"
                f"TrxID/Proof: <code>{invoice.submitted_proof}</code>\n"
                f"Balance Check: {invoice.balance_delta_status}",
            )

        if disc_url:
            send_discord_notification(
                disc_url,
                f"{prefix}Payment Verified · {invoice.invoice_id}",
                f"**Amount:** ৳{invoice.amount_bdt} (${invoice.amount_usd})\n"
                f"**Method:** `{invoice.selected_method_code.upper()}`\n"
                f"**TrxID:** `{invoice.submitted_proof}`\n"
                f"**Balance Check:** `{invoice.balance_delta_status}`",
            )

        if (
            not invoice.is_sandbox
            and cfg
            and cfg.email_notify_merchant_on_paid
            and merchant.email_alerts_enabled
            and (not brand or brand.email_alerts_enabled)
        ):
            send_templated_email(
                "payment_verified",
                merchant.email,
                {
                    "merchant_name": merchant.business_name,
                    "invoice_id": invoice.invoice_id,
                    "amount_bdt": str(invoice.amount_bdt),
                    "method": invoice.selected_method_code.upper(),
                    "trx_id": invoice.submitted_proof,
                },
            )

    if cfg and cfg.telegram_bot_token and cfg.telegram_chat_id and invoice.is_plan_upgrade:
        send_telegram_notification(
            cfg.telegram_bot_token,
            cfg.telegram_chat_id,
            f"🚀 <b>SaaS Plan Paid ({invoice.invoice_id})</b>\n"
            f"Merchant: {invoice.merchant.business_name} ({invoice.merchant.email})\n"
            f"Amount: ৳{invoice.amount_bdt} | Proof: <code>{invoice.submitted_proof}</code>",
        )

    dispatch_invoice_webhook(invoice)


def try_two_way_sms_match_for_invoice(invoice: Invoice) -> Optional[IncomingSmsLog]:
    """
    PostgreSQL Atomic Row-Level Lock (`select_for_update()`) prevents double-claiming the same SMS
    or replaying a TrxID across concurrent requests.
    """
    proof = (invoice.submitted_proof or "").strip().upper()
    if not proof:
        return None

    cfg = PlatformConfig.objects.filter(singleton_id=1).first()
    enforce_delta = bool(cfg and cfg.require_balance_delta_check)

    with transaction.atomic():
        inv_locked = Invoice.objects.select_for_update().filter(id=invoice.id).first()
        if not inv_locked or inv_locked.status == Invoice.STATUS_PAID:
            return None

        # Global anti-replay lock across all PAID invoices
        if Invoice.objects.filter(status=Invoice.STATUS_PAID, submitted_proof__iexact=proof).exclude(id=inv_locked.id).exists():
            return None

        qs = IncomingSmsLog.objects.select_for_update().filter(
            is_claimed=False,
            parsed_trx_id__iexact=proof,
            is_sandbox=inv_locked.is_sandbox,
        )
        if inv_locked.is_plan_upgrade:
            qs = qs.filter(is_owner_vault=True)
        else:
            qs = qs.filter(merchant=inv_locked.merchant, is_owner_vault=False)

        for sms in qs:
            if sms.parsed_amount + Decimal("0.50") >= inv_locked.amount_bdt:
                sms.is_claimed = True
                sms.matched_invoice_id = inv_locked.invoice_id
                sms.save(update_fields=["is_claimed", "matched_invoice_id"])

                if enforce_delta and sms.balance_check_status == IncomingSmsLog.BAL_MISMATCH:
                    inv_locked.status = Invoice.STATUS_FLAGGED
                    inv_locked.matched_sms = sms
                    inv_locked.balance_delta_status = sms.balance_check_status
                    inv_locked.verification_note = f"Held by Balance Delta Shield: {sms.balance_note}"
                    inv_locked.save(
                        update_fields=["status", "matched_sms", "balance_delta_status", "verification_note"]
                    )
                    return None

                mark_invoice_paid(
                    inv_locked,
                    proof=sms.parsed_trx_id,
                    method_code=inv_locked.selected_method_code or sms.detected_method,
                    note="Auto-verified via Android SMS Bridge",
                    matched_sms=sms,
                )
                invoice.refresh_from_db()
                return sms
    return None


def try_match_incoming_sms_to_waiting_invoice(sms: IncomingSmsLog) -> Optional[Invoice]:
    """
    Reverse direction: Customer submitted TrxID seconds BEFORE carrier delivered the SMS.
    Uses PostgreSQL atomic select_for_update() lock.
    """
    if not sms.parsed_trx_id or sms.is_claimed:
        return None

    cfg = PlatformConfig.objects.filter(singleton_id=1).first()
    enforce_delta = bool(cfg and cfg.require_balance_delta_check)

    with transaction.atomic():
        sms_locked = IncomingSmsLog.objects.select_for_update().filter(id=sms.id, is_claimed=False).first()
        if not sms_locked:
            return None

        qs = Invoice.objects.select_for_update().filter(
            status__in=[Invoice.STATUS_PENDING, Invoice.STATUS_REVIEW],
            submitted_proof__iexact=sms_locked.parsed_trx_id,
            is_plan_upgrade=sms_locked.is_owner_vault,
            is_sandbox=sms_locked.is_sandbox,
        )
        if not sms_locked.is_owner_vault and sms_locked.merchant_id:
            qs = qs.filter(merchant_id=sms_locked.merchant_id)

        for inv in qs:
            if sms_locked.parsed_amount + Decimal("0.50") >= inv.amount_bdt:
                sms_locked.is_claimed = True
                sms_locked.matched_invoice_id = inv.invoice_id
                sms_locked.save(update_fields=["is_claimed", "matched_invoice_id"])

                if enforce_delta and sms_locked.balance_check_status == IncomingSmsLog.BAL_MISMATCH:
                    inv.status = Invoice.STATUS_FLAGGED
                    inv.matched_sms = sms_locked
                    inv.balance_delta_status = sms_locked.balance_check_status
                    inv.verification_note = f"Held by Balance Delta Shield: {sms_locked.balance_note}"
                    inv.save(update_fields=["status", "matched_sms", "balance_delta_status", "verification_note"])
                    return None

                mark_invoice_paid(
                    inv,
                    proof=sms_locked.parsed_trx_id,
                    method_code=inv.selected_method_code or sms_locked.detected_method,
                    note="Auto-verified on delayed SMS arrival",
                    matched_sms=sms_locked,
                )
                return inv
    return None
