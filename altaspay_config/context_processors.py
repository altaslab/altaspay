"""
Global template context processor injecting dynamic PlatformConfig, Stealth Crypto visibility flags,
active payment rails, and authenticated merchant session state into every Django template.
"""
from django.conf import settings
from gateway.models import Merchant, PaymentMethodCatalog
from gateway.seed import ensure_seeded


def platform_context(request):
    cfg = ensure_seeded()
    merchant = None
    m_id = request.session.get("merchant_id")
    if m_id:
        merchant = Merchant.objects.select_related("plan").filter(id=m_id).first()

    show_public_crypto = cfg.is_public_crypto_visible()
    merchant_can_crypto = cfg.can_merchant_use_crypto(merchant)

    try:
        mfs_methods = list(PaymentMethodCatalog.objects.filter(is_active=True, category="mfs"))
        bank_methods = list(PaymentMethodCatalog.objects.filter(is_active=True, category="bank"))
        crypto_methods = (
            list(PaymentMethodCatalog.objects.filter(is_active=True, is_crypto=True))
            if (show_public_crypto or merchant_can_crypto)
            else []
        )
    except Exception:
        mfs_methods, bank_methods, crypto_methods = [], [], []

    return {
        "platform_cfg": cfg,
        "current_merchant": merchant,
        "is_vault_admin": bool(request.session.get("is_vault_admin")),
        "is_impersonating": bool(request.session.get("impersonated_by_vault")),
        "show_public_crypto": show_public_crypto,
        "merchant_can_crypto": merchant_can_crypto,
        "public_mfs_methods": mfs_methods,
        "public_bank_methods": bank_methods,
        "public_crypto_methods": crypto_methods if show_public_crypto else [],
        "super_admin_url": f"/{settings.SUPER_ADMIN_PATH}/",
    }
