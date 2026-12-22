"""
AltaslabPay v4 — Django 5 Production & InstaBox Settings
"""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

OWNER_USERNAME = os.getenv("GATEWAY_ADMIN_USER", "altaslab").strip() or "altaslab"
OWNER_PASSWORD = os.getenv("GATEWAY_ADMIN_PASS", "sobuj00").strip() or "sobuj00"
SUPER_ADMIN_PATH = os.getenv("SUPER_ADMIN_PATH", "/super-vault").strip().strip("/") or "super-vault"
DEFAULT_OWNER_BRIDGE_KEY = os.getenv("OWNER_SMS_BRIDGE_KEY", "ALP-OWNER-VAULT-KEY").strip() or "ALP-OWNER-VAULT-KEY"
GATEWAY_PUBLIC_URL = os.getenv("GATEWAY_PUBLIC_URL", "").strip().rstrip("/")

SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    f"altaslabpay-v4-django-secret-{OWNER_USERNAME}-{SUPER_ADMIN_PATH}-bd-saas-key",
)

DEBUG = os.getenv("DJANGO_DEBUG", "False").strip().lower() in ("1", "true", "yes")

ALLOWED_HOSTS = ["*"]

CSRF_TRUSTED_ORIGINS = [
    "https://*.instabox.tech",
    "http://*.instabox.tech",
    "https://*.pages.dev",
    "https://*.ngrok-free.app",
    "http://localhost:8095",
    "http://127.0.0.1:8095",
]
if GATEWAY_PUBLIC_URL.startswith(("http://", "https://")):
    CSRF_TRUSTED_ORIGINS.append(GATEWAY_PUBLIC_URL)
extra_origins = os.getenv("CSRF_TRUSTED_ORIGINS", "").strip()
if extra_origins:
    for origin in extra_origins.split(","):
        if origin.strip():
            CSRF_TRUSTED_ORIGINS.append(origin.strip())

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True

# Note: django.contrib.admin is intentionally NOT installed so /admin returns 404.
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "gateway.apps.GatewayConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "altaspay_config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.messages.context_processors.messages",
                "altaspay_config.context_processors.platform_context",
            ],
        },
    },
]

WSGI_APPLICATION = "altaspay_config.wsgi.application"
ASGI_APPLICATION = "altaspay_config.asgi.application"

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL:
    import dj_database_url
    DATABASES = {"default": dj_database_url.parse(DATABASE_URL, conn_max_age=600)}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / os.getenv("GATEWAY_DB", "altaslabpay_v4.sqlite3"),
        }
    }

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Dhaka"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_ENGINE = "django.contrib.sessions.backends.db"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
