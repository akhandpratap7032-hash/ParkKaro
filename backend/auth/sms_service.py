"""Outbound SMS OTP delivery service (HTTPS SMS Webhook, Twilio, or Fast2SMS)."""

import base64
import json
import os
from typing import Optional
import urllib.error
import urllib.parse
import urllib.request

from config import settings

UNCONFIGURED_SMS_DETAIL = (
    "SMS OTP delivery is not configured on the server yet. "
    "Add SMS_WEBHOOK_URL, TWILIO_ACCOUNT_SID + TWILIO_AUTH_TOKEN + TWILIO_FROM_NUMBER, "
    "or FAST2SMS_API_KEY in Railway Variables to enable live SMS verification."
)


class SMSDeliveryError(Exception):
    """Raised when SMS OTP delivery is unconfigured or rejected by the gateway."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _env_or_setting(env_name: str, default: str = "") -> str:
    val = os.getenv(env_name)
    if val is not None and val.strip():
        return val.strip()
    return (default or "").strip()


def _resolve_sms_config() -> dict:
    return {
        "webhook_url": _env_or_setting("SMS_WEBHOOK_URL", settings.sms_webhook_url),
        "webhook_secret": _env_or_setting("SMS_WEBHOOK_SECRET", settings.sms_webhook_secret),
        "twilio_sid": _env_or_setting("TWILIO_ACCOUNT_SID", settings.twilio_account_sid),
        "twilio_token": _env_or_setting("TWILIO_AUTH_TOKEN", settings.twilio_auth_token),
        "twilio_from": _env_or_setting("TWILIO_FROM_NUMBER", settings.twilio_from_number),
        "twilio_verify_sid": _env_or_setting("TWILIO_VERIFY_SERVICE_SID", settings.twilio_verify_service_sid),
        "fast2sms_key": _env_or_setting("FAST2SMS_API_KEY", settings.fast2sms_api_key),
    }


def is_sms_configured() -> bool:
    """Return True when at least one outbound SMS gateway is configured."""
    cfg = _resolve_sms_config()
    has_webhook = bool(cfg["webhook_url"] and cfg["webhook_url"].startswith(("https://", "http://")))
    has_twilio = bool(cfg["twilio_sid"] and cfg["twilio_token"] and (cfg["twilio_verify_sid"] or cfg["twilio_from"]))
    has_fast2sms = bool(cfg["fast2sms_key"])
    return has_webhook or has_twilio or has_fast2sms


def _send_via_webhook(cfg: dict, to_phone: str, code: str, message: str) -> None:
    payload = {"to": to_phone, "code": code, "message": message}
    headers = {"Content-Type": "application/json", "User-Agent": "ParkKaro/2.0"}
    if cfg["webhook_secret"]:
        payload["secret"] = cfg["webhook_secret"]
        headers["X-Webhook-Secret"] = cfg["webhook_secret"]
    req = urllib.request.Request(
        cfg["webhook_url"],
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15.0) as resp:
            final_url = resp.geturl() or ""
            raw = resp.read().decode("utf-8", errors="replace").strip()
            if "accounts.google.com" in final_url:
                raise SMSDeliveryError(
                    502,
                    "Google Apps Script webhook redirected to Google login. Redeploy the Web App with Who has access: Anyone.",
                )
            if resp.status >= 400:
                raise SMSDeliveryError(502, f"SMS webhook rejected request ({resp.status}).")
            if raw.startswith("{"):
                parsed = json.loads(raw)
                if parsed.get("ok") is False or parsed.get("status") == "error":
                    raise SMSDeliveryError(
                        502,
                        str(parsed.get("error") or parsed.get("message") or "SMS webhook returned an error."),
                    )
    except urllib.error.HTTPError as exc:
        raise SMSDeliveryError(502, f"SMS webhook failed ({exc.code}).") from exc


def _clean_twilio_from(raw_from: str) -> str:
    cleaned = "".join(ch for ch in (raw_from or "").strip() if ch.isdigit() or ch == "+")
    if cleaned and not cleaned.startswith("+"):
        if len(cleaned) == 10 and cleaned[0] in "6789":
            cleaned = "+91" + cleaned
        elif len(cleaned) == 10:
            cleaned = "+1" + cleaned
        else:
            cleaned = "+" + cleaned
    return cleaned


def _twilio_auth_header(cfg: dict) -> str:
    raw = f"{cfg['twilio_sid']}:{cfg['twilio_token']}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


def _parse_twilio_http_error(exc: urllib.error.HTTPError, to_phone: str) -> SMSDeliveryError:
    tw_code = None
    tw_msg = ""
    try:
        raw_err = exc.read().decode("utf-8", errors="replace").strip()
        if raw_err.startswith("{"):
            parsed = json.loads(raw_err)
            tw_code = parsed.get("code")
            tw_msg = str(parsed.get("message") or "").strip()
    except Exception:
        pass
    if tw_code == 21408 or tw_code == 60200 and "permission" in tw_msg.lower():
        return SMSDeliveryError(
            502,
            "Twilio Geo-Permissions for India (+91) are disabled. Enable India under Messaging -> Settings -> Geo Permissions in Twilio Console.",
        )
    if tw_code == 21608 or "verified" in tw_msg.lower():
        return SMSDeliveryError(
            502,
            f"Twilio trial accounts can only text Verified Caller IDs / testers. Add {to_phone} under Verified testers in Twilio Console.",
        )
    if tw_code == 20003 or exc.code == 401:
        return SMSDeliveryError(
            502,
            "Twilio rejected credentials. Check TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN in Railway Variables.",
        )
    detail = f"Twilio SMS error ({exc.code}): {tw_msg}" if tw_msg else f"Twilio SMS error ({exc.code})."
    return SMSDeliveryError(502, detail)


def _send_via_twilio(cfg: dict, to_phone: str, message: str) -> None:
    sid = cfg["twilio_sid"]
    from_number = _clean_twilio_from(cfg["twilio_from"])
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
    form = urllib.parse.urlencode(
        {"To": to_phone, "From": from_number, "Body": message}
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=form,
        headers={
            "Authorization": _twilio_auth_header(cfg),
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "ParkKaro/2.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            if resp.status >= 400:
                raise SMSDeliveryError(502, f"Twilio rejected SMS request ({resp.status}).")
    except urllib.error.HTTPError as exc:
        raise _parse_twilio_http_error(exc, to_phone) from exc


def _discover_verify_service_sid(cfg: dict) -> str:
    if cfg["twilio_verify_sid"]:
        return cfg["twilio_verify_sid"]
    auth_header = _twilio_auth_header(cfg)
    list_req = urllib.request.Request(
        "https://verify.twilio.com/v2/Services?PageSize=20",
        headers={"Authorization": auth_header, "User-Agent": "ParkKaro/2.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(list_req, timeout=10.0) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            services = data.get("services") or []
            if services and services[0].get("sid"):
                return str(services[0]["sid"]).strip()
    except Exception:
        pass

    create_req = urllib.request.Request(
        "https://verify.twilio.com/v2/Services",
        data=urllib.parse.urlencode({"FriendlyName": "ParkKaro"}).encode("utf-8"),
        headers={
            "Authorization": auth_header,
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "ParkKaro/2.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(create_req, timeout=10.0) as resp:
            created = json.loads(resp.read().decode("utf-8", errors="replace"))
            if created.get("sid"):
                return str(created["sid"]).strip()
    except Exception:
        pass
    return ""


def _send_via_twilio_verify(cfg: dict, to_phone: str, service_sid: str) -> None:
    url = f"https://verify.twilio.com/v2/Services/{service_sid}/Verifications"
    form = urllib.parse.urlencode({"To": to_phone, "Channel": "sms"}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=form,
        headers={
            "Authorization": _twilio_auth_header(cfg),
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "ParkKaro/2.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            if resp.status >= 400:
                raise SMSDeliveryError(502, f"Twilio Verify rejected SMS request ({resp.status}).")
    except urllib.error.HTTPError as exc:
        raise _parse_twilio_http_error(exc, to_phone) from exc


def verify_twilio_otp_code(*, to_phone: str, code: str) -> bool:
    """Validate an SMS OTP code via Twilio Verify API."""
    cfg = _resolve_sms_config()
    if not (cfg["twilio_sid"] and cfg["twilio_token"]):
        raise SMSDeliveryError(503, UNCONFIGURED_SMS_DETAIL)
    service_sid = _discover_verify_service_sid(cfg)
    if not service_sid:
        raise SMSDeliveryError(
            502,
            "Twilio Verify Service SID not found. Set TWILIO_VERIFY_SERVICE_SID (VA...) in Railway Variables.",
        )
    url = f"https://verify.twilio.com/v2/Services/{service_sid}/VerificationCheck"
    form = urllib.parse.urlencode({"To": to_phone, "Code": code}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=form,
        headers={
            "Authorization": _twilio_auth_header(cfg),
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "ParkKaro/2.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return data.get("status") == "approved" or data.get("valid") is True
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return False
        raise _parse_twilio_http_error(exc, to_phone) from exc


def _send_via_fast2sms(cfg: dict, to_phone: str, code: str) -> None:
    if not to_phone.startswith("+91") or len(to_phone) != 13:
        raise SMSDeliveryError(422, "Fast2SMS supports 10-digit Indian (+91) mobile numbers only.")
    indian_10 = to_phone[3:]
    req = urllib.request.Request(
        "https://www.fast2sms.com/dev/bulkV2",
        data=json.dumps({
            "route": "otp",
            "variables_values": code,
            "numbers": indian_10,
        }).encode("utf-8"),
        headers={
            "authorization": cfg["fast2sms_key"],
            "Content-Type": "application/json",
            "User-Agent": "ParkKaro/2.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            if resp.status >= 400:
                raise SMSDeliveryError(502, f"Fast2SMS rejected SMS request ({resp.status}).")
    except urllib.error.HTTPError as exc:
        raise SMSDeliveryError(502, f"Fast2SMS error ({exc.code}).") from exc


def send_phone_verification_sms(
    *,
    to_phone: str,
    code: str,
    expires_minutes: Optional[int] = None,
) -> str:
    """Deliver a 6-digit phone verification OTP via the configured SMS provider."""
    cfg = _resolve_sms_config()
    ttl = expires_minutes or settings.otp_expire_minutes
    message = f"Your ParkKaro phone verification code is {code}. Valid for {ttl} minutes."

    try:
        # Prefer direct real cellular SMS gateways over webhook test/relay if both exist in Railway
        if cfg["twilio_sid"] and cfg["twilio_token"]:
            if cfg["twilio_verify_sid"]:
                _send_via_twilio_verify(cfg, to_phone, cfg["twilio_verify_sid"])
                return "twilio_verify"
            if cfg["twilio_from"]:
                try:
                    _send_via_twilio(cfg, to_phone, message)
                    return "twilio"
                except SMSDeliveryError as tw_exc:
                    msg_lower = tw_exc.detail.lower()
                    if "predefined" in msg_lower or "template" in msg_lower:
                        verify_sid = _discover_verify_service_sid(cfg)
                        if verify_sid:
                            _send_via_twilio_verify(cfg, to_phone, verify_sid)
                            return "twilio_verify"
                        raise SMSDeliveryError(
                            502,
                            "Twilio Limited trial only permits predefined templates on Messages API and auto-discovery of Verify Service returned empty. Copy your Verify Service SID (VA... from Twilio Console -> Identity -> Verify -> Overview) and set TWILIO_VERIFY_SERVICE_SID in Railway Variables.",
                        ) from tw_exc
                    raise
        if cfg["fast2sms_key"]:
            _send_via_fast2sms(cfg, to_phone, code)
            return "fast2sms"
        if cfg["webhook_url"] and cfg["webhook_url"].startswith(("https://", "http://")):
            _send_via_webhook(cfg, to_phone, code, message)
            return "webhook"
    except SMSDeliveryError:
        raise
    except Exception as exc:
        raise SMSDeliveryError(502, f"Unable to deliver SMS right now: {type(exc).__name__}") from exc

    raise SMSDeliveryError(503, UNCONFIGURED_SMS_DETAIL)
