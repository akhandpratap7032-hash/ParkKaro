"""Password hashing, JWT session cookies, and Supabase-backed login rate limiting."""

from datetime import datetime, timedelta, timezone
import re
import threading
import time
from typing import Optional

import bcrypt
import jwt
from fastapi import HTTPException, Request, Response, status
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from config import settings
from db_models import LoginAttempt, User

# Precomputed valid bcrypt hash used to normalize timing when an email is unknown.
_DUMMY_BCRYPT_HASH = bcrypt.hashpw(b"parkkaro-timing-equalizer-password", bcrypt.gensalt(rounds=10)).decode("utf-8")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_INDIAN_MOBILE_RE = re.compile(r"^[6-9]\d{9}$")
_E164_PHONE_RE = re.compile(r"^\+[1-9]\d{7,14}$")
_PRUNE_LOCK = threading.Lock()
_LAST_ATTEMPT_PRUNE_MONO: float = 0.0


def normalize_email(email: str) -> str:
    """Normalize and trim email addresses consistently."""
    return (email or "").strip().lower()


def normalize_phone_lookup(phone: str | None) -> str | None:
    """Normalize an Indian (+91/0/91/10-digit) or E.164 mobile string to canonical E.164 form."""
    raw = (phone or "").strip()
    if not raw:
        return None
    cleaned = re.sub(r"^tel:\s*", "", raw, flags=re.IGNORECASE)
    compact = re.sub(r"[\s().\-/\u00A0\u200B-\u200F\u2010-\u2015\u2212\u202A-\u202E\u2066-\u2069\uFEFF]+", "", cleaned)
    if not compact:
        return None
    if compact.startswith("00"):
        compact = "+" + compact[2:]
    if compact.startswith("+"):
        if compact.startswith("+91"):
            national = compact[3:].lstrip("0")
            return f"+91{national}" if _INDIAN_MOBILE_RE.match(national) else None
        return compact if _E164_PHONE_RE.match(compact) else None
    digits = compact
    if not digits.isdigit():
        return None
    if len(digits) == 10 and _INDIAN_MOBILE_RE.match(digits):
        return f"+91{digits}"
    if digits.startswith("0"):
        stripped = digits.lstrip("0")
        if len(stripped) == 10 and _INDIAN_MOBILE_RE.match(stripped):
            return f"+91{stripped}"
    if digits.startswith("91"):
        national = digits[2:].lstrip("0")
        if len(national) == 10 and _INDIAN_MOBILE_RE.match(national):
            return f"+91{national}"
    return None


def phone_lookup_variants(phone: str | None) -> list[str]:
    """Return canonical E.164 and legacy format variants for DB lookup and matching."""
    norm = normalize_phone_lookup(phone)
    raw = (phone or "").strip()
    if not norm:
        return [raw] if raw else []
    variants = [norm]
    if norm.startswith("+91") and len(norm) == 13:
        nat = norm[3:]
        variants.extend([nat, f"0{nat}", f"91{nat}", f"+91 {nat}"])
    else:
        variants.append(norm.lstrip("+"))
    if raw and raw not in variants:
        variants.append(raw)
    return variants


def _describe_phone_validation_error(raw: str) -> str:
    """Return an actionable validation error showing digit count or prefix issues."""
    cleaned = re.sub(r"^tel:\s*", "", (raw or "").strip(), flags=re.IGNORECASE)
    compact = re.sub(
        r"[\s().\-/\u00A0\u200B-\u200F\u2010-\u2015\u2212\u202A-\u202E\u2066-\u2069\uFEFF]+",
        "",
        cleaned,
    )
    if compact.startswith("00"):
        compact = "+" + compact[2:]
    if compact.startswith("+91"):
        nat = compact[3:].lstrip("0")
        if nat.isdigit() and len(nat) != 10:
            return f"Enter 10 digits after +91 (you entered {len(nat)} digits)."
        return "10-digit Indian mobile numbers after +91 must start with 6-9."
    if compact.startswith("+"):
        return "Enter a valid E.164 international mobile number (e.g. +919876543210)."
    if compact.isdigit():
        if len(compact) == 10 and not _INDIAN_MOBILE_RE.match(compact):
            return "10-digit Indian mobile numbers must start with 6, 7, 8, or 9 (or prefix +countrycode...)."
        if len(compact) != 10:
            return (
                f"You entered {len(compact)} digits. "
                "Enter a 10-digit Indian mobile number (starting with 6-9) or E.164 number (+countrycode...)."
            )
    return "Please enter a valid 10-digit Indian mobile number (starting with 6-9) or E.164 number (+countrycode...)."


