"""SMTP delivery for McShift password reset email (standard library only).

Configuration comes from environment variables:
  SMTP_HOST, SMTP_PORT (default 587), SMTP_USERNAME, SMTP_PASSWORD,
  SMTP_FROM, SMTP_TLS (default on; set 0 for a plain local relay),
  SMTP_SSL (default on only when SMTP_PORT is 465).
Credentials are read at send time and are never logged or returned to clients.
"""
import html
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

TIMEOUT = 15


def config():
    """Return SMTP settings from the environment, or None when not configured."""
    host = os.environ.get("SMTP_HOST", "").strip()
    sender = os.environ.get("SMTP_FROM", "").strip() or os.environ.get("SMTP_USERNAME", "").strip()
    if not host or not sender:
        return None
    try:
        port = int(os.environ.get("SMTP_PORT", "587").strip() or "587")
    except ValueError:
        port = 587
    if not 1 <= port <= 65535:
        port = 587
    tls_raw = os.environ.get("SMTP_TLS", "1").strip().lower()
    ssl_raw = os.environ.get("SMTP_SSL", "").strip().lower()
    use_ssl = ssl_raw in ("1", "true", "yes", "on") or (not ssl_raw and port == 465)
    use_tls = False if use_ssl else tls_raw not in ("0", "false", "no", "off")
    return {
        "host": host,
        "port": port,
        "username": os.environ.get("SMTP_USERNAME", ""),
        "password": os.environ.get("SMTP_PASSWORD", ""),
        "sender": sender,
        "tls": use_tls,
        "ssl": use_ssl,
    }


def configured():
    return config() is not None


def reset_message(to_email, name, reset_url, expires_minutes):
    """Build the branded reset email (plain text plus HTML)."""
    safe_name = str(name or "").strip() or "there"
    safe_url = str(reset_url)
    text = (
        "McShift - Password reset\n\n"
        f"Hello {safe_name},\n\n"
        "We received a request to reset the password of your McShift account.\n\n"
        "Open this link to choose a new password:\n"
        f"{safe_url}\n\n"
        f"This link expires in {expires_minutes} minutes and can be used only once.\n"
        "If you did not request a password reset, ignore this email. Your password does not change.\n\n"
        "McShift - Employee Schedule & Workforce Management System\n"
    )
    esc_name = html.escape(safe_name)
    esc_url = html.escape(safe_url, quote=True)
    html_body = (
        "<!doctype html><html><body style=\"margin:0;padding:0;background:#F7F7F8;"
        "font-family:Segoe UI,Arial,sans-serif;color:#242424;\">"
        "<table role=\"presentation\" width=\"100%\" cellspacing=\"0\" cellpadding=\"0\"><tr><td align=\"center\" style=\"padding:24px 12px;\">"
        "<table role=\"presentation\" width=\"560\" cellspacing=\"0\" cellpadding=\"0\" "
        "style=\"max-width:560px;width:100%;background:#ffffff;border:1px solid #E6E7EA;border-radius:16px;overflow:hidden;\">"
        "<tr><td style=\"background:#DA291C;color:#ffffff;padding:20px 28px;font-size:20px;font-weight:700;letter-spacing:0.01em;\">"
        "McShift <span style=\"font-weight:400;font-size:13px;opacity:.9;\">· Employee Schedule &amp; Workforce Management</span></td></tr>"
        "<tr><td style=\"padding:28px;\">"
        "<h1 style=\"margin:0 0 12px;font-size:21px;color:#242424;\">Reset your password</h1>"
        f"<p style=\"margin:0 0 14px;font-size:15px;line-height:1.55;color:#4A4A4A;\">Hello {esc_name},</p>"
        "<p style=\"margin:0 0 18px;font-size:15px;line-height:1.55;color:#4A4A4A;\">"
        "We received a request to reset the password of your McShift account. "
        "Use the button below to choose a new password.</p>"
        f"<p style=\"margin:0 0 20px;\"><a href=\"{esc_url}\" "
        "style=\"display:inline-block;background:#DA291C;color:#ffffff;text-decoration:none;"
        "font-weight:600;padding:12px 22px;border-radius:10px;font-size:15px;\">Reset password</a></p>"
        "<p style=\"margin:0 0 14px;font-size:13px;line-height:1.55;color:#777777;\">"
        "If the button does not work, copy this link into your browser:<br>"
        f"<span style=\"word-break:break-all;color:#B01F14;\">{esc_url}</span></p>"
        f"<p style=\"margin:0 0 14px;font-size:13px;line-height:1.55;color:#777777;\">"
        f"This link expires in {expires_minutes} minutes and can be used only once.</p>"
        "<p style=\"margin:0;font-size:13px;line-height:1.55;color:#777777;\">"
        "If you did not request a password reset, ignore this email. Your password does not change.</p>"
        "</td></tr>"
        "<tr><td style=\"background:#FAFAFB;border-top:1px solid #E6E7EA;padding:14px 28px;"
        "font-size:12px;color:#777777;\">McShift - Employee Schedule &amp; Workforce Management System</td></tr>"
        "</table></td></tr></table></body></html>"
    )
    msg = EmailMessage()
    msg["Subject"] = "McShift password reset"
    msg["From"] = formataddr(("McShift", config()["sender"]))
    msg["To"] = to_email
    msg.set_content(text)
    msg.add_alternative(html_body, subtype="html")
    return msg


def send_password_reset(to_email, name, reset_url, expires_minutes):
    """Send the reset email through SMTP. Raises on failure; callers must not expose details."""
    cfg = config()
    if cfg is None:
        raise RuntimeError("SMTP is not configured.")
    msg = reset_message(to_email, name, reset_url, expires_minutes)
    if cfg["ssl"]:
        client = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=TIMEOUT,
                                  context=ssl.create_default_context())
    else:
        client = smtplib.SMTP(cfg["host"], cfg["port"], timeout=TIMEOUT)
    with client:
        if cfg["tls"] and not cfg["ssl"]:
            client.starttls(context=ssl.create_default_context())
            client.ehlo()
        if cfg["username"]:
            client.login(cfg["username"], cfg["password"])
        client.send_message(msg)
