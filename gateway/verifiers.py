"""
AltaslabPay v4 — BD MFS/Bank SMS Parser, On-Chain USDT RPC Verifier & Signed Webhook Dispatcher
"""
import hashlib
import hmac
import json
import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional, Tuple

import requests
from django.utils import timezone

from .models import AuditLog, IncomingSmsLog, Invoice, Merchant, PaymentMethodCatalog, PlatformConfig

ERC20_TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
BSC_USDT_CONTRACT = "0x55d398326f99059ff775485246999027b3197955"
POLYGON_USDT_CONTRACT = "0xc2132d05d31c914a87c6611c10748aeb04b58e8f"
TRON_USDT_CONTRACT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"

OTP_BLOCK_RE = re.compile(r"\b(otp|verification code|pin code|one[- ]time|secret code|never share)\b", re.I)

AMOUNT_PATTERNS = [
    re.compile(r"(?:received|cash[- ]?in|amount|tk|bdt|টাকা)\s*[:.]?\s*(?:tk\.?|bdt)?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.I),
    re.compile(r"(?:tk\.?|bdt)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.I),
]

TRX_PATTERNS = [
    re.compile(r"(?:trxid|txnid|trx\s*id|txn\s*id|trans(?:action)?\s*id|ref(?:erence)?)\s*[:.#-]?\s*([A-Z0-9]{6,28})", re.I),
]


def is_otp_or_personal_sms(message: str) -> bool:
    if not message:
        return True
    return bool(OTP_BLOCK_RE.search(message))


def parse_bd_payment_sms(sender: str, message: str) -> Tuple[str, Decimal, str]:
    """
    Extracts (detected_method_code, parsed_amount_bdt, parsed_trx_id).
    Supports custom regex rules configured dynamically in PaymentMethodCatalog as well as standard BD MFS formats.
    """
    s_up = (sender or "").strip().upper()
    msg = (message or "").strip()

    if is_otp_or_personal_sms(msg):
        return ("", Decimal("0.00"), "")

    # 1. Check dynamic catalog custom regex or sender mapping
    detected_code = ""
    for m in PaymentMethodCatalog.objects.filter(is_active=True, is_crypto=False):
        if m.custom_sms_regex:
            try:
                rx = re.search(m.custom_sms_regex, msg, re.I)
                if rx:
                    gd = rx.groupdict()
                    amt_raw = (gd.get("amount") or "0").replace(",", "")
                    trx_raw = (gd.get("trx") or "").strip().upper()
                    if amt_raw and trx_raw:
                        return (m.code, Decimal(amt_raw), trx_raw)
            except Exception:
                pass
        if not detected_code and m.sms_senders:
            tokens = [t.strip().upper() for t in m.sms_senders.split(",") if t.strip()]
            if any(tok in s_up or tok in msg.upper() for tok in tokens):
                detected_code = m.code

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

    amount = Decimal("0.00")
    for pat in AMOUNT_PATTERNS:
        m_amt = pat.search(msg)
        if m_amt:
            try:
                amount = Decimal(m_amt.group(1).replace(",", ""))
                if amount > 0:
                    break
            except InvalidOperation:
                continue

    trx_id = ""
    for pat in TRX_PATTERNS:
        m_trx = pat.search(msg)
        if m_trx:
            trx_id = m_trx.group(1).strip().upper()
            break

    return (detected_code, amount, trx_id)


def verify_onchain_usdt(method_code: str, tx_hash: str, expected_wallet: str, expected_usd: Decimal) -> Tuple[bool, str]:
    """
    100% App-Free On-Chain Verification for USDT BEP20, USDT Polygon, and USDT TRC20.
    Checks confirmation, official USDT token contract, exact recipient address, USD amount, and duplicate TxHash.
    """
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

            # Convert Base58 T-address check or hex suffix match via TronGrid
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


def activate_plan_for_merchant(merchant: Merchant, plan, via_note: str = "") -> None:
    now = timezone.now()
    base_time = merchant.plan_expires_at if (merchant.plan_expires_at and merchant.plan_expires_at > now and not plan.is_trial) else now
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
        detail=via_note or f"Valid until {merchant.plan_expires_at:%Y-%m-%d %H:%M}",
    )


def dispatch_invoice_webhook(invoice: Invoice) -> Tuple[bool, int, str]:
    """
    Sends HMAC-SHA256 signed webhook (plus UddoktaPay-compatible fields) to merchant webhook_url.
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

    payload = {
        "status": "COMPLETED",
        "payment_status": "PAID",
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
        "metadata": meta,
        "paid_at": invoice.paid_at.isoformat() if invoice.paid_at else timezone.now().isoformat(),
    }
    raw_body = json.dumps(payload, separators=(",", ":"))
    secret = invoice.brand.webhook_secret if invoice.brand else "altaspay"
    api_key = invoice.brand.api_key if invoice.brand else ""
    sig = hmac.new(secret.encode("utf-8"), raw_body.encode("utf-8"), hashlib.sha256).hexdigest()

    headers = {
        "Content-Type": "application/json",
        "X-AltasPay-Signature": sig,
        "RT-UDDOKTAPAY-API-KEY": api_key,
        "User-Agent": "AltaslabPay-Webhook/4.0",
    }

    invoice.webhook_attempts += 1
    try:
        r = requests.post(target_url, data=raw_body, headers=headers, timeout=8)
        ok = 200 <= r.status_code < 300
        invoice.webhook_delivered = ok
        invoice.webhook_http_code = r.status_code
        invoice.webhook_response = (r.text or "")[:300]
        invoice.save(update_fields=["webhook_attempts", "webhook_delivered", "webhook_http_code", "webhook_response"])
        return (ok, r.status_code, invoice.webhook_response)
    except Exception as exc:
        invoice.webhook_delivered = False
        invoice.webhook_http_code = 0
        invoice.webhook_response = str(exc)[:300]
        invoice.save(update_fields=["webhook_attempts", "webhook_delivered", "webhook_http_code", "webhook_response"])
        return (False, 0, invoice.webhook_response)


def mark_invoice_paid(invoice: Invoice, proof: str, method_code: str, note: str = "") -> None:
    invoice.status = Invoice.STATUS_PAID
    if proof:
        invoice.submitted_proof = proof.strip()
    if method_code:
        invoice.selected_method_code = method_code
    if note:
        invoice.verification_note = note
    invoice.paid_at = timezone.now()
    invoice.save()

    if not invoice.is_plan_upgrade:
        merchant = invoice.merchant
        merchant.tx_used_count += 1
        merchant.save(update_fields=["tx_used_count"])

        if merchant.telegram_bot_token and merchant.telegram_chat_id:
            send_telegram_notification(
                merchant.telegram_bot_token,
                merchant.telegram_chat_id,
                f"✅ <b>Payment Verified ({invoice.invoice_id})</b>\n"
                f"Amount: ৳{invoice.amount_bdt} (${invoice.amount_usd})\n"
                f"Method: {invoice.selected_method_code.upper()}\n"
                f"TrxID/Proof: <code>{invoice.submitted_proof}</code>",
            )

    cfg = PlatformConfig.objects.filter(singleton_id=1).first()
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
    Checks if an unclaimed SMS with matching TrxID and >= amount already exists in IncomingSmsLog.
    """
    proof = (invoice.submitted_proof or "").strip().upper()
    if not proof:
        return None

    qs = IncomingSmsLog.objects.filter(is_claimed=False, parsed_trx_id__iexact=proof)
    if invoice.is_plan_upgrade:
        qs = qs.filter(is_owner_vault=True)
    else:
        qs = qs.filter(merchant=invoice.merchant, is_owner_vault=False)

    for sms in qs:
        if sms.parsed_amount + Decimal("0.50") >= invoice.amount_bdt:
            sms.is_claimed = True
            sms.matched_invoice_id = invoice.invoice_id
            sms.save(update_fields=["is_claimed", "matched_invoice_id"])
            mark_invoice_paid(
                invoice,
                proof=sms.parsed_trx_id,
                method_code=invoice.selected_method_code or sms.detected_method,
                note="Auto-verified via Android SMS Bridge",
            )
            return sms
    return None


def try_match_incoming_sms_to_waiting_invoice(sms: IncomingSmsLog) -> Optional[Invoice]:
    """
    Reverse direction: Customer submitted TrxID a few seconds BEFORE carrier delivered the SMS.
    """
    if not sms.parsed_trx_id or sms.is_claimed:
        return None

    qs = Invoice.objects.filter(
        status__in=[Invoice.STATUS_PENDING, Invoice.STATUS_REVIEW],
        submitted_proof__iexact=sms.parsed_trx_id,
        is_plan_upgrade=sms.is_owner_vault,
    )
    if not sms.is_owner_vault and sms.merchant_id:
        qs = qs.filter(merchant_id=sms.merchant_id)

    for inv in qs:
        if sms.parsed_amount + Decimal("0.50") >= inv.amount_bdt:
            sms.is_claimed = True
            sms.matched_invoice_id = inv.invoice_id
            sms.save(update_fields=["is_claimed", "matched_invoice_id"])
            mark_invoice_paid(
                inv,
                proof=sms.parsed_trx_id,
                method_code=inv.selected_method_code or sms.detected_method,
                note="Auto-verified on delayed SMS arrival",
            )
            return inv
    return None
