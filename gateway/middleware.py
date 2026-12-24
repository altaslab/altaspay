"""
AltaslabPay — Security, IP Blocklist, Maintenance Mode & Active Session Tracking Middleware
"""
from django.conf import settings
from django.db.utils import OperationalError, ProgrammingError
from django.http import HttpResponseForbidden
from django.shortcuts import render
from django.utils import timezone

from .models import BlockedIp, MerchantSession
from .seed import ensure_seeded


def get_client_ip(request) -> str:
    for hdr in ("HTTP_CF_CONNECTING_IP", "HTTP_X_REAL_IP", "HTTP_X_FORWARDED_FOR", "REMOTE_ADDR"):
        raw = (request.META.get(hdr) or "").strip()
        if raw:
            return raw.split(",")[0].strip()[:64]
    return "127.0.0.1"


class AltasSecurityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.vault_prefix = f"/{settings.SUPER_ADMIN_PATH.strip('/')}/"

    def __call__(self, request):
        ip = get_client_ip(request)
        request.client_ip = ip
        path = request.path or "/"

        is_vault_route = path.startswith(self.vault_prefix)
        is_asset_route = path.startswith(("/static/", "/media/", "/logo.png", "/favicon.ico"))

        if not is_asset_route and not is_vault_route:
            try:
                blk = BlockedIp.objects.filter(ip_address=ip, is_active=True).first()
                if blk:
                    if blk.expires_at and timezone.now() > blk.expires_at:
                        blk.is_active = False
                        blk.save(update_fields=["is_active"])
                    else:
                        return HttpResponseForbidden(
                            "Access denied by AltaslabPay Fraud Shield. Contact support if this is an error."
                        )

                cfg = ensure_seeded()
                if cfg.maintenance_mode and not request.session.get("is_vault_admin"):
                    return render(request, "public/maintenance.html", {"cfg": cfg}, status=503)

                m_id = request.session.get("merchant_id")
                s_token = request.session.get("merchant_session_token")
                if m_id and s_token and not request.session.get("impersonated_by_vault"):
                    ms = MerchantSession.objects.filter(session_key=s_token, merchant_id=m_id).first()
                    if not ms:
                        request.session.pop("merchant_id", None)
                        request.session.pop("staff_id", None)
                        request.session.pop("merchant_session_token", None)
                    else:
                        if (timezone.now() - ms.last_seen_at).total_seconds() > 60:
                            ms.ip_address = ip
                            ms.user_agent = (request.META.get("HTTP_USER_AGENT") or "")[:230]
                            ms.save(update_fields=["ip_address", "user_agent", "last_seen_at"])
            except (OperationalError, ProgrammingError):
                pass

        return self.get_response(request)
