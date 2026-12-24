"""
AltaslabPay — Django 5 + PostgreSQL Production Settings
Primary Domain: https://pay.altaslab.com
All branding, SMTP email credentials, email templates, SMS regex rules, plans, coupons,
and Android APK releases are controlled dynamically from the Super Admin Command Center.
"""
import os
from pathlib import Path
import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

OWNER_USERNAME = os.getenv("GATEWAY_ADMIN_USER", "altaslab").strip() or "altaslab"
OWNER_PASSWORD = os.getenv("GATEWAY_ADMIN_PASS", "sobuj00").strip() or "sobuj00"
SUPER_ADMIN_PATH = os.getenv("SUPER_ADMIN_PATH", "/super-vault").strip().strip("/") or "super-vault"
DEFAULT_OWNER_BRIDGE_KEY = os.getenv("OWNER_SMS_BRIDGE_KEY", "ALP-OWNER-VAULT-KEY").strip() or "ALP-OWNER-VAULT-KEY"
GATEWAY_PUBLIC_URL = os.getenv("GATEWAY_PUBLIC_URL", "https://pay.altaslab.com").strip().rstrip("/") or "https://pay.altaslab.com"

SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    f"altaslabpay-pg-django-secret-{OWNER_USERNAME}-{SUPER_ADMIN_PATH}-bd-saas-key",
)

DEBUG = os.getenv("DJANGO_DEBUG", "False").strip().lower() in ("1", "true", "yes")

ALLOWED_HOSTS = ["*"]

CSRF_TRUSTED_ORIGINS = [
    "https://pay.altaslab.com",
    "http://pay.altaslab.com",
    "https://*.altaslab.com",
    "https://*.instabox.tech",
    "http://*.instabox.tech",
    "https://*.pages.dev",
    "https://*.ngrok-free.app",
    "http://localhost:8095",
    "http://127.0.0.1:8095",
]
if GATEWAY_PUBLIC_URL.startswith(("http://", "https://")) and GATEWAY_PUBLIC_URL not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(GATEWAY_PUBLIC_URL)

extra_origins = os.getenv("CSRF_TRUSTED_ORIGINS", "").strip()
if extra_origins:
    for origin in extra_origins.split(","):
        if origin.strip() and origin.strip() not in CSRF_TRUSTED_ORIGINS:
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
    "gateway.middleware.AltasSecurityMiddleware",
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

# PostgreSQL-First Database Configuration
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
USE_SQLITE_FALLBACK = os.getenv("USE_SQLITE_FALLBACK", "False").strip().lower() in ("1", "true", "yes")

if DATABASE_URL:
    db_cfg = dj_database_url.parse(DATABASE_URL, conn_max_age=600, conn_health_checks=True)
    DATABASES = {"default": db_cfg}
elif USE_SQLITE_FALLBACK:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / os.getenv("GATEWAY_DB", "altaslabpay_dev.sqlite3"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("POSTGRES_DB", "altaspay_db").strip() or "altaspay_db",
            "USER": os.getenv("POSTGRES_USER", "altaspay").strip() or "altaspay",
            "PASSWORD": os.getenv("POSTGRES_PASSWORD", "").strip(),
            "HOST": os.getenv("POSTGRES_HOST", "127.0.0.1").strip() or "127.0.0.1",
            "PORT": os.getenv("POSTGRES_PORT", "5432").strip() or "5432",
            "CONN_MAX_AGE": 600,
            "CONN_HEALTH_CHECKS": True,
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
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DATA_UPLOAD_MAX_MEMORY_SIZE = 26 * 1024 * 1024  # 26 MB (for 5MB chat uploads & APK releases)
FILE_UPLOAD_MAX_MEMORY_SIZE = 26 * 1024 * 1024

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_ENGINE = "django.contrib.sessions.backends.db"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
