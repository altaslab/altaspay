#!/usr/bin/env python3
"""
AltaslabPay v3.0 — Enterprise Multi-Tenant Non-Custodial Payment Automation SaaS
================================================================================
Personally operated Non-Custodial SaaS Software Verification Bridge (Bangladesh).
Zero merchant funds ever enter or rest in AltaslabPay accounts.

Surfaces:
  - `/`                 -> Animated Public SaaS Landing Page (EN default + EN | বাংলা toggle)
  - `/pricing`, `/docs` -> Pricing Plans & REST / UddoktaPay-Compatible API Documentation
  - `/login`, `/register` -> Instant Self-Service Merchant Onboarding
  - `/dashboard`        -> 7-Module Merchant Control Panel (Overview, Brands & Wallets,
                           Android SMS Bridge, Transactions/CSV, API/Webhooks, Checkout UI,
                           Automated Plan Upgrade & 1-Click Instant Self-Delete)
  - `/pay/{invoice_id}` -> Hosted Customer Checkout (All BD MFS/Bank + Web3 Crypto Wallets)
  - `/success`, `/failed`, `/cancel` -> Payment Status Screens
  - 8 Legal Routes      -> `/terms`, `/privacy-policy`, `/disclaimer`, `/refund-policy`,
                           `/acceptable-use`, `/about`, `/contact`, `/data-deletion`
  - `/super-vault`      -> Unlinked Hidden Owner Super Admin Console (configurable via
                           `SUPER_ADMIN_PATH` env var; `/admin` returns 404 Not Found!)

Dependencies:
    pip install -U aiohttp aiosqlite python-dotenv
"""

import asyncio
import base64
import csv
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import aiohttp
from aiohttp import web
import aiosqlite

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ==============================================================================
# 1. CONFIGURATION & EMBEDDED OFFICIAL BRAND LOGO
# ==============================================================================

GATEWAY_HOST: str = os.getenv("GATEWAY_HOST", "0.0.0.0")
GATEWAY_PORT: int = int(os.getenv("GATEWAY_PORT", "8095"))
GATEWAY_DB: str = os.getenv("GATEWAY_DB", "altaslabpay_v3.db")
PUBLIC_BASE_URL: str = os.getenv("GATEWAY_PUBLIC_URL", "").strip().rstrip("/")

SUPER_ADMIN_PATH: str = "/" + os.getenv("SUPER_ADMIN_PATH", "/super-vault").strip().strip("/")
OWNER_USERNAME: str = os.getenv("GATEWAY_ADMIN_USER", "altaslab").strip() or "altaslab"
OWNER_PASSWORD: str = os.getenv("GATEWAY_ADMIN_PASS", "sobuj00").strip() or "sobuj00"
OWNER_SMS_BRIDGE_KEY: str = os.getenv("OWNER_SMS_BRIDGE_KEY", "ALP-OWNER-VAULT-KEY").strip()

SESSION_SECRET: bytes = hashlib.sha256(
    f"altaslabpay-v3-{OWNER_USERNAME}-{OWNER_PASSWORD}-{SUPER_ADMIN_PATH}".encode("utf-8")
).digest()
MERCHANT_COOKIE = "altaslabpay_m_sid"
VAULT_COOKIE = "altaslabpay_v_sid"

ERC20_TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
BSC_USDT_CONTRACT = "0x55d398326f99059ff775485246999027b3197955"      # 18 decimals
POLYGON_USDT_CONTRACT = "0xc2132d05d31c914a87c6611c10748aeb04b58e8f"  # 6 decimals
TRON_USDT_CONTRACT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"             # 6 decimals

LOGO_WEBP_B64 = "UklGRnQJAABXRUJQVlA4IGgJAAAwKwCdASqgAKAAPjEYi0QiIaERTATUIAMEoGgbSa392Nkv9B+Snty2x+s/dL8lM0+8T/SP8x9x3sAe2H7a/cE/RT+2f1X91P7T3c/MB/JP6h/yP8b2I/QA/pn+U6wD0AP2U9WX/YftN8Df7VfsL8Bf8u/sn/A/PXuAMv5y2SRb76/qPYt2y7wz+Q/5Pz0HySZnpOTJlQQyfxofSvsEfrN1RP2c9l/9XRjd5v7hiMei55oiHD3uZKEmzzfOyGYvrK193LSHvLOdpeeL/eMRsMtnemF1eWxANOkHLdIYBhAgkwddeB2h1y65I2k3SglJdhaqa37lApb4Xnzd/cXftC7I3WpETb4c96PhJcSkLrWlFKsux90As0psnrEoKZNqhsk2+/IEqhZSSWhiaXi0gunxsne1PZ/vXCs0eDw4C16L4jwyvcQOI/9T+XuNU7Jikk5YIoxT+QjOOSr+kNnX/8UL4gAA/v2Wf3+MTN5zv+yHKZfeOAukxD25i+1eM5p3Y9RW6/7mwMavX5KSB5Si/b3gf1vqR6rLivrfi0ohNBwLsfFqY0igLEZ0pWwg6pq0zvoL7XVJO8ur1+Q6nQ1dq5Sh1439OKRoeegF+NQYi4oddTZxP70iGDYmra45wDzExmZrvjm7dE8IdDkAABW4Lbir5ZIP5wy5DhQKGd+7NM16gt24VXXKIx/NW67yY8GU+FJmqYK1vMygbW0+Iu+X1P6AuPICqc1GpiBo0YBt9kU6TanIXgVFQT3FinKwYfRkJ+k0PLNtvf9ejm3vIcodW4HjJei7I1b30NzWW9KXZCFCwkigtb3yhjj+uAyJYYLzdbIMxgRoUPb9EuWlnDP/CpeA4jFDmtp87U4U6AB/bPDWy6X2bHdR9KHsayiPvff0t3vvhgqCAS3UKOOEAXdn9c/7KkUCyuIkv0tUYXBlnmWSm/h2fuoGt4HrzMhLpuM+0hSBhuuMVv3TN/RtJv6ZaDLQ+KzRjU6K088ThOz/QBpEdjH22H53/Y/JfUQOffPxfrRg7qIiTL+ikB/xeLDlki15o2SD/vRPZ31o11IcAzC1g8iyP6k0EICoPrPnm9cra9Xi/+ni0rWlGrcO3SWoVYdCDwTeqs/ucqyHQNuwy5d6szcTEES8bJ0Ti4zsro8OXizCYJprloPDKfzMDwyY7f76r/KsBru96gQ8uxce2qRcAHnEjNwwS2xV4rQdYHMoWdlcmLyUBiRd3c1lz8i/o27p2l42Hx9jCaoOC3v7HDrbiq18aWy3/TtDcj+3/DJQ9yeoq+9BGPYBWU6bL6i3YliKnkWUUC++eTp0n07KCg4u87M0vCki95oc768tQwxIfr1N5b/ILLqlqcNZNfjn305mYzc/omocifyMowgRT8izEQoHVm+RrQAu7X0RzXtJL6XYSRkj93BUnZlCpXoRn4mIw+8o+p3TLEx23+5ui7rTAAtmlvcXzhV6nI+KsxxiqJOAkMSF2CMUk5JkjX8p9XMU9CZhnM9SJq4J2lyTi24Q+Qxfjr370c301CgvNmOm9vOnewjKr+YLODka+SFNkuHgtEA8trh/1/BdM9XTPxNrfyGHtyTjjK/7WwP4Yf15bC0V3frb4J5L0v8q/Xeeu5xTzFfRTJvYPtPV9MfJKnqb3u9SmsmGAsK23uHLtaNgBl4lWie6nPTgu9fZW1M1DwhYJjCSmaV//PugH9yXQmH4tveNO1lNxZATHCEAh89W9hCdaQy7XJth95fyuh4vZ1KTAZ5QMFLx9MuKr/tXHwDhlzSoL4BfJVus+Wp9ThkTbqWrQZDu+9ITHxBa8/F+Q6wcrfY46tttfUOgLssNyNZL5lC9WNsQBcQPnWWRONudFdAd3cscP7OfOsb/KRlyLxk1qGfAn9pOZd3x/EpmvXMSPNj1Sw6OLVQq0+UdEB9t/rIUR+SmG+oGHfaHqk1/NNjPrzZpTcQSP81sf8Z2yET34jXrs2kgpsy+A1Wj9+yxigjHiNOiwlmmz/bj9qJHHLEFYqB7BOzCOC0rcoJ04lOgNtbjbicbpBxB1+0jJTLu8hE75w2NVf9X/bdxvGMAJM+ZfD2zNFRQykDcwaARLgci5Bgnl85uCh9ZMW6JI8qFf4DbFpuviDP8iEnCmXvpak5+NwBIueTnl/MBVFDZkGnBETSXrf9KrCbiXmXedmTq8SBohu/vRTF3sj2JGTPm/nE/A9jYo7p0hg3jqouyf5O4e2DvbVjN5Orqf8HAunFASkyL/w2B6qilBDNtD4kqCWWae0ZsZvnFjwUga9d701YysdX+7Tx9omob/HIytTkOX5DzfLBSyotwij63epDpj9hL4976HtOf/5QPvGd9D5F4hKBO4jpriENDLIvwgfp50zd0mf9G1d2F4XBI2w0YNojsvy7XRAH7YOLXTbJtrrkqmwCsWJs9ssr8RBSjh+fdy7zsncP/V+ibxPdKiE7qED93Id2JtaXgv6G5X8lU81jaHyrxje7QOzUGtxCf/7Xl2PyBW3b8zYyN9B/7omG0/vIJEYI2PZkIGaumpJR3E2Zvp1PRzRquyPjwR1i8xdW6DUhRj4uFPd+oPIGv/+hxJQrjYpS1FLG2v1DjNBGIbOKeOZSO1DzTE+rNE/j70hO3q6Dq5apFczMtZD9T2WxwvVLmNdxM9RD+u81rhQuQ4IasuVt4K2LHhZqNpVgz+CP+g2PHH5dXv9iSn+Z7gXjpNXFINzqu97vRB4jQxrFsEW1S4n4+MANYBIktqUj8WPv4kMNkJOcx2Xf2tbayu4fiQu9S4zeDUGi8BLIfMQBY9wFkgJTG40JNIj/0fci+ST3vrgN1wVVUJzOoD2a0gHniwp6xYlKxrFyM29eOLf2eeEti3oNgyB1I/NPC/nmMlUMdbFukRFyccs86tXLl6xYxJ+c8l3FwpYqVhB0V7tSHEshsBuMB8HflVZb/2sFt7PPuMUI3mlzh6QCxg4T+rvMCL1Wjj5XM59LM6mXw1TWCcbZ95bJPiKQQDZ9oa4XXQ+b6f8FUsfjAwP/9zOnjD+bnFsv1qkkUENim8cvxECLk89nttSKbQMmgF4zBZMjbOYO61e4cmh12fgH1JbOAaRAQrZFnuFDF3HjBzb11chrdq40AyEwvlj8h5zqp/+48V+2UOLBawxTkfH17vfhyMZgsELWFrgVWHWyfOKyXQZa47OKHdC1bDwf7Ul7AlfyYwAGSIy4gKy/Pj/aIAA=="
LOGO_BYTES = base64.b64decode(LOGO_WEBP_B64)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("altaslabpay")

UTC_FMT = "%Y-%m-%d %H:%M:%S UTC"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_str() -> str:
    return now_utc().strftime(UTC_FMT)


def future_str(days: int, base: Optional[datetime] = None) -> str:
    start = base or now_utc()
    return (start + timedelta(days=days)).strftime(UTC_FMT)


def parse_utc(s: str) -> datetime:
    try:
        return datetime.strptime(s, UTC_FMT).replace(tzinfo=timezone.utc)
    except Exception:
        return now_utc()


def days_left(expires_at: str) -> int:
    delta = (parse_utc(expires_at) - now_utc()).total_seconds()
    return max(0, int(round(delta / 86400.0)))


def hash_pw(password: str, salt: Optional[str] = None) -> tuple[str, str]:
    s = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), s.encode("utf-8"), 120_000)
    return dk.hex(), s


def sign_token(payload: dict[str, Any], ttl: int = 86400 * 7) -> str:
    data = dict(payload, exp=int(time.time()) + ttl)
    raw = base64.urlsafe_b64encode(json.dumps(data).encode("utf-8")).decode("ascii")
    sig = hmac.new(SESSION_SECRET, raw.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def verify_token(token: Optional[str]) -> Optional[dict[str, Any]]:
    if not token or "." not in token:
        return None
    raw, sig = token.rsplit(".", 1)
    expected = hmac.new(SESSION_SECRET, raw.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        return data
    except Exception:
        return None


def get_base_url(request: web.Request) -> str:
    if PUBLIC_BASE_URL:
        return PUBLIC_BASE_URL
    proto = request.headers.get("X-Forwarded-Proto", request.scheme)
    host = request.headers.get("X-Forwarded-Host", request.host)
    return f"{proto}://{host}"


# ==============================================================================
# 2. BANGLADESH MFS / BANK SMS PARSER & WEB3 ON-CHAIN RPC VERIFIER
# ==============================================================================

def parse_bd_payment_sms(sender: str, text: str) -> Optional[dict[str, Any]]:
    """
    Extracts (method, amount, trx_id, sender_phone) from official Bangladesh MFS
    and Bank incoming payment SMS notifications while ignoring Fee Tk & Balance Tk.
    """
    s_up = (sender or "").upper()
    body = (text or "").strip()
    if not body:
        return None

    # Detect payment rail
    method = "Custom"
    if "BKASH" in s_up or "BKASH" in body.upper():
        method = "bKash"
    elif "NAGAD" in s_up or "NAGAD" in body.upper():
        method = "Nagad"
    elif "16216" in s_up or "ROCKET" in body.upper():
        method = "Rocket"
    elif "UPAY" in s_up or "UPAY" in body.upper():
        method = "Upay"
    elif "CELLFIN" in s_up or "CELLFIN" in body.upper():
        method = "CellFin"
    elif any(k in s_up or k in body.upper() for k in ("BANK", "NPSB", "BEFTN", "IBBL", "DBBL", "CITY", "BRAC")):
        method = "Bank"

    # Extract Transaction ID (TrxID / TxnID / TxnId / Ref)
    trx_match = re.search(
        r"(?:TrxID|TxnID|TxnId|Trans\s*ID|Transaction\s*ID|Ref(?:erence)?)\s*[:#-]?\s*([A-Za-z0-9]{6,24})",
        body,
        re.IGNORECASE,
    )
    if not trx_match:
        return None
    trx_id = trx_match.group(1).upper()

    # Strip Fee and Balance clauses before extracting received amount
    cleaned = re.sub(r"(?:Fee|Charge|Balance|Bal|Avl\.?\s*Bal)\s*(?:Tk|BDT)?\s*[:.]?\s*[\d,]+\.?\d*", "", body, flags=re.IGNORECASE)
    amt_match = re.search(
        r"(?:received|Amount|credited|Tk|BDT)\s*[:.]?\s*(?:Tk|BDT)?\s*([\d,]+(?:\.\d{1,2})?)",
        cleaned,
        re.IGNORECASE,
    )
    if not amt_match:
        return None
    amount = float(amt_match.group(1).replace(",", ""))

    phone_match = re.search(r"(01[3-9]\d{8}|\d{11,12})", body)
    from_phone = phone_match.group(1) if phone_match else ""

    return {
        "method": method,
        "amount": round(amount, 2),
        "trx_id": trx_id,
        "from_phone": from_phone,
    }


async def verify_onchain_usdt(method: str, tx_hash: str, expected_address: str, min_usd: float) -> tuple[bool, str]:
    """Verifies real USDT transfers on BNB Smart Chain (BEP20), Polygon, or TRON (TRC20)."""
    tx_hash = tx_hash.strip()
    expected_clean = expected_address.strip().lower()
    m_up = method.upper()

    timeout = aiohttp.ClientTimeout(total=12)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            if "BEP20" in m_up or "POLYGON" in m_up:
                rpc_url = "https://bsc-dataseed.binance.org" if "BEP20" in m_up else "https://polygon-rpc.com"
                contract = BSC_USDT_CONTRACT if "BEP20" in m_up else POLYGON_USDT_CONTRACT
                decimals = 18 if "BEP20" in m_up else 6

                if not tx_hash.startswith("0x") or len(tx_hash) != 66:
                    return False, "Invalid EVM transaction hash format (must be 66-char 0x...)"

                async with session.post(
                    rpc_url,
                    json={"jsonrpc": "2.0", "id": 1, "method": "eth_getTransactionReceipt", "params": [tx_hash]},
                ) as resp:
                    payload = await resp.json()
                    receipt = payload.get("result")
                    if not receipt or receipt.get("status") != "0x1":
                        return False, "Transaction not confirmed on-chain yet"

                    addr_hex = expected_clean.replace("0x", "").rjust(64, "0")
                    for log in receipt.get("logs", []):
                        if (log.get("address") or "").lower() != contract:
                            continue
                        topics = [t.lower() for t in log.get("topics", [])]
                        if len(topics) >= 3 and topics[0] == ERC20_TRANSFER_TOPIC and topics[2] == f"0x{addr_hex}":
                            raw_val = int(log.get("data", "0x0"), 16)
                            usd_val = raw_val / float(10 ** decimals)
                            if usd_val + 0.02 >= min_usd:
                                return True, f"Verified {usd_val:.2f} USDT on-chain"
                    return False, "No matching USDT transfer to merchant address found in receipt"

            if "TRC20" in m_up:
                url = f"https://api.trongrid.io/v1/accounts/{expected_address.strip()}/transactions/trc20?limit=30&contract_address={TRON_USDT_CONTRACT}"
                async with session.get(url) as resp:
                    payload = await resp.json()
                    for item in payload.get("data", []):
                        if (item.get("transaction_id") or "").lower() == tx_hash.lower():
                            if (item.get("to") or "").lower() == expected_clean:
                                usd_val = float(item.get("value", "0")) / 1_000_000.0
                                if usd_val + 0.02 >= min_usd:
                                    return True, f"Verified {usd_val:.2f} TRC20 USDT"
                    return False, "Matching TRC20 USDT transfer not found on TronGrid yet"
    except Exception as exc:
        logger.warning("RPC check error: %s", exc)
        return False, f"RPC verification error: {exc}"

    return False, "Unsupported on-chain verification method"


# ==============================================================================
# 3. DEFAULT LEGAL PAGES & DATABASE INITIALIZATION
# ==============================================================================

DEFAULT_LEGAL_PAGES = {
    "/terms": {
        "title": "Terms of Service",
        "titleBn": "ব্যবহারের শর্তাবলী (Terms of Service)",
        "badge": "Non-Custodial SaaS Agreement",
        "content": (
            "<p class='mb-3'><strong>1. Software-Only Verification Bridge:</strong> AltaslabPay operates strictly as an "
            "independent, personally operated Non-Custodial Software-as-a-Service (SaaS) payment verification bridge in Bangladesh. "
            "AltaslabPay is NOT a bank, MFS operator, PSO, PSP, or financial escrow.</p>"
            "<p class='mb-3'><strong>2. Zero Custody of Funds:</strong> 100% of end-customer payments travel directly from the buyer "
            "to the Merchant's own personal/merchant MFS, Bank, or Web3 wallet. AltaslabPay never receives, holds, pools, or settles merchant funds.</p>"
            "<p><strong>3. Merchant Liability:</strong> Merchants hold sole legal and financial responsibility for their products, "
            "customer disputes, order fulfillment, and regulatory compliance.</p>"
        ),
    },
    "/privacy-policy": {
        "title": "Privacy Policy",
        "titleBn": "গোপনীয়তা নীতি (Privacy Policy)",
        "badge": "Minimal Metadata Processing",
        "content": (
            "<p class='mb-3'><strong>1. Financial Notification Filtering Only:</strong> Our Android SMS Forwarder reads and forwards "
            "only incoming payment notifications from configured MFS/Bank senders (bKash, NAGAD, 16216, upay, CellFin, Bank alerts). "
            "Personal SMS messages and OTPs are never collected.</p>"
            "<p><strong>2. Encryption &amp; Control:</strong> Webhook payloads are signed using HMAC-SHA256, passwords use PBKDF2-SHA256, "
            "and merchants can erase 100% of stored records anytime via Instant Self-Delete.</p>"
        ),
    },
    "/disclaimer": {
        "title": "Non-Custodial Disclaimer",
        "titleBn": "নন-কাস্টোডিয়াল ডিসক্লেইমার",
        "badge": "৳0 / $0 Funds Held",
        "content": (
            "<p class='mb-3'><strong>Explicit Non-Custodial Declaration:</strong> At all times, <strong>৳0.00 / $0.00</strong> of merchant "
            "or buyer money enters AltaslabPay accounts. AltaslabPay provides automated software matching of Transaction IDs and blockchain hashes.</p>"
            "<p>Any product refund or order claim must be addressed directly to the Merchant who received the funds.</p>"
        ),
    },
    "/refund-policy": {
        "title": "Refund & Cancellation Policy",
        "titleBn": "রিফান্ড ও ক্যান্সেলেশন নীতি (SaaS Subscription Only)",
        "badge": "Conditional 3-Day SaaS Rule",
        "content": (
            "<p class='mb-3'><strong>SaaS Subscription Scope Only:</strong> This policy governs only AltaslabPay SaaS plan subscriptions "
            "(৳150 / 1 Month, ৳750 / 6 Months, ৳1,500 / 12 Months).</p>"
            "<p class='mb-3'><strong>Direct Purchase Without Free Trial (3-Day Refund):</strong> Merchants who purchase a paid plan directly "
            "<em>without</em> activating the 3-Day Free Trial are eligible for a full refund within <strong>3 days (72 hours)</strong> via Live Chat.</p>"
            "<p><strong>Upgrading After 3-Day Free Trial (No Refund):</strong> Accounts that activate or use the <strong>3-Day Free Trial (৳0)</strong> "
            "are strictly ineligible for any refund after upgrading to a paid plan.</p>"
        ),
    },
    "/acceptable-use": {
        "title": "Acceptable Use Policy (AUP)",
        "titleBn": "গ্রহণযোগ্য ব্যবহারের নীতি (AUP)",
        "badge": "Zero Tolerance for Gambling & Fraud",
        "content": (
            "<p class='mb-3'><strong>Prohibited Use:</strong> Using AltaslabPay for gambling, betting/casino platforms, illegal goods, "
            "narcotics, weapons, phishing, Ponzi schemes, scams, or money laundering is strictly prohibited.</p>"
            "<p>Violating accounts are immediately suspended and terminated without refund.</p>"
        ),
    },
    "/about": {
        "title": "About AltaslabPay",
        "titleBn": "AltaslabPay সম্পর্কে",
        "badge": "Independent Non-Custodial SaaS • Bangladesh",
        "content": (
            "<p class='mb-3'><strong>AltaslabPay</strong> is an independent Non-Custodial Payment Verification SaaS platform (Bangladesh) "
            "enabling instant 24/7 payment verification across BD MFS, local Banks, and Web3 USDT rails for Telegram bots, websites, and mobile apps.</p>"
            "<p>Support is delivered exclusively via our 24/7 Free Live Chat on this website.</p>"
        ),
    },
    "/contact": {
        "title": "Contact & 24/7 Free Live Chat",
        "titleBn": "যোগাযোগ ও ২৪/৭ ফ্রি লাইভ চ্যাট",
        "badge": "Live Chat Exclusive Support",
        "content": (
            "<p class='mb-3'><strong>AltaslabPay</strong> (Independent Non-Custodial SaaS, Bangladesh) provides real-time assistance "
            "exclusively through our built-in <strong>24/7 Free Live Chat</strong> widget—click the Live Chat button at the bottom-right corner anytime.</p>"
        ),
    },
    "/data-deletion": {
        "title": "Instant Data Deletion Policy",
        "titleBn": "তাৎক্ষণিক ডেটা ডিলিট নীতি (Instant Self-Delete)",
        "badge": "1-Click Instant Self-Delete",
        "content": (
            "<p class='mb-3'><strong>Instant Self-Delete:</strong> Every merchant can permanently wipe their account, brands, wallet numbers, "
            "API keys, paired Android devices, SMS logs, and invoices in one click from <code>/dashboard → Plan &amp; Account → Instant Self-Delete</code> "
            "with zero waiting period.</p>"
        ),
    },
}

DEFAULT_OWNER_WALLETS = [
    {"id": "ow1", "method": "bKash", "type": "Personal (Send Money)", "account": "Pending Owner Setup", "active": True},
    {"id": "ow2", "method": "Nagad", "type": "Personal (Send Money)", "account": "Pending Owner Setup", "active": True},
    {"id": "ow3", "method": "Rocket", "type": "Personal (Send Money)", "account": "Pending Owner Setup", "active": True},
    {"id": "ow4", "method": "Upay", "type": "Personal (Send Money)", "account": "Pending Owner Setup", "active": True},
    {"id": "ow5", "method": "Bank", "type": "BD Bank Transfer (NPSB/BEFTN)", "account": "Pending Owner Setup", "active": True},
]


async def init_db() -> None:
    async with aiosqlite.connect(GATEWAY_DB) as db:
        await db.executescript(
            """
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS settings (
                k TEXT PRIMARY KEY,
                v TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS plans (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                name_bn TEXT NOT NULL,
                price_bdt REAL NOT NULL,
                days INTEGER NOT NULL,
                brand_limit INTEGER NOT NULL,
                device_limit INTEGER NOT NULL,
                tx_limit INTEGER NOT NULL,
                is_trial INTEGER NOT NULL DEFAULT 0,
                popular INTEGER NOT NULL DEFAULT 0,
                badge TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                sort_order INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS merchants (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                pw_hash TEXT NOT NULL,
                pw_salt TEXT NOT NULL,
                plan_id TEXT NOT NULL,
                plan_name TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_free_trial INTEGER NOT NULL DEFAULT 0,
                plan_purchased_at TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                brand_limit INTEGER NOT NULL DEFAULT 1,
                device_limit INTEGER NOT NULL DEFAULT 1,
                tx_limit INTEGER NOT NULL DEFAULT 50,
                tx_used INTEGER NOT NULL DEFAULT 0,
                usd_rate REAL NOT NULL DEFAULT 122.0,
                checkout_accent TEXT NOT NULL DEFAULT '#06b6d4',
                support_link TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS brands (
                id TEXT PRIMARY KEY,
                merchant_id TEXT NOT NULL,
                name TEXT NOT NULL,
                domain TEXT NOT NULL DEFAULT '',
                api_key TEXT UNIQUE NOT NULL,
                webhook_secret TEXT NOT NULL,
                webhook_url TEXT NOT NULL DEFAULT '',
                success_url TEXT NOT NULL DEFAULT '',
                cancel_url TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS wallets (
                id TEXT PRIMARY KEY,
                merchant_id TEXT NOT NULL,
                category TEXT NOT NULL,
                method TEXT NOT NULL,
                wallet_type TEXT NOT NULL,
                account TEXT NOT NULL,
                fee_pct REAL NOT NULL DEFAULT 0,
                pass_fee INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1,
                color TEXT NOT NULL DEFAULT '#06b6d4'
            );
            CREATE TABLE IF NOT EXISTS devices (
                id TEXT PRIMARY KEY,
                merchant_id TEXT NOT NULL,
                is_owner INTEGER NOT NULL DEFAULT 0,
                name TEXT NOT NULL,
                pair_key TEXT UNIQUE NOT NULL,
                battery INTEGER NOT NULL DEFAULT 100,
                last_sync TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sms_pool (
                id TEXT PRIMARY KEY,
                merchant_id TEXT NOT NULL,
                is_owner INTEGER NOT NULL DEFAULT 0,
                sender TEXT NOT NULL,
                trx_id TEXT NOT NULL,
                amount REAL NOT NULL,
                from_phone TEXT NOT NULL DEFAULT '',
                raw_text TEXT NOT NULL DEFAULT '',
                matched_invoice_id TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                UNIQUE(merchant_id, is_owner, trx_id)
            );
            CREATE TABLE IF NOT EXISTS invoices (
                id TEXT PRIMARY KEY,
                merchant_id TEXT NOT NULL,
                brand_id TEXT NOT NULL DEFAULT '',
                is_saas_sub INTEGER NOT NULL DEFAULT 0,
                target_plan_id TEXT NOT NULL DEFAULT '',
                order_id TEXT NOT NULL,
                customer_name TEXT NOT NULL DEFAULT '',
                amount_bdt REAL NOT NULL,
                amount_usd REAL NOT NULL,
                currency TEXT NOT NULL DEFAULT 'BDT',
                method TEXT NOT NULL DEFAULT '',
                trx_id TEXT NOT NULL DEFAULT '',
                sender_phone TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'PENDING',
                webhook_url TEXT NOT NULL DEFAULT '',
                redirect_url TEXT NOT NULL DEFAULT '',
                cancel_url TEXT NOT NULL DEFAULT '',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                paid_at TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS webhook_logs (
                id TEXT PRIMARY KEY,
                merchant_id TEXT NOT NULL,
                invoice_id TEXT NOT NULL,
                url TEXT NOT NULL,
                http_code INTEGER NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS chat_messages (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                sender TEXT NOT NULL,
                author TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS blacklist (
                id TEXT PRIMARY KEY,
                item_type TEXT NOT NULL,
                value TEXT NOT NULL,
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_logs (
                id TEXT PRIMARY KEY,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )

        # Seed default plans if empty
        cur = await db.execute("SELECT COUNT(*) FROM plans")
        row = await cur.fetchone()
        if not row or row[0] == 0:
            default_plans = [
                ("trial_3d", "3-Day Free Trial", "৩ দিনের ফ্রি ট্রায়াল", 0, 3, 1, 1, 50, 1, 0, "Test Free", "1 Brand • 1 Device • 50 Tx (No refund after upgrade)", 1),
                ("plan_1m", "Starter Monthly", "১ মাস প্ল্যান", 150, 30, 2, 2, -1, 0, 0, "3-Day Refund*", "2 Brands • 2 Android Devices • Unlimited Transactions", 2),
                ("plan_6m", "Growth 6 Months", "৬ মাস প্ল্যান (১ মাস ফ্রি!)", 750, 180, 5, 5, -1, 0, 1, "1 Month Free (Save ৳150)", "5 Brands • 5 Android Devices • Unlimited Transactions", 3),
                ("plan_12m", "Pro 12 Months", "১২ মাস প্ল্যান (২ মাস ফ্রি!)", 1500, 365, 9999, 9999, -1, 0, 0, "2 Months Free (Save ৳300)", "Unlimited Brands • Unlimited Devices • Unlimited Tx", 4),
            ]
            await db.executemany(
                "INSERT INTO plans VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                default_plans,
            )

        # Seed default settings
        defaults = {
            "global_banner": "⚡ AltaslabPay Non-Custodial Engine — 3-Day Free Trial (৳0) or 3-Day Refund Guarantee on Direct Paid Plans!",
            "maintenance_mode": "0",
            "apk_url": "/api/v1/sms/android-bridge-guide",
            "tp_chat_provider": "Tawk.to",
            "tp_chat_id": "",
            "tg_bot_token": "",
            "tg_chat_id": "",
            "legal_pages": json.dumps(DEFAULT_LEGAL_PAGES),
            "owner_wallets": json.dumps(DEFAULT_OWNER_WALLETS),
            "owner_sms_key": OWNER_SMS_BRIDGE_KEY,
        }
        for k, v in defaults.items():
            await db.execute("INSERT OR IGNORE INTO settings (k, v) VALUES (?, ?)", (k, v))

        await db.commit()


async def get_setting(db: aiosqlite.Connection, k: str, default: str = "") -> str:
    cur = await db.execute("SELECT v FROM settings WHERE k = ?", (k,))
    row = await cur.fetchone()
    return row[0] if row else default


async def set_setting(db: aiosqlite.Connection, k: str, v: str) -> None:
    await db.execute("INSERT OR REPLACE INTO settings (k, v) VALUES (?, ?)", (k, v))


async def log_audit(db: aiosqlite.Connection, actor: str, action: str) -> None:
    await db.execute(
        "INSERT INTO audit_logs (id, actor, action, created_at) VALUES (?, ?, ?, ?)",
        ("aud_" + secrets.token_hex(6), actor, action, now_str()),
    )


async def send_telegram_alert(db: aiosqlite.Connection, text: str) -> None:
    bot_token = (await get_setting(db, "tg_bot_token")).strip()
    chat_id = (await get_setting(db, "tg_chat_id")).strip()
    if not bot_token or not chat_id:
        return
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=6)) as s:
            await s.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json={"chat_id": chat_id, "text": f"🔔 AltaslabPay Alert\n{text}"},
            )
    except Exception:
        pass


async def dispatch_merchant_webhook(db: aiosqlite.Connection, inv: dict[str, Any]) -> int:
    """Fires HMAC-SHA256 signed webhook to merchant's callback URL upon PAID status."""
    url = (inv.get("webhook_url") or "").strip()
    webhook_secret = ""
    if inv.get("brand_id"):
        cur = await db.execute("SELECT webhook_url, webhook_secret FROM brands WHERE id = ?", (inv["brand_id"],))
        b_row = await cur.fetchone()
        if b_row:
            if not url:
                url = (b_row[0] or "").strip()
            webhook_secret = b_row[1] or ""
    if not url:
        return 0

    payload = {
        "event": "payment.verified",
        "invoice_id": inv["id"],
        "order_id": inv["order_id"],
        "amount": inv["amount_bdt"] if inv["currency"] == "BDT" else inv["amount_usd"],
        "amount_bdt": inv["amount_bdt"],
        "amount_usd": inv["amount_usd"],
        "currency": inv["currency"],
        "payment_method": inv["method"],
        "transaction_id": inv["trx_id"],
        "trx_id": inv["trx_id"],
        "sender_number": inv["sender_phone"],
        "status": "COMPLETED",
        "paid_at": inv["paid_at"] or now_str(),
    }
    try:
        payload["metadata"] = json.loads(inv.get("metadata_json") or "{}")
    except Exception:
        payload["metadata"] = {}

    raw_body = json.dumps(payload, separators=(",", ":"))
    sig = hmac.new(webhook_secret.encode("utf-8"), raw_body.encode("utf-8"), hashlib.sha256).hexdigest()

    code = 0
    status = "FAILED"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as session:
            async with session.post(
                url,
                data=raw_body,
                headers={
                    "Content-Type": "application/json",
                    "X-Altaslab-Signature": sig,
                    "RT-UDDOKTAPAY-API-KEY": webhook_secret,
                },
            ) as resp:
                code = resp.status
                status = "DELIVERED" if 200 <= code < 300 else f"HTTP_{code}"
    except Exception:
        code = 0
        status = "UNREACHABLE"

    await db.execute(
        "INSERT INTO webhook_logs (id, merchant_id, invoice_id, url, http_code, status, created_at) VALUES (?,?,?,?,?,?,?)",
        ("wh_" + secrets.token_hex(6), inv["merchant_id"], inv["id"], url, code, status, now_str()),
    )
    return code


async def activate_merchant_plan(db: aiosqlite.Connection, merchant_id: str, plan_id: str, actor: str = "AUTO-BILLING") -> bool:
    cur = await db.execute(
        "SELECT id, name, days, brand_limit, device_limit, tx_limit, is_trial FROM plans WHERE id = ?",
        (plan_id,),
    )
    p = await cur.fetchone()
    if not p:
        return False

    cur_m = await db.execute("SELECT expires_at, used_free_trial FROM merchants WHERE id = ?", (merchant_id,))
    m_row = await cur_m.fetchone()
    if not m_row:
        return False

    existing_exp = parse_utc(m_row[0])
    base_dt = existing_exp if existing_exp > now_utc() and not p[6] else now_utc()
    new_exp = future_str(int(p[2]), base_dt)
    used_trial = 1 if (m_row[1] or p[6]) else 0

    await db.execute(
        """
        UPDATE merchants
        SET plan_id = ?, plan_name = ?, expires_at = ?, used_free_trial = ?,
            plan_purchased_at = ?, brand_limit = ?, device_limit = ?, tx_limit = ?, status = 'active'
        WHERE id = ?
        """,
        (p[0], p[1], new_exp, used_trial, now_str(), p[3], p[4], p[5], merchant_id),
    )
    await log_audit(db, actor, f"Activated {p[1]} for merchant {merchant_id}")
    return True


# ==============================================================================
# 4. AUTH HELPERS
# ==============================================================================

async def get_authed_merchant(request: web.Request, db: aiosqlite.Connection) -> Optional[dict[str, Any]]:
    tok = verify_token(request.cookies.get(MERCHANT_COOKIE))
    if not tok or tok.get("role") != "merchant":
        return None
    db.row_factory = aiosqlite.Row
    cur = await db.execute("SELECT * FROM merchants WHERE id = ?", (tok.get("mid"),))
    row = await cur.fetchone()
    return dict(row) if row else None


def is_vault_authed(request: web.Request) -> bool:
    tok = verify_token(request.cookies.get(VAULT_COOKIE))
    return bool(tok and tok.get("role") == "super_vault")


async def get_brand_by_api_key(request: web.Request, db: aiosqlite.Connection) -> Optional[tuple[dict[str, Any], dict[str, Any]]]:
    api_key = (
        request.headers.get("X-API-Key")
        or request.headers.get("RT-UDDOKTAPAY-API-KEY")
        or request.headers.get("Authorization", "").replace("Bearer ", "")
    ).strip()
    if not api_key:
        return None
    db.row_factory = aiosqlite.Row
    cur = await db.execute("SELECT * FROM brands WHERE api_key = ?", (api_key,))
    brand = await cur.fetchone()
    if not brand:
        return None
    cur_m = await db.execute("SELECT * FROM merchants WHERE id = ?", (brand["merchant_id"],))
    merchant = await cur_m.fetchone()
    if not merchant or merchant["status"] != "active":
        return None
    if parse_utc(merchant["expires_at"]) < now_utc():
        return None
    if int(merchant["tx_limit"]) >= 0 and int(merchant["tx_used"]) >= int(merchant["tx_limit"]):
        return None
    return dict(brand), dict(merchant)


# ==============================================================================
# 5. HTTP & REST API HANDLERS
# ==============================================================================

async def handle_logo(request: web.Request) -> web.Response:
    return web.Response(
        body=LOGO_BYTES,
        content_type="image/webp",
        headers={"Cache-Control": "public, max-age=86400"},
    )


async def handle_bootstrap_state(request: web.Request) -> web.Response:
    """Provides live state for public pages, authenticated merchant /dashboard, and /super-vault."""
    async with aiosqlite.connect(GATEWAY_DB) as db:
        db.row_factory = aiosqlite.Row
        cur_p = await db.execute("SELECT * FROM plans ORDER BY sort_order ASC")
        plans = [dict(r) for r in await cur_p.fetchall()]

        legal_pages = json.loads(await get_setting(db, "legal_pages", json.dumps(DEFAULT_LEGAL_PAGES)))
        owner_wallets = json.loads(await get_setting(db, "owner_wallets", json.dumps(DEFAULT_OWNER_WALLETS)))
        global_banner = await get_setting(db, "global_banner", "")
        maintenance = (await get_setting(db, "maintenance_mode", "0")) == "1"
        apk_url = await get_setting(db, "apk_url", "")
        tp_provider = await get_setting(db, "tp_chat_provider", "Tawk.to")
        tp_id = await get_setting(db, "tp_chat_id", "")

        m = await get_authed_merchant(request, db)
        merchant_bundle = None
        if m:
            mid = m["id"]
            brands = [dict(r) for r in await (await db.execute("SELECT * FROM brands WHERE merchant_id = ?", (mid,))).fetchall()]
            wallets = [dict(r) for r in await (await db.execute("SELECT * FROM wallets WHERE merchant_id = ?", (mid,))).fetchall()]
            devices = [dict(r) for r in await (await db.execute("SELECT * FROM devices WHERE merchant_id = ? AND is_owner = 0", (mid,))).fetchall()]
            sms_logs = [dict(r) for r in await (await db.execute("SELECT * FROM sms_pool WHERE merchant_id = ? AND is_owner = 0 ORDER BY created_at DESC LIMIT 40", (mid,))).fetchall()]
            invoices = [dict(r) for r in await (await db.execute("SELECT * FROM invoices WHERE merchant_id = ? AND is_saas_sub = 0 ORDER BY created_at DESC LIMIT 100", (mid,))).fetchall()]
            wh_logs = [dict(r) for r in await (await db.execute("SELECT * FROM webhook_logs WHERE merchant_id = ? ORDER BY created_at DESC LIMIT 30", (mid,))).fetchall()]
            sub_history = [dict(r) for r in await (await db.execute("SELECT * FROM invoices WHERE merchant_id = ? AND is_saas_sub = 1 ORDER BY created_at DESC LIMIT 20", (mid,))).fetchall()]
            m_clean = {k: v for k, v in m.items() if k not in ("pw_hash", "pw_salt")}
            m_clean["expires_in_days"] = days_left(m["expires_at"])
            merchant_bundle = {
                "profile": m_clean,
                "brands": brands,
                "wallets": wallets,
                "devices": devices,
                "sms_logs": sms_logs,
                "invoices": invoices,
                "webhook_logs": wh_logs,
                "sub_history": sub_history,
            }

        vault_authed = is_vault_authed(request)
        vault_bundle = None
        if vault_authed:
            all_m = []
            for r in await (await db.execute("SELECT * FROM merchants ORDER BY created_at DESC")).fetchall():
                d = {k: v for k, v in dict(r).items() if k not in ("pw_hash", "pw_salt")}
                d["expires_in_days"] = days_left(r["expires_at"])
                all_m.append(d)
            audits = [dict(r) for r in await (await db.execute("SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT 40")).fetchall()]
            bl = [dict(r) for r in await (await db.execute("SELECT * FROM blacklist ORDER BY created_at DESC")).fetchall()]
            chats = [dict(r) for r in await (await db.execute("SELECT * FROM chat_messages ORDER BY created_at ASC LIMIT 100")).fetchall()]
            rev_row = await (await db.execute("SELECT COALESCE(SUM(amount_bdt), 0) FROM invoices WHERE is_saas_sub = 1 AND status = 'PAID'")).fetchone()
            owner_sms_key = await get_setting(db, "owner_sms_key", OWNER_SMS_BRIDGE_KEY)
            vault_bundle = {
                "merchants": all_m,
                "audit_logs": audits,
                "blacklist": bl,
                "chats": chats,
                "saas_revenue_bdt": float(rev_row[0] if rev_row else 0),
                "owner_sms_key": owner_sms_key,
                "tg_chat_id": await get_setting(db, "tg_chat_id", ""),
            }

        return web.json_response({
            "ok": True,
            "plans": plans,
            "legal_pages": legal_pages,
            "owner_wallets": [w for w in owner_wallets if w.get("active")] if not vault_authed else owner_wallets,
            "global_banner": global_banner,
            "maintenance_mode": maintenance,
            "apk_url": apk_url,
            "third_party_chat": {"provider": tp_provider, "widget_id": tp_id, "enabled": bool(tp_id)},
            "merchant": merchant_bundle,
            "vault_authed": vault_authed,
            "vault": vault_bundle,
        })


async def handle_merchant_register(request: web.Request) -> web.Response:
    body = await request.json()
    name = (body.get("name") or "").strip() or "Merchant Store"
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""
    start_mode = body.get("start_mode") or "trial"

    if not email or "@" not in email or len(password) < 4:
        return web.json_response({"ok": False, "error": "Valid email and password (min 4 chars) required"}, status=400)

    async with aiosqlite.connect(GATEWAY_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT id FROM merchants WHERE email = ?", (email,))
        if await cur.fetchone():
            return web.json_response({"ok": False, "error": "Email already registered"}, status=400)

        mid = "m_" + secrets.token_hex(6)
        pw_hash, pw_salt = hash_pw(password)
        is_trial = start_mode == "trial"

        if is_trial:
            p_cur = await db.execute("SELECT * FROM plans WHERE id = 'trial_3d'")
            p = await p_cur.fetchone()
            plan_id = "trial_3d"
            plan_name = p["name"] if p else "3-Day Free Trial"
            exp = future_str(int(p["days"]) if p else 3)
            b_lim = int(p["brand_limit"]) if p else 1
            d_lim = int(p["device_limit"]) if p else 1
            t_lim = int(p["tx_limit"]) if p else 50
            used_trial = 1
        else:
            plan_id = "pending_direct"
            plan_name = "Direct Plan (Select Tier to Activate)"
            exp = now_str()
            b_lim, d_lim, t_lim = 1, 1, 0
            used_trial = 0

        await db.execute(
            """
            INSERT INTO merchants (
                id, name, email, pw_hash, pw_salt, plan_id, plan_name, expires_at,
                used_free_trial, plan_purchased_at, status, brand_limit, device_limit,
                tx_limit, tx_used, created_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?)
            """,
            (mid, name, email, pw_hash, pw_salt, plan_id, plan_name, exp, used_trial, now_str(), "active", b_lim, d_lim, t_lim, now_str()),
        )

        # Create initial default Brand
        bid = "br_" + secrets.token_hex(5)
        api_key = "alp_live_" + secrets.token_hex(14)
        wh_sec = "whsec_" + secrets.token_hex(14)
        await db.execute(
            "INSERT INTO brands (id, merchant_id, name, domain, api_key, webhook_secret, created_at) VALUES (?,?,?,?,?,?,?)",
            (bid, mid, name, "", api_key, wh_sec, now_str()),
        )
        await log_audit(db, email, f"Registered merchant ({'3-Day Trial' if is_trial else 'Direct Paid Mode'})")
        await send_telegram_alert(db, f"New Merchant Signup: {name} ({email})")
        await db.commit()

    resp = web.json_response({"ok": True, "merchant_id": mid})
    resp.set_cookie(MERCHANT_COOKIE, sign_token({"role": "merchant", "mid": mid}), httponly=True, samesite="Lax", path="/")
    return resp


async def handle_merchant_login(request: web.Request) -> web.Response:
    body = await request.json()
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""
    async with aiosqlite.connect(GATEWAY_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM merchants WHERE email = ?", (email,))
        m = await cur.fetchone()
        if not m:
            return web.json_response({"ok": False, "error": "Invalid email or password"}, status=401)
        calc_hash, _ = hash_pw(password, m["pw_salt"])
        if not hmac.compare_digest(calc_hash, m["pw_hash"]):
            return web.json_response({"ok": False, "error": "Invalid email or password"}, status=401)
        if m["status"] != "active":
            return web.json_response({"ok": False, "error": "Account suspended by platform administrator"}, status=403)

    resp = web.json_response({"ok": True})
    resp.set_cookie(MERCHANT_COOKIE, sign_token({"role": "merchant", "mid": m["id"]}), httponly=True, samesite="Lax", path="/")
    return resp


async def handle_merchant_logout(request: web.Request) -> web.Response:
    resp = web.json_response({"ok": True})
    resp.del_cookie(MERCHANT_COOKIE, path="/")
    return resp


async def handle_merchant_action(request: web.Request) -> web.Response:
    """Handles authenticated /dashboard mutations: brands, wallets, devices, checkout UI, SaaS upgrade, self-delete."""
    body = await request.json()
    action = body.get("action")
    async with aiosqlite.connect(GATEWAY_DB) as db:
        m = await get_authed_merchant(request, db)
        if not m:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        mid = m["id"]

        if action == "add_brand":
            cnt = (await (await db.execute("SELECT COUNT(*) FROM brands WHERE merchant_id = ?", (mid,))).fetchone())[0]
            if cnt >= int(m["brand_limit"]):
                return web.json_response({"ok": False, "error": f"Brand quota reached ({m['brand_limit']}). Upgrade plan!"}, status=400)
            bname = (body.get("name") or "").strip() or f"Brand #{cnt + 1}"
            bdom = (body.get("domain") or "").strip()
            await db.execute(
                "INSERT INTO brands (id, merchant_id, name, domain, api_key, webhook_secret, created_at) VALUES (?,?,?,?,?,?,?)",
                ("br_" + secrets.token_hex(5), mid, bname, bdom, "alp_live_" + secrets.token_hex(14), "whsec_" + secrets.token_hex(14), now_str()),
            )
            await db.commit()
            return web.json_response({"ok": True})

        if action == "regen_api_key":
            bid = body.get("brand_id")
            await db.execute(
                "UPDATE brands SET api_key = ?, webhook_secret = ? WHERE id = ? AND merchant_id = ?",
                ("alp_live_" + secrets.token_hex(14), "whsec_" + secrets.token_hex(14), bid, mid),
            )
            await db.commit()
            return web.json_response({"ok": True})

        if action == "save_brand_urls":
            bid = body.get("brand_id")
            await db.execute(
                "UPDATE brands SET webhook_url = ?, success_url = ?, cancel_url = ? WHERE id = ? AND merchant_id = ?",
                (body.get("webhook_url", "").strip(), body.get("success_url", "").strip(), body.get("cancel_url", "").strip(), bid, mid),
            )
            await db.commit()
            return web.json_response({"ok": True})

        if action == "add_wallet":
            category = body.get("category") or "BD"
            method = (body.get("method") or "bKash").strip()
            wtype = (body.get("wallet_type") or "Personal").strip()
            account = (body.get("account") or "").strip()
            color = body.get("color") or "#06b6d4"
            if not account:
                return web.json_response({"ok": False, "error": "Wallet number or address required"}, status=400)
            await db.execute(
                "INSERT INTO wallets (id, merchant_id, category, method, wallet_type, account, color) VALUES (?,?,?,?,?,?,?)",
                ("w_" + secrets.token_hex(5), mid, category, method, wtype, account, color),
            )
            await db.commit()
            return web.json_response({"ok": True})

        if action == "toggle_wallet":
            wid = body.get("wallet_id")
            await db.execute("UPDATE wallets SET active = CASE WHEN active = 1 THEN 0 ELSE 1 END WHERE id = ? AND merchant_id = ?", (wid, mid))
            await db.commit()
            return web.json_response({"ok": True})

        if action == "delete_wallet":
            wid = body.get("wallet_id")
            await db.execute("DELETE FROM wallets WHERE id = ? AND merchant_id = ?", (wid, mid))
            await db.commit()
            return web.json_response({"ok": True})

        if action == "pair_device":
            cnt = (await (await db.execute("SELECT COUNT(*) FROM devices WHERE merchant_id = ? AND is_owner = 0", (mid,))).fetchone())[0]
            if cnt >= int(m["device_limit"]):
                return web.json_response({"ok": False, "error": f"Device limit reached ({m['device_limit']}). Upgrade plan!"}, status=400)
            pkey = f"ALP-{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}"
            dname = (body.get("name") or f"Android Phone #{cnt + 1}").strip()
            await db.execute(
                "INSERT INTO devices (id, merchant_id, is_owner, name, pair_key, battery, last_sync) VALUES (?,?,0,?,?,100,?)",
                ("dev_" + secrets.token_hex(5), mid, dname, pkey, now_str()),
            )
            await db.commit()
            return web.json_response({"ok": True, "pair_key": pkey})

        if action == "create_link":
            amt = float(body.get("amount_bdt") or 500)
            order_id = (body.get("order_id") or f"ORD-{secrets.token_hex(3).upper()}").strip()
            b_row = await (await db.execute("SELECT id FROM brands WHERE merchant_id = ? LIMIT 1", (mid,))).fetchone()
            bid = b_row[0] if b_row else ""
            inv_id = "INV-" + secrets.token_hex(4).upper()
            usd_amt = round(amt / max(1.0, float(m["usd_rate"])), 2)
            await db.execute(
                """
                INSERT INTO invoices (id, merchant_id, brand_id, is_saas_sub, order_id, amount_bdt, amount_usd, currency, status, created_at)
                VALUES (?,?,?,0,?,?,?,'BDT','PENDING',?)
                """,
                (inv_id, mid, bid, order_id, amt, usd_amt, now_str()),
            )
            await db.commit()
            return web.json_response({"ok": True, "invoice_id": inv_id, "payment_url": f"{get_base_url(request)}/pay/{inv_id}"})

        if action == "manual_invoice":
            inv_id = body.get("invoice_id")
            new_st = "PAID" if body.get("status") == "PAID" else "FAILED"
            db.row_factory = aiosqlite.Row
            inv_row = await (await db.execute("SELECT * FROM invoices WHERE id = ? AND merchant_id = ?", (inv_id, mid))).fetchone()
            if inv_row:
                await db.execute("UPDATE invoices SET status = ?, paid_at = ? WHERE id = ?", (new_st, now_str() if new_st == "PAID" else "", inv_id))
                if new_st == "PAID":
                    await db.execute("UPDATE merchants SET tx_used = tx_used + 1 WHERE id = ?", (mid,))
                    inv_d = dict(inv_row)
                    inv_d["status"] = "PAID"
                    inv_d["paid_at"] = now_str()
                    await dispatch_merchant_webhook(db, inv_d)
                await db.commit()
            return web.json_response({"ok": True})

        if action == "save_checkout_ui":
            usd_rate = float(body.get("usd_rate") or 122)
            accent = (body.get("checkout_accent") or "#06b6d4").strip()
            support = (body.get("support_link") or "").strip()
            bname = (body.get("brand_name") or "").strip()
            await db.execute("UPDATE merchants SET usd_rate = ?, checkout_accent = ?, support_link = ? WHERE id = ?", (usd_rate, accent, support, mid))
            if bname:
                await db.execute("UPDATE brands SET name = ? WHERE merchant_id = ?", (bname, mid))
            await db.commit()
            return web.json_response({"ok": True})

        if action == "buy_saas_plan":
            plan_id = body.get("plan_id")
            method = (body.get("method") or "bKash").strip()
            trx_id = (body.get("trx_id") or "").strip().upper()
            if not trx_id:
                return web.json_response({"ok": False, "error": "Enter your payment TrxID"}, status=400)
            db.row_factory = aiosqlite.Row
            p = await (await db.execute("SELECT * FROM plans WHERE id = ?", (plan_id,))).fetchone()
            if not p:
                return web.json_response({"ok": False, "error": "Invalid plan"}, status=400)
            price = float(p["price_bdt"])

            # Check if Owner's SMS Bridge already received matching TrxID & amount -> 100% Auto Activate!
            sms = await (
                await db.execute(
                    "SELECT * FROM sms_pool WHERE is_owner = 1 AND trx_id = ? AND matched_invoice_id = ''",
                    (trx_id,),
                )
            ).fetchone()
            sub_inv_id = "SUB-" + secrets.token_hex(4).upper()
            if sms and float(sms["amount"]) + 1.0 >= price:
                await db.execute(
                    """
                    INSERT INTO invoices (id, merchant_id, is_saas_sub, target_plan_id, order_id, amount_bdt, amount_usd, currency, method, trx_id, status, created_at, paid_at)
                    VALUES (?,?,1,?,?,?,?, 'BDT',?,?,'PAID',?,?)
                    """,
                    (sub_inv_id, mid, plan_id, f"PLAN-{plan_id}", price, round(price / 122.0, 2), method, trx_id, now_str(), now_str()),
                )
                await db.execute("UPDATE sms_pool SET matched_invoice_id = ? WHERE id = ?", (sub_inv_id, sms["id"]))
                await activate_merchant_plan(db, mid, plan_id, "OWNER-SMS-AUTO")
                await send_telegram_alert(db, f"✅ Auto-Verified SaaS Plan {p['name']} (৳{price}) for {m['email']} via {method} ({trx_id})")
                await db.commit()
                return web.json_response({"ok": True, "status": "PAID", "message": f"{p['name']} auto-verified & activated!"})
            else:
                # Queue pending SaaS invoice so when Owner's phone forwards the SMS seconds later, it auto-activates!
                await db.execute(
                    """
                    INSERT INTO invoices (id, merchant_id, is_saas_sub, target_plan_id, order_id, amount_bdt, amount_usd, currency, method, trx_id, status, created_at)
                    VALUES (?,?,1,?,?,?,?, 'BDT',?,?,'PENDING',?)
                    """,
                    (sub_inv_id, mid, plan_id, f"PLAN-{plan_id}", price, round(price / 122.0, 2), method, trx_id, now_str()),
                )
                await send_telegram_alert(db, f"⏳ Pending SaaS Plan {p['name']} (৳{price}) submitted by {m['email']} — TrxID: {trx_id}")
                await db.commit()
                return web.json_response({
                    "ok": True,
                    "status": "PENDING",
                    "message": "Submitted! Your plan will auto-activate the moment our SMS bridge receives the TrxID.",
                })

        if action == "instant_self_delete":
            # 1-Click Instant Self-Delete (/data-deletion policy compliance)
            for tbl in ("brands", "wallets", "devices", "sms_pool", "webhook_logs", "invoices"):
                await db.execute(f"DELETE FROM {tbl} WHERE merchant_id = ?", (mid,))
            await db.execute("DELETE FROM merchants WHERE id = ?", (mid,))
            await log_audit(db, "SELF-DELETE", f"Merchant {mid} executed Instant Self-Delete")
            await db.commit()
            resp = web.json_response({"ok": True})
            resp.del_cookie(MERCHANT_COOKIE, path="/")
            return resp

    return web.json_response({"ok": False, "error": "Unknown action"}, status=400)


async def handle_export_csv(request: web.Request) -> web.Response:
    async with aiosqlite.connect(GATEWAY_DB) as db:
        m = await get_authed_merchant(request, db)
        if not m:
            return web.Response(status=401, text="Unauthorized")
        db.row_factory = aiosqlite.Row
        rows = await (await db.execute("SELECT * FROM invoices WHERE merchant_id = ? AND is_saas_sub = 0 ORDER BY created_at DESC", (m["id"],))).fetchall()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["InvoiceID", "OrderID", "AmountBDT", "AmountUSD", "Currency", "Method", "TrxID", "Status", "CreatedAt", "PaidAt"])
        for r in rows:
            writer.writerow([r["id"], r["order_id"], r["amount_bdt"], r["amount_usd"], r["currency"], r["method"], r["trx_id"], r["status"], r["created_at"], r["paid_at"]])
        return web.Response(
            text=buf.getvalue(),
            content_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="altaslabpay_transactions.csv"'},
        )


# ==============================================================================
# 6. PUBLIC DEVELOPER API + UDDOKTAPAY V2 COMPATIBLE ENDPOINTS + SMS BRIDGE
# ==============================================================================

async def handle_api_create_invoice(request: web.Request) -> web.Response:
    """Supports both Native AltaslabPay API (`/api/v1/invoices/create`) and UddoktaPay (`/api/checkout-v2`)."""
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "status": False, "message": "Invalid JSON"}, status=400)

    async with aiosqlite.connect(GATEWAY_DB) as db:
        auth = await get_brand_by_api_key(request, db)
        if not auth:
            return web.json_response({"ok": False, "status": False, "message": "Invalid API Key or expired merchant plan"}, status=401)
        brand, merchant = auth

        raw_amount = float(body.get("amount") or 0)
        if raw_amount <= 0:
            return web.json_response({"ok": False, "status": False, "message": "Amount must be positive"}, status=400)

        currency = (body.get("currency") or "BDT").upper()
        usd_rate = max(1.0, float(merchant["usd_rate"] or 122.0))
        if currency == "USD":
            amount_usd = round(raw_amount, 2)
            amount_bdt = round(raw_amount * usd_rate, 2)
        else:
            amount_bdt = round(raw_amount, 2)
            amount_usd = round(raw_amount / usd_rate, 2)

        metadata = body.get("metadata") or {}
        order_id = str(body.get("order_id") or metadata.get("order_id") or f"ORD-{secrets.token_hex(3).upper()}")
        cust_name = str(body.get("customer_name") or body.get("full_name") or "")
        webhook_url = str(body.get("webhook_url") or brand["webhook_url"] or "")
        redirect_url = str(body.get("redirect_url") or brand["success_url"] or "")
        cancel_url = str(body.get("cancel_url") or brand["cancel_url"] or "")

        inv_id = "INV-" + secrets.token_hex(5).upper()
        await db.execute(
            """
            INSERT INTO invoices (
                id, merchant_id, brand_id, is_saas_sub, order_id, customer_name,
                amount_bdt, amount_usd, currency, status, webhook_url, redirect_url,
                cancel_url, metadata_json, created_at
            ) VALUES (?,?,?,0,?,?,?,?,?,'PENDING',?,?,?,?,?)
            """,
            (inv_id, merchant["id"], brand["id"], order_id, cust_name, amount_bdt, amount_usd, currency, webhook_url, redirect_url, cancel_url, json.dumps(metadata), now_str()),
        )
        await db.commit()

    pay_url = f"{get_base_url(request)}/pay/{inv_id}"
    return web.json_response({
        "ok": True,
        "status": True,
        "invoice_id": inv_id,
        "payment_url": pay_url,
        "amount_bdt": amount_bdt,
        "amount_usd": amount_usd,
    })


async def handle_api_get_checkout(request: web.Request) -> web.Response:
    inv_id = request.match_info["invoice_id"]
    async with aiosqlite.connect(GATEWAY_DB) as db:
        db.row_factory = aiosqlite.Row
        inv = await (await db.execute("SELECT * FROM invoices WHERE id = ?", (inv_id,))).fetchone()
        if not inv:
            return web.json_response({"ok": False, "error": "Invoice not found"}, status=404)
        m = await (await db.execute("SELECT name, checkout_accent, support_link FROM merchants WHERE id = ?", (inv["merchant_id"],))).fetchone()
        b = await (await db.execute("SELECT name FROM brands WHERE id = ?", (inv["brand_id"],))).fetchone()
        wallets = [dict(r) for r in await (await db.execute("SELECT id, category, method, wallet_type, account, color FROM wallets WHERE merchant_id = ? AND active = 1", (inv["merchant_id"],))).fetchall()]
        return web.json_response({
            "ok": True,
            "invoice": dict(inv),
            "brand_name": (b["name"] if b else (m["name"] if m else "Merchant")),
            "accent": m["checkout_accent"] if m else "#06b6d4",
            "support_link": m["support_link"] if m else "",
            "wallets": wallets,
        })


async def handle_api_submit_checkout_proof(request: web.Request) -> web.Response:
    """Customer submits TrxID / TxHash on `/pay/{invoice_id}` -> instant SMS pool or Web3 RPC match!"""
    body = await request.json()
    inv_id = (body.get("invoice_id") or "").strip()
    method = (body.get("method") or "bKash").strip()
    trx_id = (body.get("trx_id") or "").strip()
    sender_phone = (body.get("sender_phone") or "").strip()

    if not inv_id or not trx_id:
        return web.json_response({"ok": False, "error": "Invoice ID and TrxID/Hash required"}, status=400)

    async with aiosqlite.connect(GATEWAY_DB) as db:
        db.row_factory = aiosqlite.Row
        # Global Fraud / Blacklist Check
        bl_rows = await (await db.execute("SELECT value FROM blacklist")).fetchall()
        for bl in bl_rows:
            val = (bl["value"] or "").strip().upper()
            if val and (val in trx_id.upper() or (sender_phone and val in sender_phone)):
                return web.json_response({"ok": False, "error": "Blocked by Fraud Protection Engine"}, status=403)

        # Duplicate TrxID Check across already-paid invoices
        dup = await (await db.execute("SELECT id FROM invoices WHERE UPPER(trx_id) = ? AND status = 'PAID'", (trx_id.upper(),))).fetchone()
        if dup and dup["id"] != inv_id:
            return web.json_response({"ok": False, "error": "Duplicate Transaction ID already used!"}, status=400)

        inv = await (await db.execute("SELECT * FROM invoices WHERE id = ?", (inv_id,))).fetchone()
        if not inv:
            return web.json_response({"ok": False, "error": "Invoice not found"}, status=404)
        if inv["status"] == "PAID":
            return web.json_response({"ok": True, "status": "PAID", "redirect_url": inv["redirect_url"] or "/success"})

        mid = inv["merchant_id"]

        # Branch A: On-Chain Web3 Crypto Verification (BEP20 / TRC20 / Polygon)
        if any(k in method.upper() for k in ("BEP20", "TRC20", "POLYGON")):
            w_row = await (await db.execute("SELECT account FROM wallets WHERE merchant_id = ? AND UPPER(method) = ? AND active = 1 LIMIT 1", (mid, method.upper()))).fetchone()
            if not w_row:
                return web.json_response({"ok": False, "error": "Merchant wallet not configured for this network"}, status=400)
            verified, note = await verify_onchain_usdt(method, trx_id, w_row["account"], float(inv["amount_usd"]))
            if verified:
                paid_ts = now_str()
                await db.execute(
                    "UPDATE invoices SET status = 'PAID', method = ?, trx_id = ?, paid_at = ? WHERE id = ?",
                    (method, trx_id, paid_ts, inv_id),
                )
                await db.execute("UPDATE merchants SET tx_used = tx_used + 1 WHERE id = ?", (mid,))
                inv_d = dict(inv)
                inv_d.update({"status": "PAID", "method": method, "trx_id": trx_id, "paid_at": paid_ts})
                await dispatch_merchant_webhook(db, inv_d)
                await db.commit()
                return web.json_response({"ok": True, "status": "PAID", "note": note, "redirect_url": inv["redirect_url"] or "/success"})
            return web.json_response({"ok": False, "status": "PENDING", "error": note}, status=202)

        # Branch B: BD MFS / Bank / Binance Pay — Match against Merchant's Forwarded SMS Pool
        sms = await (
            await db.execute(
                "SELECT * FROM sms_pool WHERE merchant_id = ? AND is_owner = 0 AND trx_id = ? AND matched_invoice_id = ''",
                (mid, trx_id.upper()),
            )
        ).fetchone()
        if sms and float(sms["amount"]) + 1.0 >= float(inv["amount_bdt"]):
            paid_ts = now_str()
            await db.execute(
                "UPDATE invoices SET status = 'PAID', method = ?, trx_id = ?, sender_phone = ?, paid_at = ? WHERE id = ?",
                (method, trx_id.upper(), sender_phone or sms["from_phone"], paid_ts, inv_id),
            )
            await db.execute("UPDATE sms_pool SET matched_invoice_id = ? WHERE id = ?", (inv_id, sms["id"]))
            await db.execute("UPDATE merchants SET tx_used = tx_used + 1 WHERE id = ?", (mid,))
            inv_d = dict(inv)
            inv_d.update({"status": "PAID", "method": method, "trx_id": trx_id.upper(), "sender_phone": sender_phone or sms["from_phone"], "paid_at": paid_ts})
            await dispatch_merchant_webhook(db, inv_d)
            await db.commit()
            return web.json_response({"ok": True, "status": "PAID", "redirect_url": inv["redirect_url"] or "/success"})

        # Store submitted TrxID on PENDING invoice so if SMS arrives 2 seconds later, it auto-completes!
        await db.execute(
            "UPDATE invoices SET method = ?, trx_id = ?, sender_phone = ? WHERE id = ?",
            (method, trx_id.upper(), sender_phone, inv_id),
        )
        await db.commit()
        return web.json_response({
            "ok": True,
            "status": "PENDING",
            "message": "TrxID recorded! Waiting for merchant Android SMS Bridge confirmation...",
        })


async def handle_api_verify_invoice(request: web.Request) -> web.Response:
    """Server-to-server verification (`POST /api/v1/invoices/verify` & UddoktaPay `/api/verify-payment`)."""
    body = await request.json()
    inv_id = (body.get("invoice_id") or "").strip()
    async with aiosqlite.connect(GATEWAY_DB) as db:
        db.row_factory = aiosqlite.Row
        inv = await (await db.execute("SELECT * FROM invoices WHERE id = ?", (inv_id,))).fetchone()
        if not inv:
            return web.json_response({"ok": False, "status": "ERROR", "message": "Invoice not found"}, status=404)
        st = "COMPLETED" if inv["status"] == "PAID" else inv["status"]
        return web.json_response({
            "ok": True,
            "status": st,
            "invoice_id": inv["id"],
            "order_id": inv["order_id"],
            "amount": inv["amount_bdt"],
            "amount_usd": inv["amount_usd"],
            "currency": inv["currency"],
            "payment_method": inv["method"],
            "transaction_id": inv["trx_id"],
            "sender_number": inv["sender_phone"],
            "metadata": json.loads(inv["metadata_json"] or "{}"),
        })


async def handle_incoming_sms_bridge(request: web.Request) -> web.Response:
    """
    Receives real-time SMS notifications from Merchant Android Phones AND Owner's SaaS Auto-Billing Phone!
    Endpoint: `POST /api/v1/sms/incoming`
    """
    try:
        if request.content_type == "application/json":
            body = await request.json()
        else:
            post = await request.post()
            body = dict(post)
    except Exception:
        return web.json_response({"ok": False, "error": "Invalid payload"}, status=400)

    device_key = (body.get("device_key") or body.get("key") or request.headers.get("X-Device-Key") or "").strip()
    sender = (body.get("sender") or body.get("from") or "MFS").strip()
    message = (body.get("message") or body.get("text") or body.get("body") or "").strip()
    battery = int(body.get("battery") or 100)

    if not device_key or not message:
        return web.json_response({"ok": False, "error": "device_key and message required"}, status=400)

    parsed = parse_bd_payment_sms(sender, message)
    if not parsed:
        return web.json_response({"ok": True, "ignored": True, "reason": "Not a recognized payment SMS"})

    async with aiosqlite.connect(GATEWAY_DB) as db:
        db.row_factory = aiosqlite.Row
        owner_key = await get_setting(db, "owner_sms_key", OWNER_SMS_BRIDGE_KEY)

        # Case 1: Owner's Own SaaS Subscription Auto-Billing Phone (`sob auto hobe`!)
        if hmac.compare_digest(device_key, owner_key):
            sms_id = "sms_" + secrets.token_hex(6)
            try:
                await db.execute(
                    """
                    INSERT INTO sms_pool (id, merchant_id, is_owner, sender, trx_id, amount, from_phone, raw_text, created_at)
                    VALUES (?, 'OWNER', 1, ?, ?, ?, ?, ?, ?)
                    """,
                    (sms_id, parsed["method"], parsed["trx_id"], parsed["amount"], parsed["from_phone"], message, now_str()),
                )
            except aiosqlite.IntegrityError:
                return web.json_response({"ok": True, "duplicate": True})

            # Auto-match waiting SaaS subscription invoice!
            sub_inv = await (
                await db.execute(
                    "SELECT * FROM invoices WHERE is_saas_sub = 1 AND status = 'PENDING' AND trx_id = ?",
                    (parsed["trx_id"],),
                )
            ).fetchone()
            matched_id = ""
            if sub_inv and parsed["amount"] + 1.0 >= float(sub_inv["amount_bdt"]):
                matched_id = sub_inv["id"]
                await db.execute("UPDATE invoices SET status = 'PAID', paid_at = ? WHERE id = ?", (now_str(), matched_id))
                await db.execute("UPDATE sms_pool SET matched_invoice_id = ? WHERE id = ?", (matched_id, sms_id))
                await activate_merchant_plan(db, sub_inv["merchant_id"], sub_inv["target_plan_id"], "OWNER-SMS-AUTO")
                await send_telegram_alert(db, f"✅ Owner SMS Auto-Activated SaaS Invoice {matched_id} (৳{parsed['amount']}, TrxID {parsed['trx_id']})")
            await db.commit()
            return web.json_response({"ok": True, "role": "owner", "parsed": parsed, "matched_invoice": matched_id})

        # Case 2: Merchant's Paired Android Device
        dev = await (await db.execute("SELECT * FROM devices WHERE pair_key = ? AND is_owner = 0", (device_key,))).fetchone()
        if not dev:
            return web.json_response({"ok": False, "error": "Invalid device_key"}, status=401)

        mid = dev["merchant_id"]
        await db.execute("UPDATE devices SET battery = ?, last_sync = ? WHERE id = ?", (battery, now_str(), dev["id"]))

        sms_id = "sms_" + secrets.token_hex(6)
        try:
            await db.execute(
                """
                INSERT INTO sms_pool (id, merchant_id, is_owner, sender, trx_id, amount, from_phone, raw_text, created_at)
                VALUES (?, ?, 0, ?, ?, ?, ?, ?, ?)
                """,
                (sms_id, mid, parsed["method"], parsed["trx_id"], parsed["amount"], parsed["from_phone"], message, now_str()),
            )
        except aiosqlite.IntegrityError:
            return web.json_response({"ok": True, "duplicate": True})

        # Auto-match any PENDING customer invoice that already submitted this TrxID!
        inv = await (
            await db.execute(
                "SELECT * FROM invoices WHERE merchant_id = ? AND is_saas_sub = 0 AND status = 'PENDING' AND trx_id = ?",
                (mid, parsed["trx_id"]),
            )
        ).fetchone()
        matched_id = ""
        if inv and parsed["amount"] + 1.0 >= float(inv["amount_bdt"]):
            matched_id = inv["id"]
            paid_ts = now_str()
            await db.execute(
                "UPDATE invoices SET status = 'PAID', method = ?, sender_phone = ?, paid_at = ? WHERE id = ?",
                (parsed["method"], parsed["from_phone"] or inv["sender_phone"], paid_ts, matched_id),
            )
            await db.execute("UPDATE sms_pool SET matched_invoice_id = ? WHERE id = ?", (matched_id, sms_id))
            await db.execute("UPDATE merchants SET tx_used = tx_used + 1 WHERE id = ?", (mid,))
            inv_d = dict(inv)
            inv_d.update({"status": "PAID", "method": parsed["method"], "paid_at": paid_ts})
            await dispatch_merchant_webhook(db, inv_d)

        await db.commit()
        return web.json_response({"ok": True, "parsed": parsed, "matched_invoice": matched_id})


# ==============================================================================
# 7. BUILT-IN LIVE CHAT & HIDDEN /super-vault OWNER API
# ==============================================================================

async def handle_chat_api(request: web.Request) -> web.Response:
    if request.method == "GET":
        sid = request.query.get("session_id", "public")
        async with aiosqlite.connect(GATEWAY_DB) as db:
            db.row_factory = aiosqlite.Row
            rows = await (await db.execute("SELECT * FROM chat_messages WHERE session_id IN (?, 'broadcast') ORDER BY created_at ASC LIMIT 80", (sid,))).fetchall()
            return web.json_response({"ok": True, "messages": [dict(r) for r in rows]})

    body = await request.json()
    sid = (body.get("session_id") or "public").strip()
    msg = (body.get("message") or "").strip()
    if not msg:
        return web.json_response({"ok": False, "error": "Empty message"}, status=400)
    async with aiosqlite.connect(GATEWAY_DB) as db:
        await db.execute(
            "INSERT INTO chat_messages (id, session_id, sender, author, message, created_at) VALUES (?,?,?,?,?,?)",
            ("c_" + secrets.token_hex(5), sid, "visitor", "Visitor / Merchant", msg[:800], now_str()),
        )
        await send_telegram_alert(db, f"💬 Live Chat ({sid}): {msg[:300]}")
        await db.commit()
    return web.json_response({"ok": True})


async def handle_vault_login(request: web.Request) -> web.Response:
    body = await request.json()
    u = (body.get("username") or "").strip()
    p = body.get("password") or ""
    if hmac.compare_digest(u, OWNER_USERNAME) and hmac.compare_digest(p, OWNER_PASSWORD):
        resp = web.json_response({"ok": True})
        resp.set_cookie(VAULT_COOKIE, sign_token({"role": "super_vault"}), httponly=True, samesite="Lax", path="/")
        return resp
    return web.json_response({"ok": False, "error": "Invalid Super Vault credentials"}, status=401)


async def handle_vault_action(request: web.Request) -> web.Response:
    if not is_vault_authed(request):
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    body = await request.json()
    action = body.get("action")

    async with aiosqlite.connect(GATEWAY_DB) as db:
        if action == "logout":
            resp = web.json_response({"ok": True})
            resp.del_cookie(VAULT_COOKIE, path="/")
            return resp

        if action == "save_owner_wallets":
            await set_setting(db, "owner_wallets", json.dumps(body.get("wallets") or DEFAULT_OWNER_WALLETS))
            await log_audit(db, "OWNER", "Updated Owner SaaS Auto-Billing Wallets")
            await db.commit()
            return web.json_response({"ok": True})

        if action == "update_plan":
            await db.execute(
                "UPDATE plans SET price_bdt = ?, brand_limit = ?, device_limit = ?, tx_limit = ?, days = ? WHERE id = ?",
                (float(body["price_bdt"]), int(body["brand_limit"]), int(body["device_limit"]), int(body["tx_limit"]), int(body["days"]), body["plan_id"]),
            )
            await log_audit(db, "OWNER", f"Updated plan {body['plan_id']}")
            await db.commit()
            return web.json_response({"ok": True})

        if action == "merchant_status":
            mid = body["merchant_id"]
            st = body["status"]
            await db.execute("UPDATE merchants SET status = ? WHERE id = ?", (st, mid))
            await log_audit(db, "OWNER", f"Set merchant {mid} status -> {st}")
            await db.commit()
            return web.json_response({"ok": True})

        if action == "extend_merchant":
            mid = body["merchant_id"]
            add_days = int(body.get("days", 30))
            cur = await (await db.execute("SELECT expires_at FROM merchants WHERE id = ?", (mid,))).fetchone()
            if cur:
                base_dt = max(parse_utc(cur[0]), now_utc())
                await db.execute("UPDATE merchants SET expires_at = ? WHERE id = ?", (future_str(add_days, base_dt), mid))
                await log_audit(db, "OWNER", f"Extended merchant {mid} by +{add_days} days")
                await db.commit()
            return web.json_response({"ok": True})

        if action == "impersonate":
            mid = body["merchant_id"]
            resp = web.json_response({"ok": True})
            resp.set_cookie(MERCHANT_COOKIE, sign_token({"role": "merchant", "mid": mid}), httponly=True, samesite="Lax", path="/")
            return resp

        if action == "reply_chat":
            sid = body.get("session_id") or "public"
            msg = (body.get("message") or "").strip()
            if msg:
                await db.execute(
                    "INSERT INTO chat_messages (id, session_id, sender, author, message, created_at) VALUES (?,?,?,?,?,?)",
                    ("c_" + secrets.token_hex(5), sid, "admin", "AltaslabPay Support", msg, now_str()),
                )
                await db.commit()
            return web.json_response({"ok": True})

        if action == "save_platform_settings":
            for k in ("global_banner", "maintenance_mode", "apk_url", "tp_chat_provider", "tp_chat_id", "tg_bot_token", "tg_chat_id"):
                if k in body and body[k] is not None:
                    await set_setting(db, k, str(body[k]))
            if "legal_pages" in body and isinstance(body["legal_pages"], dict):
                await set_setting(db, "legal_pages", json.dumps(body["legal_pages"]))
            await log_audit(db, "OWNER", "Updated CMS / Live Chat / Platform settings")
            await db.commit()
            return web.json_response({"ok": True})

        if action == "add_blacklist":
            await db.execute(
                "INSERT INTO blacklist (id, item_type, value, reason, created_at) VALUES (?,?,?,?,?)",
                ("bl_" + secrets.token_hex(5), body.get("item_type", "Fraud"), body.get("value", "").strip(), body.get("reason", ""), now_str()),
            )
            await db.commit()
            return web.json_response({"ok": True})

        if action == "remove_blacklist":
            await db.execute("DELETE FROM blacklist WHERE id = ?", (body.get("id"),))
            await db.commit()
            return web.json_response({"ok": True})

    return web.json_response({"ok": False, "error": "Unknown vault action"}, status=400)


async def handle_vault_db_backup(request: web.Request) -> web.Response:
    if not is_vault_authed(request):
        return web.Response(status=401, text="Unauthorized")
    with open(GATEWAY_DB, "rb") as f:
        raw = f.read()
    return web.Response(
        body=raw,
        content_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="altaslabpay_backup.sqlite3"'},
    )


# ==============================================================================
# 8. PRODUCTION SPA SHELL (SERVES PUBLIC, /dashboard, /pay/*, AND HIDDEN VAULT)
# ==============================================================================

SPA_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en" class="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AltaslabPay — Non-Custodial BD MFS &amp; Web3 Payment Automation SaaS</title>
  <link rel="icon" type="image/webp" href="/logo.png" />
  <script src="https://cdn.tailwindcss.com/3.4.17"></script>
  <style>
    html, body { margin:0; padding:0; background:#050814; color:#f1f5f9; font-family:'Inter','Noto Sans Bengali',system-ui,sans-serif; overflow-x:hidden; }
    .glass-card { background:rgba(13,20,38,0.76); backdrop-filter:blur(18px); border:1px solid rgba(148,163,184,0.14); box-shadow:0 20px 50px rgba(2,6,23,0.65); }
    .brand-gradient-text { background:linear-gradient(135deg,#38bdf8 0%,#2dd4bf 48%,#34d399 78%,#fb7185 100%); -webkit-background-clip:text; -webkit-text-fill-color:transparent; }
    .brand-btn { background:linear-gradient(135deg,#2563eb 0%,#06b6d4 52%,#10b981 100%); transition:all .2s ease; }
    .brand-btn:hover { filter:brightness(1.1); transform:translateY(-1px); box-shadow:0 10px 26px rgba(6,182,212,0.3); }
    @keyframes pulseGlow { 0%,100%{opacity:.45;transform:scale(1);} 50%{opacity:.82;transform:scale(1.08);} }
    @keyframes slideUp { from{opacity:0;transform:translateY(14px);} to{opacity:1;transform:translateY(0);} }
    .animate-glow { animation:pulseGlow 7s ease-in-out infinite; }
    .animate-view { animation:slideUp .32s cubic-bezier(.16,1,.3,1) forwards; }
    .glass-hover { transition:all .24s ease; }
    .glass-hover:hover { transform:translateY(-4px); border-color:rgba(6,182,212,.45); box-shadow:0 24px 60px rgba(6,182,212,.15); }
    .grid-bg { background-image:linear-gradient(to right,rgba(56,189,248,0.04) 1px,transparent 1px),linear-gradient(to bottom,rgba(56,189,248,0.04) 1px,transparent 1px); background-size:38px 38px; }
  </style>
</head>
<body class="min-h-screen grid-bg relative">
  <div class="pointer-events-none fixed inset-0 overflow-hidden z-0">
    <div class="animate-glow absolute -top-28 -left-24 w-96 h-96 rounded-full bg-blue-600/20 blur-3xl"></div>
    <div class="animate-glow absolute top-1/4 -right-24 w-96 h-96 rounded-full bg-emerald-500/15 blur-3xl" style="animation-delay:2s"></div>
    <div class="animate-glow absolute bottom-0 left-1/3 w-80 h-80 rounded-full bg-rose-500/10 blur-3xl" style="animation-delay:4s"></div>
  </div>
  <div id="bannerBar" class="hidden bg-gradient-to-r from-blue-600/25 via-cyan-500/20 to-emerald-500/25 border-b border-cyan-400/20 px-4 py-2 text-center text-xs text-cyan-100"></div>
  <header id="topNav" class="border-b border-white/10 bg-slate-950/80 backdrop-blur-xl sticky top-0 z-30">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 py-3.5 flex items-center justify-between gap-3">
      <a href="/" onclick="return go('/')" class="flex items-center gap-3">
        <img src="/logo.png" alt="AltaslabPay" class="w-10 h-10 rounded-xl border border-cyan-400/30 shadow-lg" />
        <div>
          <span class="text-xl font-extrabold text-white">Altaslab<span class="brand-gradient-text">Pay</span></span>
          <span class="ml-1.5 text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">Non-Custodial</span>
        </div>
      </a>
      <nav class="hidden md:flex items-center gap-6 text-sm font-medium text-slate-300">
        <a href="/" onclick="return go('/')" class="hover:text-cyan-300" id="navHome">Home</a>
        <a href="/pricing" onclick="return go('/pricing')" class="hover:text-cyan-300" id="navPricing">Pricing</a>
        <a href="/docs" onclick="return go('/docs')" class="hover:text-cyan-300" id="navDocs">API Docs</a>
        <a href="/disclaimer" onclick="return go('/disclaimer')" class="hover:text-cyan-300" id="navDisc">Non-Custodial</a>
        <button type="button" onclick="openChat()" class="hover:text-emerald-300 flex items-center gap-1.5"><span class="w-2 h-2 rounded-full bg-emerald-400"></span><span>Live Chat</span></button>
      </nav>
      <div class="flex items-center gap-2">
        <button type="button" onclick="toggleLang()" class="px-3 py-1.5 rounded-xl bg-slate-900 border border-cyan-500/30 text-xs font-bold text-cyan-200">🌐 <span id="langBtnTxt">EN | বাংলা</span></button>
        <div id="authBtns"></div>
      </div>
    </div>
  </header>

  <main id="viewRoot" class="max-w-7xl mx-auto px-4 sm:px-6 py-8 min-h-[75vh]"></main>

  <footer id="botFooter" class="border-t border-white/10 bg-slate-950/90 mt-12 py-10 px-4 text-xs text-slate-400">
    <div class="max-w-7xl mx-auto grid grid-cols-1 md:grid-cols-4 gap-6">
      <div>
        <div class="flex items-center gap-2.5 mb-2"><img src="/logo.png" class="w-8 h-8 rounded-lg" alt="Logo"/><span class="text-base font-extrabold text-white">AltaslabPay</span></div>
        <p>Independent Non-Custodial SaaS Payment Verification Bridge (Bangladesh). 0% custody of merchant funds.</p>
      </div>
      <div class="space-y-1.5">
        <div class="font-bold text-white uppercase">Platform</div>
        <div><a href="/pricing" onclick="return go('/pricing')" class="hover:text-cyan-300">Pricing (/pricing)</a></div>
        <div><a href="/docs" onclick="return go('/docs')" class="hover:text-cyan-300">API Docs (/docs)</a></div>
        <div><a href="/dashboard" onclick="return go('/dashboard')" class="hover:text-cyan-300">Merchant Panel (/dashboard)</a></div>
      </div>
      <div class="space-y-1.5">
        <div class="font-bold text-white uppercase">Legal &amp; Compliance</div>
        <div><a href="/terms" onclick="return go('/terms')" class="hover:text-cyan-300">Terms of Service (/terms)</a></div>
        <div><a href="/privacy-policy" onclick="return go('/privacy-policy')" class="hover:text-cyan-300">Privacy Policy (/privacy-policy)</a></div>
        <div><a href="/disclaimer" onclick="return go('/disclaimer')" class="hover:text-cyan-300">Disclaimer (/disclaimer)</a></div>
        <div><a href="/refund-policy" onclick="return go('/refund-policy')" class="hover:text-cyan-300">Refund Policy (/refund-policy)</a></div>
        <div><a href="/acceptable-use" onclick="return go('/acceptable-use')" class="hover:text-cyan-300">Acceptable Use (/acceptable-use)</a></div>
      </div>
      <div class="space-y-1.5">
        <div class="font-bold text-white uppercase">Privacy &amp; Support</div>
        <div><a href="/data-deletion" onclick="return go('/data-deletion')" class="hover:text-cyan-300">Instant Data Deletion (/data-deletion)</a></div>
        <div><a href="/about" onclick="return go('/about')" class="hover:text-cyan-300">About Us (/about)</a></div>
        <div><a href="/contact" onclick="return go('/contact')" class="hover:text-cyan-300">Contact (/contact)</a></div>
        <button type="button" onclick="openChat()" class="mt-2 px-4 py-2 rounded-xl brand-btn text-white font-bold">💬 24/7 Free Live Chat</button>
      </div>
    </div>
  </footer>

  <!-- Built-in Real-Time Live Chat Drawer -->
  <div class="fixed bottom-5 right-5 z-50">
    <div id="chatBox" class="hidden mb-3 w-80 sm:w-96 glass-card rounded-2xl overflow-hidden border border-cyan-500/30">
      <div class="p-3 bg-gradient-to-r from-blue-600 to-emerald-600 flex justify-between items-center text-white text-xs font-bold">
        <span>💬 AltaslabPay 24/7 Live Chat</span>
        <button type="button" onclick="document.getElementById('chatBox').classList.add('hidden')">✕</button>
      </div>
      <div id="chatList" class="h-60 overflow-y-auto p-3 space-y-2 bg-slate-950/90 text-xs"></div>
      <form onsubmit="sendChat(event)" class="p-2 bg-slate-900 flex gap-2">
        <input id="chatInp" type="text" required placeholder="Write message..." class="flex-1 bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-xs text-white" />
        <button type="submit" class="px-3 py-2 rounded-xl brand-btn text-white text-xs font-bold">Send</button>
      </form>
    </div>
    <button type="button" onclick="openChat()" class="px-4 py-3 rounded-full brand-btn text-white font-bold text-xs shadow-xl">💬 Live Chat</button>
  </div>

  <div id="toastBox" class="fixed top-16 right-4 z-50 space-y-2"></div>

  <script>
    const IS_VAULT_ROUTE = __IS_VAULT_BOOL__;
    let APP = { lang: "en", tab: "overview", vtab: "kpis", data: null, chatSid: localStorage.getItem("alp_csid") || ("cs_" + Math.random().toString(36).slice(2, 10)) };
    localStorage.setItem("alp_csid", APP.chatSid);

    function esc(s) { return String(s == null ? "" : s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }
    function toast(m, err) {
      const d = document.createElement("div");
      d.className = "px-4 py-2.5 rounded-xl border text-xs font-bold shadow-xl " + (err ? "bg-rose-950 border-rose-500/50 text-rose-200" : "bg-slate-900 border-emerald-500/50 text-emerald-200");
      d.textContent = m;
      document.getElementById("toastBox").appendChild(d);
      setTimeout(() => d.remove(), 3200);
    }

    async function api(url, payload) {
      const res = await fetch(url, payload ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) } : undefined);
      return await res.json();
    }

    function toggleLang() {
      APP.lang = APP.lang === "en" ? "bn" : "en";
      render();
    }

    function go(path) {
      history.pushState({}, "", path);
      render();
      return false;
    }

    window.addEventListener("popstate", render);

    async function boot() {
      APP.data = await api("/api/bootstrap");
      if (APP.data.third_party_chat && APP.data.third_party_chat.enabled && APP.data.third_party_chat.widget_id && !window.__tpLoaded) {
        window.__tpLoaded = true;
        if (APP.data.third_party_chat.provider === "Crisp.chat") {
          window.$crisp = []; window.CRISP_WEBSITE_ID = APP.data.third_party_chat.widget_id;
          const s = document.createElement("script"); s.src = "https://client.crisp.chat/l.js"; s.async = 1; document.head.appendChild(s);
        } else if (APP.data.third_party_chat.provider === "Tawk.to") {
          const s = document.createElement("script"); s.async = true;
          s.src = "https://embed.tawk.to/" + APP.data.third_party_chat.widget_id;
          s.charset = "UTF-8"; s.setAttribute("crossorigin", "*"); document.head.appendChild(s);
        }
      }
      render();
    }

    async function render() {
      if (!APP.data) return;
      const p = location.pathname;
      const bn = APP.lang === "bn";
      const d = APP.data;

      const banner = document.getElementById("bannerBar");
      if (d.global_banner && !IS_VAULT_ROUTE) { banner.textContent = d.global_banner; banner.classList.remove("hidden"); }
      else banner.classList.add("hidden");

      const isolated = IS_VAULT_ROUTE || p.startsWith("/pay/");
      document.getElementById("topNav").classList.toggle("hidden", isolated);
      document.getElementById("botFooter").classList.toggle("hidden", isolated);

      document.getElementById("authBtns").innerHTML = d.merchant
        ? `<a href="/dashboard" onclick="return go('/dashboard')" class="px-3.5 py-1.5 rounded-xl brand-btn text-white text-xs font-bold">${bn ? "ড্যাশবোর্ড" : "Dashboard"}</a>`
        : `<a href="/login" onclick="return go('/login')" class="px-3 py-1.5 rounded-xl bg-slate-900 border border-white/10 text-xs font-bold text-slate-200 mr-1">${bn ? "লগইন" : "Login"}</a>
           <a href="/register" onclick="return go('/register')" class="px-3.5 py-1.5 rounded-xl brand-btn text-white text-xs font-bold">${bn ? "ফ্রি ট্রায়াল" : "Start Free"}</a>`;

      const root = document.getElementById("viewRoot");

      if (p.startsWith("/pay/")) {
        const invId = p.split("/pay/")[1];
        const res = await api("/api/v1/checkout/" + encodeURIComponent(invId));
        if (!res.ok) { root.innerHTML = `<div class="glass-card rounded-3xl p-8 max-w-md mx-auto text-center">Invoice Not Found</div>`; return; }
        const inv = res.invoice;
        const ws = res.wallets || [];
        root.innerHTML = `
          <div class="max-w-md mx-auto glass-card rounded-3xl p-6 border border-cyan-400/30 my-8">
            <div class="flex items-center justify-between pb-4 mb-4 border-b border-white/10">
              <div class="flex items-center gap-3"><img src="/logo.png" class="w-10 h-10 rounded-xl"/><div><div class="font-extrabold text-white">${esc(res.brand_name)}</div><div class="text-xs text-slate-400 font-mono">${esc(inv.id)}</div></div></div>
              <div class="text-right"><div class="text-xl font-black text-emerald-400">৳${inv.amount_bdt}</div><div class="text-[11px] text-slate-400">$${inv.amount_usd} USDT</div></div>
            </div>
            <form onsubmit="submitPay(event, '${esc(inv.id)}')" class="space-y-3 text-xs">
              <label class="block text-slate-300 font-bold">Select Merchant Wallet</label>
              <select id="payMethodSel" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-cyan-200 font-mono">
                ${ws.map(w => `<option value="${esc(w.method)}">${esc(w.method)} (${esc(w.wallet_type)}) — ${esc(w.account)}</option>`).join("")}
              </select>
              <input id="paySenderInp" type="text" placeholder="Sender Phone (optional)" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white" />
              <input id="payTrxInp" type="text" required placeholder="Enter TrxID or 0x... Blockchain Hash" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white font-mono" />
              <button type="submit" class="w-full py-3 rounded-xl brand-btn text-white font-extrabold">Verify Payment Instantly →</button>
            </form>
          </div>`;
        return;
      }

      if (IS_VAULT_ROUTE) {
        if (!d.vault_authed) {
          root.innerHTML = `
            <div class="max-w-sm mx-auto glass-card rounded-3xl p-7 border border-rose-500/35 my-16">
              <h1 class="text-lg font-black text-white mb-4">🔒 Hidden Owner Super Vault</h1>
              <form onsubmit="vaultLogin(event)" class="space-y-3 text-xs">
                <input id="vu" type="text" required placeholder="Owner Username" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white" />
                <input id="vp" type="password" required placeholder="Owner Password" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white" />
                <button class="w-full py-3 rounded-xl bg-rose-600 text-white font-extrabold">Unlock Vault →</button>
              </form>
            </div>`;
          return;
        }
        const v = d.vault;
        root.innerHTML = `
          <div class="space-y-6">
            <div class="p-4 rounded-2xl bg-rose-950/30 border border-rose-500/30 flex flex-wrap justify-between items-center gap-3">
              <div><div class="text-xs font-mono text-rose-300">HIDDEN OWNER CONSOLE</div><h1 class="text-xl font-black text-white">SaaS Revenue: ৳${v.saas_revenue_bdt} • Merchants: ${v.merchants.length}</h1><div class="text-[11px] text-cyan-300 font-mono">Owner SMS Bridge Key: ${esc(v.owner_sms_key)}</div></div>
              <div class="flex gap-2">
                <a href="/api/vault/backup.db" class="px-3 py-2 rounded-xl bg-slate-900 border border-cyan-500/30 text-cyan-300 text-xs font-bold">⬇ SQLite Backup</a>
                <button onclick="vaultLogout()" class="px-3 py-2 rounded-xl bg-rose-600 text-white text-xs font-bold">Lock Vault</button>
              </div>
            </div>
            <div class="glass-card rounded-3xl p-6 text-xs space-y-3">
              <h3 class="text-base font-extrabold text-white">Your SaaS Auto-Billing Wallets (bKash, Nagad, Rocket, Upay, Bank)</h3>
              ${d.owner_wallets.map((w, i) => `
                <div class="grid grid-cols-1 sm:grid-cols-3 gap-2 items-center">
                  <span class="font-bold text-white">${esc(w.method)} (${esc(w.type)})</span>
                  <input id="ow_${i}" value="${esc(w.account)}" class="bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-cyan-200 font-mono" />
                  <label class="flex items-center gap-2"><input id="owa_${i}" type="checkbox" ${w.active ? "checked" : ""}/> Active</label>
                </div>`).join("")}
              <button onclick="saveOwnerWallets()" class="px-4 py-2 rounded-xl brand-btn text-white font-bold">Save Owner Wallets</button>
            </div>
            <div class="glass-card rounded-3xl p-6 text-xs space-y-3">
              <h3 class="text-base font-extrabold text-white">Merchants (${v.merchants.length})</h3>
              ${v.merchants.map(m => `
                <div class="p-3 rounded-xl bg-slate-950 border border-white/10 flex flex-wrap justify-between items-center gap-2">
                  <div><strong>${esc(m.name)}</strong> (${esc(m.email)}) — <span class="text-cyan-300">${esc(m.plan_name)} (${m.expires_in_days}d)</span> • ${m.used_free_trial ? "<span class='text-amber-300'>Trial Used (No Refund)</span>" : "<span class='text-emerald-300'>Direct Paid (3d Refund Eligible)</span>"}</div>
                  <div class="space-x-1.5">
                    <button onclick="vaultAct({action:'impersonate',merchant_id:'${m.id}'}, '/dashboard')" class="px-2.5 py-1 rounded bg-cyan-500/20 text-cyan-300 font-bold">Impersonate</button>
                    <button onclick="vaultAct({action:'extend_merchant',merchant_id:'${m.id}',days:30})" class="px-2.5 py-1 rounded bg-emerald-500/20 text-emerald-300 font-bold">+30d</button>
                    <button onclick="vaultAct({action:'merchant_status',merchant_id:'${m.id}',status:'${m.status==='active'?'suspended':'active'}'})" class="px-2.5 py-1 rounded bg-rose-500/20 text-rose-300 font-bold">${m.status==='active'?'Suspend':'Activate'}</button>
                  </div>
                </div>`).join("")}
            </div>

            <div class="grid grid-cols-1 lg:grid-cols-2 gap-6 text-xs">
              <div class="glass-card rounded-3xl p-6 space-y-3">
                <h3 class="text-base font-extrabold text-white">Live Plans Editor (৳0 Trial • ৳150 • ৳750 • ৳1500)</h3>
                ${d.plans.map(pl => `
                  <div class="p-3 rounded-xl bg-slate-950 border border-white/10 grid grid-cols-5 gap-2 items-center">
                    <span class="font-bold text-white">${esc(pl.name)}</span>
                    <input id="plp_${pl.id}" type="number" value="${pl.price_bdt}" class="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 text-white" title="Price BDT"/>
                    <input id="plb_${pl.id}" type="number" value="${pl.brand_limit}" class="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 text-white" title="Brands"/>
                    <input id="pld_${pl.id}" type="number" value="${pl.device_limit}" class="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 text-white" title="Devices"/>
                    <button onclick="vaultSavePlan('${pl.id}', ${pl.days}, ${pl.tx_limit})" class="px-2.5 py-1 rounded-lg brand-btn text-white font-bold">Save</button>
                  </div>`).join("")}
              </div>

              <div class="glass-card rounded-3xl p-6 space-y-3">
                <h3 class="text-base font-extrabold text-white">Built-in Live Chat Inbox &amp; Tawk.to / Crisp</h3>
                <div class="max-h-44 overflow-y-auto space-y-1.5 p-2.5 rounded-xl bg-slate-950 border border-white/10">
                  ${v.chats.map(c => `<div class="p-2 rounded-lg ${c.sender==='admin'?'bg-cyan-500/15 ml-6':'bg-slate-800 mr-6'}"><div class="text-[10px] text-cyan-300 font-bold">${esc(c.author)} (${esc(c.session_id)})</div><div>${esc(c.message)}</div></div>`).join("")}
                </div>
                <form onsubmit="vaultReplyChat(event)" class="flex gap-2">
                  <input id="vChatSid" placeholder="session_id (or broadcast)" value="${v.chats.length ? esc(v.chats[v.chats.length-1].session_id) : 'broadcast'}" class="w-32 bg-slate-950 border border-slate-700 rounded-xl px-2.5 py-2 text-cyan-300 font-mono"/>
                  <input id="vChatMsg" required placeholder="Reply to Live Chat..." class="flex-1 bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-white"/>
                  <button class="px-3.5 py-2 rounded-xl brand-btn text-white font-bold">Reply</button>
                </form>
                <div class="grid grid-cols-3 gap-2 pt-2 border-t border-white/10">
                  <select id="vTpProv" class="bg-slate-950 border border-slate-700 rounded-xl px-2 py-2 text-white">
                    <option value="Tawk.to" ${d.third_party_chat.provider==='Tawk.to'?'selected':''}>Tawk.to</option>
                    <option value="Crisp.chat" ${d.third_party_chat.provider==='Crisp.chat'?'selected':''}>Crisp.chat</option>
                  </select>
                  <input id="vTpId" value="${esc(d.third_party_chat.widget_id)}" placeholder="Tawk/Crisp ID" class="bg-slate-950 border border-slate-700 rounded-xl px-2.5 py-2 text-white font-mono"/>
                  <button onclick="vaultAct({action:'save_platform_settings',tp_chat_provider:document.getElementById('vTpProv').value,tp_chat_id:document.getElementById('vTpId').value})" class="px-3 py-2 rounded-xl bg-slate-800 hover:bg-cyan-600 text-white font-bold">Save Widget</button>
                </div>
              </div>
            </div>
          </div>`;
        return;
      }

      if (d.legal_pages[p]) {
        const pg = d.legal_pages[p];
        root.innerHTML = `<div class="max-w-3xl mx-auto glass-card rounded-3xl p-8"><span class="px-3 py-1 rounded-full bg-cyan-500/15 text-cyan-300 text-xs font-bold">${esc(pg.badge)}</span><h1 class="text-2xl font-black text-white mt-3 mb-4">${esc(bn ? pg.titleBn : pg.title)}</h1><div class="text-sm text-slate-300 leading-relaxed space-y-3">${pg.content}</div></div>`;
        return;
      }

      if (p === "/login" || p === "/register") {
        const reg = p === "/register";
        root.innerHTML = `
          <div class="max-w-md mx-auto glass-card rounded-3xl p-7">
            <h1 class="text-xl font-black text-white mb-4">${reg ? "Create Merchant Account" : "Merchant Sign In"}</h1>
            <form onsubmit="submitAuth(event, ${reg})" class="space-y-3 text-xs">
              ${reg ? `<input id="aname" required placeholder="Store / Brand Name" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white"/>` : ""}
              <input id="aemail" type="email" required placeholder="Email Address" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white"/>
              <input id="apass" type="password" required placeholder="Password" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white"/>
              ${reg ? `<select id="amode" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white"><option value="trial">Start 3-Day Free Trial (৳0 — 1 Brand, 1 Device, 50 Tx; No Refund on upgrade)</option><option value="direct">Skip Trial — Buy Direct (3-Day Refund Protected)</option></select>` : ""}
              <button class="w-full py-3 rounded-xl brand-btn text-white font-extrabold">${reg ? "Create Account Instantly →" : "Sign In →"}</button>
            </form>
          </div>`;
        return;
      }

      if (p === "/dashboard") {
        if (!d.merchant) { go("/login"); return; }
        const mb = d.merchant;
        const prof = mb.profile;
        const b0 = mb.brands[0] || {};
        root.innerHTML = `
          <div class="space-y-6">
            <div class="flex flex-wrap justify-between items-center gap-3">
              <div><div class="text-xs text-cyan-300 font-mono">/dashboard • ${esc(prof.plan_name)} (${prof.expires_in_days}d left)</div><h1 class="text-2xl font-black text-white">${esc(prof.name)}</h1></div>
              <div class="flex gap-2">
                <a href="/api/merchant/export.csv" class="px-3 py-2 rounded-xl bg-slate-900 border border-white/15 text-xs font-bold text-slate-200">⬇ CSV</a>
                <button onclick="mLogout()" class="px-3 py-2 rounded-xl bg-rose-500/20 text-rose-300 text-xs font-bold">Logout</button>
              </div>
            </div>
            <div class="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
              <div class="glass-card rounded-2xl p-5"><div class="text-slate-400">API Key (${esc(b0.name)})</div><code class="text-cyan-300 font-mono block mt-1 break-all">${esc(b0.api_key)}</code></div>
              <div class="glass-card rounded-2xl p-5"><div class="text-slate-400">Quotas</div><div class="text-white font-bold mt-1">Brands: ${mb.brands.length}/${prof.brand_limit>=999?'∞':prof.brand_limit} • Devices: ${mb.devices.length}/${prof.device_limit>=999?'∞':prof.device_limit} • Tx: ${prof.tx_used}/${prof.tx_limit<0?'∞':prof.tx_limit}</div></div>
              <div class="glass-card rounded-2xl p-5"><div class="text-slate-400">Refund Rule Status</div><div class="font-bold mt-1 ${prof.used_free_trial?'text-amber-300':'text-emerald-300'}">${prof.used_free_trial ? 'Free Trial Used (Non-Refundable)' : 'Direct Plan (3-Day Refund Protected)'}</div></div>
            </div>
            <div class="grid grid-cols-1 lg:grid-cols-2 gap-6 text-xs">
              <div class="glass-card rounded-3xl p-6 space-y-3">
                <h3 class="text-base font-extrabold text-white">Add Payment Wallet (All BD + All Crypto + Custom)</h3>
                <form onsubmit="mAddWallet(event)" class="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  <select id="wm" class="bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-white">
                    <option value="bKash|BD">bKash</option><option value="Nagad|BD">Nagad</option><option value="Rocket|BD">Rocket</option><option value="Upay|BD">Upay</option><option value="CellFin|BD">CellFin</option><option value="Bank|BD">BD Bank</option><option value="USDT BEP20|CRYPTO">USDT BEP20</option><option value="USDT TRC20|CRYPTO">USDT TRC20</option><option value="USDT Polygon|CRYPTO">USDT Polygon</option><option value="Binance Pay|CRYPTO">Binance Pay</option><option value="Custom Wallet|BD">Custom Wallet</option>
                  </select>
                  <input id="wa" required placeholder="Number or 0x/T... Address" class="bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-white"/>
                  <button class="px-4 py-2 rounded-xl brand-btn text-white font-bold">+ Add Wallet</button>
                </form>
                <div class="space-y-2">${mb.wallets.map(w => `<div class="p-2.5 rounded-xl bg-slate-950 border border-white/10 flex justify-between"><span><strong>${esc(w.method)}</strong> — <code>${esc(w.account)}</code></span><button onclick="mAct({action:'delete_wallet',wallet_id:'${w.id}'})" class="text-rose-400">✕</button></div>`).join("")}</div>
              </div>
              <div class="glass-card rounded-3xl p-6 space-y-3">
                <h3 class="text-base font-extrabold text-white">Android SMS Devices &amp; Hosted Payment Links</h3>
                <div class="flex gap-2">
                  <button onclick="mAct({action:'pair_device'})" class="px-3.5 py-2 rounded-xl brand-btn text-white font-bold">+ Pair Android Phone</button>
                  <button onclick="mCreateInv()" class="px-3.5 py-2 rounded-xl bg-slate-900 border border-cyan-500/30 text-cyan-300 font-bold">+ Create Payment Link</button>
                </div>
                <div class="space-y-1.5">${mb.devices.map(dv => `<div class="p-2.5 rounded-xl bg-slate-950 border border-emerald-500/30 font-mono">📱 ${esc(dv.name)} — Key: <strong class="text-cyan-300">${esc(dv.pair_key)}</strong> (${dv.battery}%)</div>`).join("")}</div>
                <div class="space-y-1.5">${mb.invoices.slice(0,6).map(iv => `<div class="p-2.5 rounded-xl bg-slate-950 border border-white/10 flex justify-between"><span><code>${esc(iv.id)}</code> • ৳${iv.amount_bdt} • <strong>${esc(iv.status)}</strong></span><a href="/pay/${iv.id}" onclick="return go('/pay/${iv.id}')" class="text-cyan-300">Open →</a></div>`).join("")}</div>
              </div>
            </div>
            <div class="glass-card rounded-3xl p-6 space-y-3 text-xs">
              <h3 class="text-base font-extrabold text-white">Automated SaaS Plan Upgrade (1M ৳150 • 6M ৳750 • 12M ৳1500)</h3>
              <form onsubmit="mBuyPlan(event)" class="grid grid-cols-1 sm:grid-cols-4 gap-2">
                <select id="spPlan" class="bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-white">
                  ${d.plans.filter(x => !x.is_trial).map(x => `<option value="${x.id}">${esc(x.name)} — ৳${x.price_bdt}</option>`).join("")}
                </select>
                <select id="spMethod" class="bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-cyan-200">
                  ${d.owner_wallets.map(ow => `<option value="${esc(ow.method)}">${esc(ow.method)} (${esc(ow.account)})</option>`).join("")}
                </select>
                <input id="spTrx" required placeholder="Your Payment TrxID" class="bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-white font-mono"/>
                <button class="px-4 py-2 rounded-xl brand-btn text-white font-bold">⚡ Auto-Verify Plan</button>
              </form>
            </div>
            <div class="glass-card rounded-3xl p-5 border border-rose-500/35 flex flex-wrap justify-between items-center gap-3 text-xs">
              <div><strong class="text-rose-300">Instant Self-Delete (/data-deletion):</strong> Permanently wipe your account, wallets, API keys &amp; logs immediately.</div>
              <button onclick="mSelfDelete()" class="px-4 py-2 rounded-xl bg-rose-600 text-white font-extrabold">🗑️ Instant Self-Delete</button>
            </div>
          </div>`;
        return;
      }

      if (p === "/docs") {
        root.innerHTML = `<div class="glass-card rounded-3xl p-8 space-y-4"><h1 class="text-2xl font-black text-white">AltaslabPay REST &amp; UddoktaPay-Compatible API (/docs)</h1><pre class="bg-slate-950 p-4 rounded-2xl text-xs text-cyan-200 font-mono overflow-x-auto">POST /api/v1/invoices/create  (Header: X-API-Key)\nPOST /api/v1/invoices/verify\nPOST /api/v1/sms/incoming     (Android SMS Forwarder JSON/Form)\nPOST /api/checkout-v2         (UddoktaPay Drop-in Compatible!)\nPOST /api/verify-payment      (UddoktaPay Drop-in Compatible!)</pre></div>`;
        return;
      }

      if (p === "/success" || p === "/failed" || p === "/cancel") {
        root.innerHTML = `<div class="max-w-md mx-auto glass-card rounded-3xl p-8 text-center my-12"><h1 class="text-2xl font-black text-white uppercase mb-2">Payment ${esc(p.slice(1))}</h1><a href="/" onclick="return go('/')" class="inline-block mt-4 px-5 py-2.5 rounded-xl brand-btn text-white text-xs font-bold">Return Home</a></div>`;
        return;
      }

      // Default Landing (/) or /pricing
      root.innerHTML = `
        <div class="space-y-12">
          ${p === "/" ? `
          <section class="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center pt-4">
            <div class="lg:col-span-7 space-y-5">
              <span class="px-3.5 py-1.5 rounded-full bg-cyan-500/15 border border-cyan-500/30 text-xs font-bold text-cyan-200">${bn ? "১০০% নন-কাস্টোডিয়াল • টাকা সরাসরি আপনার নিজের ওয়ালেটে" : "100% Non-Custodial • Direct Wallet-to-Wallet Settlement"}</span>
              <h1 class="text-3xl sm:text-5xl font-black text-white leading-tight">${bn ? "বিকাশ, নগদ, ব্যাংক ও ক্রিপ্টো" : "Auto-Verify BD MFS, Bank &"} <span class="brand-gradient-text">${bn ? "অটো-ভেরিফাই করুন ২৪/৭" : "Web3 Crypto Payments 24/7"}</span></h1>
              <p class="text-sm sm:text-base text-slate-300">${bn ? "আপনার নিজের bKash, Nagad, Rocket, Upay, CellFin, Bank এবং USDT/Binance ওয়ালেট যেকোনো বট, অ্যাপ বা ওয়েবসাইটে যুক্ত করুন। ০% কমিশন।" : "Connect your own bKash, Nagad, Rocket, Upay, CellFin, BD Bank & USDT/Binance wallets to any Telegram Bot, Website, WordPress store, or Android App with 0% commission."}</p>
              <div class="flex flex-wrap gap-3">
                <a href="/register" onclick="return go('/register')" class="px-6 py-3.5 rounded-2xl brand-btn text-white font-bold text-sm">🚀 ${bn ? "৩ দিনের ফ্রি ট্রায়াল (৳০)" : "Start 3-Day Free Trial (৳0)"}</a>
                <a href="/pricing" onclick="return go('/pricing')" class="px-5 py-3.5 rounded-2xl bg-slate-900 border border-cyan-500/30 text-cyan-200 font-bold text-sm">${bn ? "প্রাইসিং দেখুন" : "Buy Direct (3-Day Refund*)"}</a>
              </div>
            </div>
            <div class="lg:col-span-5 glass-card rounded-3xl p-6 border border-cyan-400/30 space-y-3.5 text-xs">
              <div class="flex items-center justify-between pb-3 border-b border-white/10">
                <div class="flex items-center gap-2.5"><img src="/logo.png" class="w-9 h-9 rounded-xl"/><div><div class="font-bold text-white">Interactive Checkout Simulator</div><div class="text-emerald-300 text-[11px]">● Try 1-Click Auto-Verification</div></div></div>
                <span class="px-2.5 py-1 rounded-lg bg-slate-950 border border-white/10 font-mono text-cyan-300">৳750.00</span>
              </div>
              <div class="grid grid-cols-4 gap-2">
                ${["bKash","Nagad","Rocket","USDT BEP20"].map(m => `<button type="button" onclick="APP.demoRail='${m}';APP.demoOk=false;render()" class="py-2 px-2 rounded-xl border font-bold ${(APP.demoRail||'bKash')===m?'border-cyan-400 bg-cyan-500/20 text-white':'border-white/10 bg-slate-950 text-slate-400'}">${m}</button>`).join("")}
              </div>
              <div class="p-3 rounded-2xl bg-slate-950/90 border border-white/10 flex justify-between items-center">
                <span class="text-slate-400">Sample TrxID:</span>
                <code class="text-cyan-300 font-mono">${(APP.demoRail||'bKash')==='USDT BEP20'?'0x94a8f1c7...e32b':'9HX7K2M4PQ'}</code>
              </div>
              ${APP.demoOk
                ? `<div class="p-3.5 rounded-2xl bg-emerald-500/15 border border-emerald-400/40 text-center space-y-1.5"><div class="font-extrabold text-emerald-300">✅ Auto-Verified in 0.68s! Webhook HTTP 200</div><button type="button" onclick="APP.demoOk=false;render()" class="text-cyan-300 underline">↻ Test Again</button></div>`
                : `<button type="button" onclick="APP.demoOk=true;render();toast('Simulated instant TrxID match!')" class="w-full py-3 rounded-2xl brand-btn text-white font-extrabold">⚡ Fill Sample TrxID &amp; Verify Instantly</button>`}
            </div>
          </section>

          <section class="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
            ${["bKash","Nagad","Rocket","Upay","CellFin","BD Banks","USDT BEP20","USDT TRC20","USDT Polygon","Binance Pay"].map(w => `<div class="glass-card glass-hover rounded-2xl p-3.5 font-bold text-white flex items-center gap-2"><span class="w-2.5 h-2.5 rounded-full bg-cyan-400"></span><span>${w}</span></div>`).join("")}
          </section>

          <section class="grid grid-cols-1 md:grid-cols-3 gap-5 text-xs">
            <div class="glass-card glass-hover rounded-3xl p-6"><div class="text-cyan-300 font-black text-base mb-1">01 • Direct to Your Wallet</div><p class="text-slate-400">Buyers pay your own bKash, Nagad, Rocket, Upay, Bank, or USDT address directly. ৳0 enters AltaslabPay.</p></div>
            <div class="glass-card glass-hover rounded-3xl p-6"><div class="text-emerald-300 font-black text-base mb-1">02 • Android SMS &amp; Web3 RPC</div><p class="text-slate-400">Your paired Android phone forwards MFS/Bank SMS metadata while BSC, TRON &amp; Polygon verify USDT hashes on-chain.</p></div>
            <div class="glass-card glass-hover rounded-3xl p-6"><div class="text-rose-300 font-black text-base mb-1">03 • Instant Signed Webhook</div><p class="text-slate-400">Unlocks orders 24/7 across Telegram Bots, WordPress/WooCommerce, Laravel, and Android apps (+ UddoktaPay drop-in API).</p></div>
          </section>` : ""}

          <section>
            <h2 class="text-2xl sm:text-3xl font-black text-white text-center mb-2">${bn ? "সাবস্ক্রিপশন প্ল্যানসমূহ" : "Transparent Non-Custodial SaaS Plans"}</h2>
            <p class="text-center text-xs text-slate-400 mb-6">Direct Paid Plan (without Free Trial) = 3-Day Refund Guarantee • 3-Day Free Trial Used = No Refund on upgrade</p>
            <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
              ${d.plans.map(pl => `
                <div class="glass-card rounded-3xl p-6 flex flex-col justify-between ${pl.popular ? 'border-cyan-400/60' : ''}">
                  <div>
                    <span class="px-2.5 py-1 rounded-lg bg-cyan-500/15 text-cyan-300 text-[10px] font-bold">${esc(pl.badge)}</span>
                    <h3 class="text-lg font-extrabold text-white mt-2">${esc(bn ? pl.name_bn : pl.name)}</h3>
                    <div class="text-3xl font-black text-white my-3">৳${pl.price_bdt} <span class="text-xs font-normal text-slate-400">/ ${pl.days}d</span></div>
                    <p class="text-xs text-slate-400 mb-5">${esc(pl.note)}</p>
                  </div>
                  <a href="/register" onclick="return go('/register')" class="block text-center py-2.5 rounded-xl brand-btn text-white text-xs font-bold">Get Started →</a>
                </div>`).join("")}
            </div>
          </section>
        </div>`;
    }

    async function submitAuth(e, reg) {
      e.preventDefault();
      const url = reg ? "/api/auth/register" : "/api/auth/login";
      const payload = reg
        ? { name: document.getElementById("aname").value, email: document.getElementById("aemail").value, password: document.getElementById("apass").value, start_mode: document.getElementById("amode").value }
        : { email: document.getElementById("aemail").value, password: document.getElementById("apass").value };
      const r = await api(url, payload);
      if (!r.ok) return toast(r.error || "Failed", true);
      await boot();
      go("/dashboard");
    }

    async function mLogout() { await api("/api/auth/logout", {}); await boot(); go("/login"); }
    async function mAct(payload) { const r = await api("/api/merchant/action", payload); if (!r.ok) return toast(r.error, true); toast("Updated!"); await boot(); }
    async function mAddWallet(e) { e.preventDefault(); const [method, category] = document.getElementById("wm").value.split("|"); await mAct({ action: "add_wallet", method, category, account: document.getElementById("wa").value }); }
    async function mCreateInv() { const r = await api("/api/merchant/action", { action: "create_link", amount_bdt: 500 }); if (r.ok) { await boot(); go("/pay/" + r.invoice_id); } }
    async function mBuyPlan(e) { e.preventDefault(); const r = await api("/api/merchant/action", { action: "buy_saas_plan", plan_id: document.getElementById("spPlan").value, method: document.getElementById("spMethod").value, trx_id: document.getElementById("spTrx").value }); if (!r.ok) return toast(r.error, true); toast(r.message); await boot(); }
    async function mSelfDelete() { const r = await api("/api/merchant/action", { action: "instant_self_delete" }); if (r.ok) { toast("Account & data permanently deleted"); await boot(); go("/"); } }
    async function submitPay(e, invId) { e.preventDefault(); const r = await api("/api/v1/checkout/submit", { invoice_id: invId, method: document.getElementById("payMethodSel").value, sender_phone: document.getElementById("paySenderInp").value, trx_id: document.getElementById("payTrxInp").value }); if (!r.ok) return toast(r.error || "Not matched yet", true); toast(r.status === "PAID" ? "Verified!" : r.message); if (r.status === "PAID") go("/success"); }
    async function vaultLogin(e) { e.preventDefault(); const r = await api("/api/vault/login", { username: document.getElementById("vu").value, password: document.getElementById("vp").value }); if (!r.ok) return toast(r.error, true); await boot(); }
    async function vaultLogout() { await api("/api/vault/action", { action: "logout" }); await boot(); }
    async function vaultAct(payload, redir) { const r = await api("/api/vault/action", payload); if (!r.ok) return toast(r.error, true); await boot(); if (redir) go(redir); }
    async function vaultSavePlan(pid, days, txLim) {
      await vaultAct({
        action: "update_plan",
        plan_id: pid,
        price_bdt: document.getElementById("plp_" + pid).value,
        brand_limit: document.getElementById("plb_" + pid).value,
        device_limit: document.getElementById("pld_" + pid).value,
        days: days,
        tx_limit: txLim
      });
      toast("Plan updated!");
    }
    async function vaultReplyChat(e) {
      e.preventDefault();
      await vaultAct({ action: "reply_chat", session_id: document.getElementById("vChatSid").value, message: document.getElementById("vChatMsg").value });
      document.getElementById("vChatMsg").value = "";
      toast("Reply delivered!");
    }
    async function saveOwnerWallets() {
      const ws = APP.data.owner_wallets.map((w, i) => Object.assign({}, w, { account: document.getElementById("ow_" + i).value, active: document.getElementById("owa_" + i).checked }));
      await vaultAct({ action: "save_owner_wallets", wallets: ws });
      toast("Owner billing wallets saved!");
    }
    async function openChat() {
      document.getElementById("chatBox").classList.remove("hidden");
      const r = await api("/api/chat?session_id=" + encodeURIComponent(APP.chatSid));
      if (r.ok) {
        document.getElementById("chatList").innerHTML = r.messages.map(m => `<div class="p-2 rounded-xl ${m.sender==='visitor'?'bg-cyan-600/25 ml-6':'bg-slate-800 mr-6'}"><div class="text-[10px] text-cyan-300 font-bold">${esc(m.author)}</div><div>${esc(m.message)}</div></div>`).join("");
      }
    }
    async function sendChat(e) {
      e.preventDefault();
      const inp = document.getElementById("chatInp");
      await api("/api/chat", { session_id: APP.chatSid, message: inp.value });
      inp.value = "";
      openChat();
    }

    boot();
  </script>
</body>
</html>
"""

ALLOWED_SPA_EXACT_ROUTES = {
    "/",
    "/pricing",
    "/docs",
    "/login",
    "/register",
    "/dashboard",
    "/success",
    "/failed",
    "/cancel",
    "/terms",
    "/privacy-policy",
    "/disclaimer",
    "/refund-policy",
    "/acceptable-use",
    "/about",
    "/contact",
    "/data-deletion",
    SUPER_ADMIN_PATH,
}


async def handle_spa_route(request: web.Request) -> web.Response:
    path = request.path
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    if path not in ALLOWED_SPA_EXACT_ROUTES and not path.startswith("/pay/"):
        # Guessing /admin, /superadmin, /wp-admin strictly returns HTTP 404!
        return web.Response(status=404, text="404 Not Found")
    is_vault_bool = "true" if path == SUPER_ADMIN_PATH else "false"
    html = SPA_HTML_TEMPLATE.replace("__IS_VAULT_BOOL__", is_vault_bool)
    return web.Response(text=html, content_type="text/html")


def create_app() -> web.Application:
    app = web.Application(client_max_size=10 * 1024 * 1024)
    app.router.add_get("/logo.png", handle_logo)
    app.router.add_get("/favicon.ico", handle_logo)
    app.router.add_get("/api/bootstrap", handle_bootstrap_state)
    app.router.add_post("/api/auth/register", handle_merchant_register)
    app.router.add_post("/api/auth/login", handle_merchant_login)
    app.router.add_post("/api/auth/logout", handle_merchant_logout)
    app.router.add_post("/api/merchant/action", handle_merchant_action)
    app.router.add_get("/api/merchant/export.csv", handle_export_csv)

    # Developer REST API + UddoktaPay Compatibility Layer + SMS Forwarder Bridge
    app.router.add_post("/api/v1/invoices/create", handle_api_create_invoice)
    app.router.add_post("/api/checkout-v2", handle_api_create_invoice)
    app.router.add_post("/api/checkout", handle_api_create_invoice)
    app.router.add_post("/api/v1/invoices/verify", handle_api_verify_invoice)
    app.router.add_post("/api/verify-payment", handle_api_verify_invoice)
    app.router.add_get("/api/v1/checkout/{invoice_id}", handle_api_get_checkout)
    app.router.add_post("/api/v1/checkout/submit", handle_api_submit_checkout_proof)
    app.router.add_post("/api/v1/sms/incoming", handle_incoming_sms_bridge)
    app.router.add_post("/api/sms/webhook", handle_incoming_sms_bridge)

    # Built-in Free Live Chat & Hidden Super Vault
    app.router.add_get("/api/chat", handle_chat_api)
    app.router.add_post("/api/chat", handle_chat_api)
    app.router.add_post("/api/vault/login", handle_vault_login)
    app.router.add_post("/api/vault/action", handle_vault_action)
    app.router.add_get("/api/vault/backup.db", handle_vault_db_backup)

    # Catch-all router (strictly whitelists public/legal/checkout/vault paths; 404s everything else!)
    app.router.add_get("/{tail:.*}", handle_spa_route)
    return app


async def main() -> None:
    await init_db()
    app = create_app()
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, GATEWAY_HOST, GATEWAY_PORT)
    await site.start()
    logger.info("AltaslabPay v3.0 Live on http://%s:%d (Hidden Vault: %s)", GATEWAY_HOST, GATEWAY_PORT, SUPER_ADMIN_PATH)
    while True:
        await asyncio.sleep(3600)


if __name__ == "__main__":
    asyncio.run(main())