def validate_phone_number(phone: str | None, *, required: bool = False) -> str | None:
    """Validate and canonicalize Indian (+91) or E.164 mobile numbers."""
    raw = (phone or "").strip()
    if not raw:
        if required:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Please provide a valid mobile number.",
            )
        return None
    normalized = normalize_phone_lookup(raw)
    if not normalized:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=_describe_phone_validation_error(raw),
        )
    return normalized


_VEHICLE_PLATE_RE = re.compile(r"^[A-Z0-9][A-Z0-9 -]{3,18}[A-Z0-9]$")


def validate_vehicle_number(vehicle_number: str | None, *, required: bool = False) -> str | None:
    """Normalize and validate an Indian/standard vehicle registration plate."""
    raw = re.sub(r"\s+", " ", (vehicle_number or "").strip()).upper()
    if not raw:
        if required:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Please enter your vehicle registration number (e.g. MP 09 AB 1234).",
            )
        return None
    compact = re.sub(r"[\s-]+", "", raw)
    if (
        len(compact) < 5
        or len(compact) > 15
        or not _VEHICLE_PLATE_RE.match(raw)
        or not any(ch.isalpha() for ch in compact)
        or not any(ch.isdigit() for ch in compact)
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Please enter a valid vehicle number containing letters and digits (e.g. MP 09 AB 1234).",
        )
    return raw


def validate_email_format(email: str) -> str:
    """Validate normalized email format or raise 422."""
    cleaned = normalize_email(email)
    if not cleaned or len(cleaned) > 254 or not _EMAIL_RE.match(cleaned):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Please provide a valid email address.",
        )
    return cleaned


def validate_password_strength(password: str, min_length: int = 8) -> str:
    """Validate minimum password complexity rules."""
    if not password or len(password) < min_length or len(password) > 128:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Password must be between {min_length} and 128 characters.",
        )
    has_letter = any(c.isalpha() for c in password)
    has_digit = any(c.isdigit() for c in password)
    if not (has_letter and has_digit):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Password must include both letters and numbers.",
        )
    return password


