"""
AltaslabPay — 100% Dynamic Super Admin Controlled SMTP Mailer & Template Engine
No SMTP credentials are hardcoded in source code or required in .env.
Everything is read live from PostgreSQL (PlatformConfig & EmailTemplate).
"""
import smtplib
import ssl
import threading
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr
from typing import Dict, Tuple

from django.utils.html import strip_tags

from .models import EmailDeliveryLog, EmailTemplate, PlatformConfig


def _render_placeholders(text: str, ctx: Dict[str, str]) -> str:
    out = text or ""
    for k, v in ctx.items():
        out = out.replace("{{" + str(k) + "}}", str(v if v is not None else ""))
    return out


def send_dynamic_email_sync(
    recipient: str,
    subject: str,
    html_body: str,
    template_slug: str = "custom",
) -> Tuple[bool, str]:
    """
    Sends an email synchronously using dynamic SMTP settings stored in PlatformConfig.
    Logs outcome to EmailDeliveryLog.
    """
    recipient = (recipient or "").strip()
    if not recipient or "@" not in recipient:
        return (False, "Invalid recipient email address.")

    cfg = PlatformConfig.objects.filter(singleton_id=1).first()
    if not cfg or not cfg.smtp_enabled:
        return (False, "Dynamic SMTP is currently disabled in Super Admin -> Email & SMTP.")

    host = (cfg.smtp_host or "").strip()
    port = int(cfg.smtp_port or 587)
    username = (cfg.smtp_username or "").strip()
    password = cfg.smtp_password or ""
    from_email = (cfg.smtp_from_email or username or cfg.support_email or "support@pay.altaslab.com").strip()
    from_name = (cfg.smtp_from_name or cfg.site_name or "AltaslabPay").strip()

    if not host:
        return (False, "SMTP Host is not configured in Super Admin.")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name, from_email))
    msg["To"] = recipient
    if cfg.support_email:
        msg["Reply-To"] = cfg.support_email

    plain_body = strip_tags(html_body)
    msg.attach(MIMEText(plain_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        context = ssl.create_default_context()
        if cfg.smtp_use_ssl or port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=12, context=context) as server:
                if username and password:
                    server.login(username, password)
                server.sendmail(from_email, [recipient], msg.as_string())
        else:
            with smtplib.SMTP(host, port, timeout=12) as server:
                server.ehlo()
                if cfg.smtp_use_tls:
                    server.starttls(context=context)
                    server.ehlo()
                if username and password:
                    server.login(username, password)
                server.sendmail(from_email, [recipient], msg.as_string())

        EmailDeliveryLog.objects.create(
            recipient=recipient,
            subject=subject[:210],
            template_slug=template_slug,
            status="SENT",
        )
        return (True, f"Email delivered to {recipient} via {host}:{port}")
    except Exception as exc:
        err = str(exc)[:350]
        EmailDeliveryLog.objects.create(
            recipient=recipient,
            subject=subject[:210],
            template_slug=template_slug,
            status="FAILED",
            error_message=err,
        )
        return (False, err)


def send_templated_email(
    template_slug: str,
    recipient: str,
    context: Dict[str, str],
    async_send: bool = True,
) -> Tuple[bool, str]:
    """
    Renders a database-stored EmailTemplate and dispatches it (async in background thread by default).
    """
    cfg = PlatformConfig.objects.filter(singleton_id=1).first()
    if not cfg or not cfg.smtp_enabled:
        return (False, "SMTP not enabled")

    tmpl = EmailTemplate.objects.filter(slug=template_slug, is_active=True).first()
    if not tmpl:
        return (False, f"Template '{template_slug}' is disabled or missing")

    base_ctx = {
        "site_name": cfg.site_name,
        "site_url": (cfg.public_domain or "https://pay.altaslab.com").rstrip("/"),
        "support_email": cfg.support_email or "support@pay.altaslab.com",
        "support_telegram": cfg.support_telegram or "@altaslabAdmin",
    }
    base_ctx.update(context or {})

    subject = _render_placeholders(tmpl.subject, base_ctx)
    html_body = _render_placeholders(tmpl.body_html, base_ctx)

    if async_send:
        threading.Thread(
            target=send_dynamic_email_sync,
            args=(recipient, subject, html_body, template_slug),
            daemon=True,
        ).start()
        return (True, "Queued")
    return send_dynamic_email_sync(recipient, subject, html_body, template_slug)
