"""
AltaslabPay v4 — URL Routing Table
Note: Default Django /admin is intentionally omitted (returns 404).
Custom Super Admin Vault is mounted dynamically at settings.SUPER_ADMIN_PATH.
"""
from django.conf import settings
from django.urls import path

from gateway import views_api, views_checkout, views_dashboard, views_public, views_vault

VAULT = settings.SUPER_ADMIN_PATH.strip("/")

urlpatterns = [
    # Public & Brand Surfaces
    path("", views_public.landing_view, name="landing"),
    path("logo.png", views_public.serve_logo, name="serve_logo"),
    path("pricing/", views_public.pricing_view, name="pricing"),
    path("docs/", views_public.docs_view, name="docs"),
    path("login/", views_public.login_view, name="login"),
    path("register/", views_public.register_view, name="register"),
    path("logout/", views_public.logout_view, name="logout"),

    # Hosted Express Checkout
    path("pay/<str:invoice_id>/", views_checkout.checkout_pay_view, name="checkout_pay"),
    path("pay/<str:invoice_id>/submit/", views_checkout.checkout_submit_view, name="checkout_submit"),
    path("pay/<str:invoice_id>/status/", views_checkout.checkout_poll_status, name="checkout_poll_status"),
    path("success/<str:invoice_id>/", views_checkout.checkout_status_screen, {"outcome": "success"}, name="checkout_success"),
    path("failed/<str:invoice_id>/", views_checkout.checkout_status_screen, {"outcome": "failed"}, name="checkout_failed"),
    path("cancel/<str:invoice_id>/", views_checkout.checkout_status_screen, {"outcome": "cancel"}, name="checkout_cancel"),

    # Dynamic Merchant Dashboard
    path("dashboard/", views_dashboard.dashboard_overview, name="dashboard_overview"),
    path("dashboard/brands/", views_dashboard.dashboard_brands, name="dashboard_brands"),
    path("dashboard/devices/", views_dashboard.dashboard_devices, name="dashboard_devices"),
    path("dashboard/invoices/", views_dashboard.dashboard_invoices, name="dashboard_invoices"),
    path("dashboard/developers/", views_dashboard.dashboard_developers, name="dashboard_developers"),
    path("dashboard/billing/", views_dashboard.dashboard_billing, name="dashboard_billing"),

    # Hidden Custom Super Admin Console (/super-vault/*)
    path(f"{VAULT}/", views_vault.vault_overview, name="vault_overview"),
    path(f"{VAULT}/login/", views_vault.vault_login_view, name="vault_login"),
    path(f"{VAULT}/logout/", views_vault.vault_logout_view, name="vault_logout"),
    path(f"{VAULT}/gateways/", views_vault.vault_gateways, name="vault_gateways"),
    path(f"{VAULT}/merchants/", views_vault.vault_merchants, name="vault_merchants"),
    path(f"{VAULT}/plans/", views_vault.vault_plans, name="vault_plans"),
    path(f"{VAULT}/billing/", views_vault.vault_billing, name="vault_billing"),
    path(f"{VAULT}/support/", views_vault.vault_support, name="vault_support"),
    path(f"{VAULT}/settings/", views_vault.vault_settings, name="vault_settings"),
    path(f"{VAULT}/backup.sqlite3", views_vault.vault_backup_db, name="vault_backup_db"),

    # JSON APIs (Android SMS Bridge APK, REST, UddoktaPay Drop-in, Live Support Chat)
    path("api/v1/sms/incoming", views_api.api_incoming_sms_bridge, name="api_sms_incoming"),
    path("api/v1/sms/incoming/", views_api.api_incoming_sms_bridge),
    path("api/sms/webhook", views_api.api_incoming_sms_bridge),
    path("api/sms/webhook/", views_api.api_incoming_sms_bridge),
    path("api/v1/invoices/create", views_api.api_create_invoice, name="api_create_invoice"),
    path("api/v1/invoices/create/", views_api.api_create_invoice),
    path("api/checkout-v2", views_api.api_create_invoice),
    path("api/checkout-v2/", views_api.api_create_invoice),
    path("api/checkout", views_api.api_create_invoice),
    path("api/checkout/", views_api.api_create_invoice),
    path("api/v1/invoices/verify", views_api.api_verify_invoice, name="api_verify_invoice"),
    path("api/v1/invoices/verify/", views_api.api_verify_invoice),
    path("api/verify-payment", views_api.api_verify_invoice),
    path("api/verify-payment/", views_api.api_verify_invoice),
    path("api/chat", views_api.api_live_chat, name="api_live_chat"),
    path("api/chat/", views_api.api_live_chat),

    # 8 Legal & Compliance Routes
    path("<slug:page_slug>/", views_public.legal_page_view, name="legal_page"),
]