def hash_password(password: str) -> str:
    """Hash a plaintext password with bcrypt."""
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=10))
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Constant-time bcrypt comparison against stored password hash."""
    if not plain_password or not password_hash:
        bcrypt.checkpw(b"invalid", _DUMMY_BCRYPT_HASH.encode("utf-8"))
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def dummy_password_check(plain_password: str) -> None:
    """Spend equal bcrypt work when a login email does not exist."""
    try:
        bcrypt.checkpw((plain_password or "").encode("utf-8"), _DUMMY_BCRYPT_HASH.encode("utf-8"))
    except ValueError:
        pass


_EPHEMERAL_FALLBACK_JWT_SECRET: str | None = None


def _require_jwt_secret() -> str:
    global _EPHEMERAL_FALLBACK_JWT_SECRET
    secret = (settings.jwt_secret or "").strip()
    if secret:
        return secret
    if _EPHEMERAL_FALLBACK_JWT_SECRET is None:
        import secrets as _secrets
        _EPHEMERAL_FALLBACK_JWT_SECRET = _secrets.token_urlsafe(48)
        print("⚠️ JWT_SECRET not configured; using ephemeral per-process runtime secret.")
    return _EPHEMERAL_FALLBACK_JWT_SECRET


def create_access_token(user_id: int, role: str) -> str:
    """Issue a signed short-lived JWT containing user ID and role."""
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, _require_jwt_secret(), algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    """Verify JWT signature and expiration; raise ValueError on any failure."""
    try:
        return jwt.decode(
            token,
            _require_jwt_secret(),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "role", "exp", "iat"]},
        )
    except (jwt.PyJWTError, RuntimeError) as exc:
        raise ValueError("Invalid or expired session token") from exc


def _should_use_secure_cookie(request: Optional[Request] = None) -> bool:
    """Use Secure cookies whenever configured, relaxing only for plain HTTP on localhost/127.0.0.1."""
    if not settings.cookie_secure:
        return False
    if request is not None:
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").strip().lower()
        host = (request.url.hostname or "").strip().lower()
        if proto == "http" and host in ("localhost", "127.0.0.1"):
            return False
    return True


def set_auth_cookie(response: Response, token: str, request: Optional[Request] = None) -> None:
    """Attach the session token strictly as an HttpOnly, SameSite, Secure cookie."""
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        secure=_should_use_secure_cookie(request),
        samesite=settings.cookie_samesite,
        max_age=settings.jwt_expire_minutes * 60,
        path="/",
    )


def clear_auth_cookie(response: Response, request: Optional[Request] = None) -> None:
    """Clear the authentication cookie on logout."""
    response.delete_cookie(
        key=settings.cookie_name,
        httponly=True,
        secure=_should_use_secure_cookie(request),
        samesite=settings.cookie_samesite,
        path="/",
    )


def _clean_attempt_email(raw_email: str, user: Optional[User] = None) -> str:
    if user and getattr(user, "email", None):
        return normalize_email(user.email)[:254]
    cleaned = normalize_email(raw_email)
    for prefix in ("verify:", "resend:", "forgot:", "reset:", "sms:", "verify_sms:"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix):]
            break
    return (cleaned or "unknown")[:254]


def _rate_key_filter(rate_key: str):
    return or_(
        LoginAttempt.rate_limit_key == rate_key,
        (LoginAttempt.rate_limit_key.is_(None)) & (LoginAttempt.email == rate_key),
    )


def check_login_rate_limit(
    db: Session,
    ip_address: str,
    email: str,
    *,
    auth_method: str = "password",
    user: Optional[User] = None,
    identifier: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> int:
    """Enforce login rate limits in a single query without deleting attempt history."""
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(seconds=settings.login_rate_limit_window_sec)
    ip_key = (ip_address or "unknown")[:64]
    rate_key = normalize_email(email)[:254]

    row = db.query(
        func.coalesce(func.sum(case((_rate_key_filter(rate_key), 1), else_=0)), 0),
        func.count(LoginAttempt.id),
    ).filter(
        LoginAttempt.ip_address == ip_key,
        LoginAttempt.rate_limit_active.is_(True),
        LoginAttempt.created_at >= window_start,
    ).first()

    pair_count = int(row[0] or 0) if row else 0
    ip_count = int(row[1] or 0) if row else 0

    if pair_count >= settings.login_rate_limit_max or ip_count >= (settings.login_rate_limit_max * 3):
        record_login_attempt(
            db,
            ip_address=ip_key,
            email=rate_key,
            status_value="rate_limited",
            auth_method=auth_method,
            user=user,
            identifier=identifier or rate_key,
            failure_reason="Too many login attempts (rate limited)",
            user_agent=user_agent,
            rate_limit_key=rate_key,
            rate_limit_active=False,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please wait a minute before trying again.",
        )
    return ip_count


def record_login_attempt(
    db: Session,
    *,
    ip_address: str,
    email: str,
    status_value: str = "failed",
    auth_method: str = "password",
    user: Optional[User] = None,
    identifier: Optional[str] = None,
    failure_reason: Optional[str] = None,
    user_agent: Optional[str] = None,
    rate_limit_key: Optional[str] = None,
    rate_limit_active: bool = False,
    commit: bool = True,
) -> LoginAttempt:
    """Persist a login/auth attempt with user details and recent timestamp in Supabase PostgreSQL."""
    now = datetime.now(timezone.utc)
    ip_key = (ip_address or "unknown")[:64]
    resolved_email = _clean_attempt_email(email, user=user)
    rk = normalize_email(rate_limit_key or email)[:254]
    ident = (identifier if identifier is not None else resolved_email)[:255]

    if user is not None:
        user.last_attempt_at = now
        user.last_attempt_status = status_value[:32]
        user.login_attempt_count = int(getattr(user, "login_attempt_count", 0) or 0) + 1
        if status_value == "success":
            user.last_login_at = now
            user.last_login_method = auth_method[:32]
            user.last_login_ip = ip_key
    entry = LoginAttempt(
        user_id=user.id if user is not None else None,
        identifier=ident or None,
        email=resolved_email,
        full_name=(user.full_name[:120] if user and user.full_name else None),
        phone_number=(user.phone_number[:30] if user and user.phone_number else None),
        vehicle_number=(user.vehicle_number[:30] if user and user.vehicle_number else None),
        role=(user.role[:32] if user and user.role else None),
        auth_method=(auth_method or "password")[:32],
        status=(status_value or "failed")[:32],
        failure_reason=(failure_reason[:255] if failure_reason else None),
        ip_address=ip_key,
        user_agent=(user_agent[:255] if user_agent else None),
        rate_limit_key=rk or None,
        rate_limit_active=bool(rate_limit_active),
        recent_attempt_at=now,
        created_at=now,
    )
    db.add(entry)
    if commit:
        db.commit()
    else:
        db.flush()
    return entry


def record_failed_login(
    db: Session,
    ip_address: str,
    email: str,
    *,
    user: Optional[User] = None,
    identifier: Optional[str] = None,
    auth_method: str = "password",
    failure_reason: Optional[str] = "Invalid credentials",
    status_value: str = "failed",
    user_agent: Optional[str] = None,
    rate_limit_key: Optional[str] = None,
    commit: bool = True,
) -> LoginAttempt:
    """Persist a failed login/auth attempt into Supabase PostgreSQL."""
    return record_login_attempt(
        db,
        ip_address=ip_address,
        email=email,
        status_value=status_value,
        auth_method=auth_method,
        user=user,
        identifier=identifier,
        failure_reason=failure_reason,
        user_agent=user_agent,
        rate_limit_key=rate_limit_key,
        rate_limit_active=True,
        commit=commit,
    )


def clear_login_failures(
    db: Session,
    ip_address: str,
    email: str,
    *,
    user_id: Optional[int] = None,
    commit: bool = True,
) -> None:
    """Reset active failed-attempt rate limits after successful auth without deleting history."""
    ip_key = (ip_address or "unknown")[:64]
    rate_key = normalize_email(email)[:254]
    target_filter = (
        or_(_rate_key_filter(rate_key), LoginAttempt.user_id == user_id)
        if user_id is not None
        else _rate_key_filter(rate_key)
    )
    db.query(LoginAttempt).filter(
        LoginAttempt.ip_address == ip_key,
        target_filter,
        LoginAttempt.rate_limit_active.is_(True),
    ).update({"rate_limit_active": False}, synchronize_session=False)
    if commit:
        db.commit()


def prune_expired_login_attempts(
    db: Session,
    *,
    retention_days: Optional[int] = None,
    commit: bool = True,
) -> int:
    """Remove login_attempts rows older than retention_days (default 2 days) to bound DB storage."""
    days = int(retention_days if retention_days is not None else settings.login_attempt_retention_days)
    if days <= 0:
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    deleted = (
        db.query(LoginAttempt)
        .filter(
            or_(
                LoginAttempt.recent_attempt_at < cutoff,
                (LoginAttempt.recent_attempt_at.is_(None)) & (LoginAttempt.created_at < cutoff),
            )
        )
        .delete(synchronize_session=False)
    )
    if commit:
        db.commit()
    return int(deleted or 0)


def prune_expired_login_attempts_if_due(db: Session, *, interval_sec: float = 3600.0) -> int:
    """Prune expired (>2 day) login_attempts at most once per interval inside background work."""
    global _LAST_ATTEMPT_PRUNE_MONO
    now_mono = time.monotonic()
    if _LAST_ATTEMPT_PRUNE_MONO > 0 and (now_mono - _LAST_ATTEMPT_PRUNE_MONO) < interval_sec:
        return 0
    with _PRUNE_LOCK:
        now_mono = time.monotonic()
        if _LAST_ATTEMPT_PRUNE_MONO > 0 and (now_mono - _LAST_ATTEMPT_PRUNE_MONO) < interval_sec:
            return 0
        _LAST_ATTEMPT_PRUNE_MONO = now_mono
    return prune_expired_login_attempts(db, commit=True)
