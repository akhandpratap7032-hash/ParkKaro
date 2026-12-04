"""Email delivery service for 6-digit OTP codes (Webhook/Apps Script, Resend, Brevo, or SMTP)."""

from email.message import EmailMessage
from email.utils import formataddr
import html
import json
import os
import smtplib
from typing import Optional
import urllib.error
import urllib.request

try:
    import httpx
    _EMAIL_HTTP_CLIENT = (
        httpx.Client(
            follow_redirects=True,
            timeout=httpx.Timeout(12.0, connect=4.0),
            limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
        )
        if hasattr(httpx, "Client")
        else None
    )
except ImportError:
    _EMAIL_HTTP_CLIENT = None

from config import settings

UNCONFIGURED_EMAIL_DETAIL = (
    "Email verification delivery is not configured on the server yet. "
    "Please set EMAIL_WEBHOOK_URL, BREVO_API_KEY + MAIL_FROM, RESEND_API_KEY + MAIL_FROM, or SMTP_USER + SMTP_PASSWORD."
)


class EmailDeliveryError(Exception):
    """Raised when verification email delivery is unconfigured or fails."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _env_or_setting(env_name: str, default: str = "") -> str:
    val = os.getenv(env_name)
    if val is not None and val.strip():
        return val.strip()
    return (default or "").strip()


def _resolve_email_config() -> dict:
    resend_key = _env_or_setting("RESEND_API_KEY", settings.resend_api_key)
    brevo_key = _env_or_setting("BREVO_API_KEY", settings.brevo_api_key)
    webhook_url = _env_or_setting("EMAIL_WEBHOOK_URL", settings.email_webhook_url)
    webhook_secret = _env_or_setting("EMAIL_WEBHOOK_SECRET", settings.email_webhook_secret)
    smtp_host = _env_or_setting("SMTP_HOST", settings.smtp_host) or "smtp.gmail.com"
    smtp_port_raw = _env_or_setting("SMTP_PORT", str(settings.smtp_port))
    smtp_port = int(smtp_port_raw) if smtp_port_raw.isdigit() else 587
    smtp_user = _env_or_setting("SMTP_USER", settings.smtp_user)
    smtp_password = _env_or_setting("SMTP_PASSWORD", settings.smtp_password)
    mail_from = (
        _env_or_setting("MAIL_FROM")
        or _env_or_setting("BREVO_SENDER_EMAIL")
        or _env_or_setting("RESEND_FROM_EMAIL")
        or _env_or_setting("SMTP_FROM_EMAIL")
        or (settings.mail_from or "").strip()
        or smtp_user
    )
    mail_from_name = _env_or_setting("MAIL_FROM_NAME", settings.mail_from_name) or "ParkKaro"
    return {
        "resend_key": resend_key,
        "brevo_key": brevo_key,
        "webhook_url": webhook_url,
        "webhook_secret": webhook_secret,
        "smtp_host": smtp_host,
        "smtp_port": smtp_port,
        "smtp_user": smtp_user,
        "smtp_password": smtp_password,
        "mail_from": mail_from,
        "mail_from_name": mail_from_name,
    }


def is_email_configured() -> bool:
    """Return True when a real outbound email transport has credentials configured."""
    cfg = _resolve_email_config()
    has_webhook = bool(cfg["webhook_url"] and cfg["webhook_url"].startswith(("https://", "http://")))
    has_resend = bool(cfg["resend_key"] and cfg["mail_from"])
    has_brevo = bool(cfg["brevo_key"] and cfg["mail_from"])
    has_smtp = bool(cfg["smtp_host"] and cfg["smtp_user"] and cfg["smtp_password"])
    return has_webhook or has_resend or has_brevo or has_smtp


def _build_otp_content(
    *,
    full_name: Optional[str],
    code: str,
    expires_minutes: int,
    subject: str,
    intro_text: str,
) -> tuple[str, str, str]:
    display_name = (full_name or "Driver").strip() or "Driver"
    safe_name = html.escape(display_name)
    safe_code = html.escape(code)
    safe_intro = html.escape(intro_text)
    text_body = (
        f"Hi {display_name},\n\n"
        f"{intro_text}\n"
        f"Your 6-digit code is: {code}\n\n"
        f"This code expires in {expires_minutes} minutes.\n"
        "If you did not request this code, you can safely ignore this email.\n"
    )
    html_body = (
        "<div style=\"font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;"
        "background:#ffffff;border:1px solid #e5e7eb;border-radius:16px;\">"
        "<div style=\"font-size:20px;font-weight:800;color:#1C4178;margin-bottom:8px;\">ParkKaro</div>"
        f"<p style=\"font-size:14px;color:#374151;\">Hi {safe_name},</p>"
        f"<p style=\"font-size:14px;color:#374151;\">{safe_intro}</p>"
        f"<div style=\"margin:20px 0;padding:16px;text-align:center;background:#fff8dc;"
        f"border:2px solid #FFCA20;border-radius:12px;font-family:monospace;font-size:30px;"
        f"font-weight:900;letter-spacing:8px;color:#111827;\">{safe_code}</div>"
        f"<p style=\"font-size:12px;color:#6B7280;\">This code is valid for {expires_minutes} minutes. "
        "Do not share it with anyone.</p>"
        "</div>"
    )
    return subject, text_body, html_body


def _post_json(url: str, *, headers: dict, payload: dict, timeout: float = 12.0) -> None:
    if _EMAIL_HTTP_CLIENT is not None:
        try:
            resp = _EMAIL_HTTP_CLIENT.post(url, json=payload, headers=headers, timeout=timeout)
        except Exception as exc:
            raise EmailDeliveryError(
                502,
                f"Email provider unreachable ({type(exc).__name__}).",
            ) from exc
        if resp.status_code >= 400:
            raise EmailDeliveryError(
                502,
                f"Email provider rejected the verification message ({resp.status_code}).",
            )
        return

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status >= 400:
                raise EmailDeliveryError(
                    502,
                    f"Email provider rejected the verification message ({resp.status}).",
                )
    except urllib.error.HTTPError as exc:
        raise EmailDeliveryError(
            502,
            f"Email provider rejected the verification message ({exc.code}).",
        ) from exc


def _send_via_resend(cfg: dict, to_email: str, subject: str, text_body: str, html_body: str) -> None:
    sender = formataddr((cfg["mail_from_name"], cfg["mail_from"]))
    _post_json(
        "https://api.resend.com/emails",
        headers={
            "Authorization": f"Bearer {cfg['resend_key']}",
            "Content-Type": "application/json",
            "User-Agent": "ParkKaro/2.0",
        },
        payload={
            "from": sender,
            "to": [to_email],
            "subject": subject,
            "text": text_body,
            "html": html_body,
        },
    )


def _send_via_brevo(cfg: dict, to_email: str, subject: str, text_body: str, html_body: str) -> None:
    _post_json(
        "https://api.brevo.com/v3/smtp/email",
        headers={
            "api-key": cfg["brevo_key"],
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "ParkKaro/2.0",
        },
        payload={
            "sender": {"name": cfg["mail_from_name"], "email": cfg["mail_from"]},
            "to": [{"email": to_email}],
            "subject": subject,
            "textContent": text_body,
            "htmlContent": html_body,
        },
    )


def _send_via_smtp(cfg: dict, to_email: str, subject: str, text_body: str, html_body: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((cfg["mail_from_name"], cfg["mail_from"]))
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    host = cfg["smtp_host"]
    port = cfg["smtp_port"]
    clean_password = (cfg["smtp_password"] or "").replace(" ", "").strip()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=12) as server:
            server.login(cfg["smtp_user"], clean_password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=12) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(cfg["smtp_user"], clean_password)
            server.send_message(msg)


def _validate_webhook_response(status_code: int, final_url: str, raw_body: str) -> None:
    if "accounts.google.com" in final_url:
        raise EmailDeliveryError(
            502,
            "Google Apps Script webhook redirected to Google login. Redeploy the Web App with Who has access: Anyone.",
        )
    if status_code >= 400:
        raise EmailDeliveryError(502, f"Email webhook rejected request ({status_code}).")
    if raw_body.startswith("{"):
        parsed = json.loads(raw_body)
        if parsed.get("ok") is False or parsed.get("status") == "error":
            raise EmailDeliveryError(
                502,
                str(parsed.get("error") or parsed.get("message") or "Email webhook returned an error."),
            )


def _send_via_webhook(cfg: dict, to_email: str, subject: str, text_body: str, html_body: str) -> None:
    payload = {
        "to": to_email,
        "subject": subject,
        "text": text_body,
        "html": html_body,
        "from_name": cfg["mail_from_name"],
    }
    if cfg["webhook_secret"]:
        payload["secret"] = cfg["webhook_secret"]

    headers = {"Content-Type": "application/json", "User-Agent": "ParkKaro/2.0"}
    if _EMAIL_HTTP_CLIENT is not None:
        resp = _EMAIL_HTTP_CLIENT.post(cfg["webhook_url"], json=payload, headers=headers, timeout=15.0)
        _validate_webhook_response(resp.status_code, str(resp.url or ""), (resp.text or "").strip())
        return

    req = urllib.request.Request(
        cfg["webhook_url"],
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15.0) as resp:
            raw_body = resp.read().decode("utf-8", errors="replace").strip()
            _validate_webhook_response(resp.status, resp.geturl() or "", raw_body)
    except urllib.error.HTTPError as exc:
        raise EmailDeliveryError(502, f"Email webhook failed ({exc.code}).") from exc


def _dispatch_email(*, to_email: str, subject: str, text_body: str, html_body: str) -> str:
    cfg = _resolve_email_config()
    try:
        if cfg["webhook_url"] and cfg["webhook_url"].startswith(("https://", "http://")):
            _send_via_webhook(cfg, to_email, subject, text_body, html_body)
            return "webhook"
        if cfg["resend_key"] and cfg["mail_from"]:
            _send_via_resend(cfg, to_email, subject, text_body, html_body)
            return "resend"
        if cfg["brevo_key"] and cfg["mail_from"]:
            _send_via_brevo(cfg, to_email, subject, text_body, html_body)
            return "brevo"
        if cfg["smtp_host"] and cfg["smtp_user"] and cfg["smtp_password"]:
            _send_via_smtp(cfg, to_email, subject, text_body, html_body)
            return "smtp"
    except EmailDeliveryError:
        raise
    except Exception as exc:
        raise EmailDeliveryError(
            502,
            f"Unable to deliver email right now: {type(exc).__name__}",
        ) from exc

    raise EmailDeliveryError(503, UNCONFIGURED_EMAIL_DETAIL)


def send_verification_email(
    *,
    to_email: str,
    code: str,
    full_name: Optional[str] = None,
    expires_minutes: Optional[int] = None,
) -> str:
    """Send the 6-digit signup email verification OTP."""
    ttl = expires_minutes or settings.otp_expire_minutes
    subject, text_body, html_body = _build_otp_content(
        full_name=full_name,
        code=code,
        expires_minutes=ttl,
        subject=f"{code} is your ParkKaro verification code",
        intro_text="Use the 6-digit code below to verify your email and activate your ParkKaro account:",
    )
    return _dispatch_email(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )


def send_password_reset_email(
    *,
    to_email: str,
    code: str,
    full_name: Optional[str] = None,
    expires_minutes: Optional[int] = None,
) -> str:
    """Send a 6-digit password reset OTP to the user's email address."""
    ttl = expires_minutes or settings.otp_expire_minutes
    subject, text_body, html_body = _build_otp_content(
        full_name=full_name,
        code=code,
        expires_minutes=ttl,
        subject=f"{code} is your ParkKaro password reset code",
        intro_text="Use the 6-digit code below to reset your ParkKaro account password:",
    )
    return _dispatch_email(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )


def send_phone_fallback_email(
    *,
    to_email: str,
    code: str,
    phone_number: str,
    full_name: Optional[str] = None,
    expires_minutes: Optional[int] = None,
) -> str:
    """Send a 6-digit mobile verification OTP to the signed-in user's verified email when trial SMS is blocked."""
    ttl = expires_minutes or settings.otp_expire_minutes
    subject, text_body, html_body = _build_otp_content(
        full_name=full_name,
        code=code,
        expires_minutes=ttl,
        subject=f"{code} is your ParkKaro mobile verification code",
        intro_text=(
            f"Direct SMS to {phone_number} was blocked by trial carrier limits. "
            f"Enter the 6-digit code below to verify {phone_number} and complete your booking:"
        ),
    )
    return _dispatch_email(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )
