"""
Global template context processor injecting dynamic PlatformConfig, Stealth Crypto visibility flags,
active payment rails, RBAC staff permissions, and authenticated merchant state into every template.
"""
from django.conf import settings
from gateway.models import Merchant, MerchantStaff, PaymentMethodCatalog, SmsBridgeDevice
from gateway.seed import ensure_seeded


def platform_context(request):
    cfg = ensure_seeded()
    merchant = None
    current_staff = None
    offline_devices_count = 0

    m_id = request.session.get("merchant_id")
    if m_id:
        merchant = Merchant.objects.select_related("plan").filter(id=m_id).first()
        st_id = request.session.get("staff_id")
        if st_id and merchant:
            current_staff = MerchantStaff.objects.filter(id=st_id, merchant=merchant, is_active=True).first()
        if merchant:
            devs = list(SmsBridgeDevice.objects.filter(merchant=merchant, is_active=True))
            offline_devices_count = sum(1 for d in devs if d.last_seen_at and not d.is_online())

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

    staff_role = current_staff.role if current_staff else "OWNER"

    return {
        "platform_cfg": cfg,
        "current_merchant": merchant,
        "current_staff": current_staff,
        "current_staff_role": staff_role,
        "can_manage_workspace": staff_role in ("OWNER", "ADMIN"),
        "can_verify_workspace": staff_role in ("OWNER", "ADMIN", "SUPPORT"),
        "offline_devices_count": offline_devices_count,
        "is_vault_admin": bool(request.session.get("is_vault_admin")),
        "vault_admin_role": request.session.get("vault_admin_role", "SUPER_ADMIN"),
        "is_impersonating": bool(request.session.get("impersonated_by_vault")),
        "show_public_crypto": show_public_crypto,
        "merchant_can_crypto": merchant_can_crypto,
        "public_mfs_methods": mfs_methods,
        "public_bank_methods": bank_methods,
        "public_crypto_methods": crypto_methods if show_public_crypto else [],
        "super_admin_url": f"/{settings.SUPER_ADMIN_PATH}/",
    }
