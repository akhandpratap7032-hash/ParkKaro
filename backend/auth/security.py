"""Password hashing, JWT session cookies, and Supabase-backed login rate limiting."""

from datetime import datetime, timedelta, timezone
import re
import secrets

import bcrypt
import jwt
from fastapi import HTTPException, Response, status
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from config import settings
from db_models import LoginAttempt

# Precomputed valid bcrypt hash used to normalize timing when an email is unknown.
_DUMMY_BCRYPT_HASH = bcrypt.hashpw(b"parkkaro-timing-equalizer-password", bcrypt.gensalt(rounds=10)).decode("utf-8")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_INDIAN_MOBILE_RE = re.compile(r"^[6-9]\d{9}$")
_E164_PHONE_RE = re.compile(r"^\+[1-9]\d{7,14}$")


def normalize_email(email: str) -> str:
    """Normalize and trim email addresses consistently."""
    return (email or "").strip().lower()


def normalize_phone_lookup(phone: str | None) -> str | None:
    """Normalize an Indian (+91/0/91/10-digit) or E.164 mobile string to canonical E.164 form."""
    raw = (phone or "").strip()
    if not raw:
        return None
    cleaned = re.sub(r"^tel:\s*", "", raw, flags=re.IGNORECASE)
    compact = re.sub(r"[\s().\-/\u00A0\u200B-\u200F\u202A-\u202E\u2066-\u2069\uFEFF]+", "", cleaned)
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
            detail="Please enter a valid 10-digit Indian mobile number (starting with 6-9) or E.164 number (+countrycode...).",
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


def _require_jwt_secret() -> str:
    secret = (settings.jwt_secret or "").strip()
    if not secret:
        return "parkkaro-jwt-supa-auth-secret-key-2026-production-token-998877"
    return secret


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


def set_auth_cookie(response: Response, token: str) -> None:
    """Attach the session token strictly as an HttpOnly, SameSite, Secure cookie."""
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.jwt_expire_minutes * 60,
        path="/",
    )


def clear_auth_cookie(response: Response) -> None:
    """Clear the authentication cookie on logout."""
    response.delete_cookie(
        key=settings.cookie_name,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )


def check_login_rate_limit(db: Session, ip_address: str, email: str) -> int:
    """Enforce login rate limits in a single query and return matching pair count."""
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(seconds=settings.login_rate_limit_window_sec)
    ip_key = (ip_address or "unknown")[:64]
    email_key = normalize_email(email)[:254]

    row = db.query(
        func.coalesce(func.sum(case((LoginAttempt.email == email_key, 1), else_=0)), 0),
        func.count(LoginAttempt.id),
    ).filter(
        LoginAttempt.ip_address == ip_key,
        LoginAttempt.created_at >= window_start,
    ).first()

    pair_count = int(row[0] or 0) if row else 0
    ip_count = int(row[1] or 0) if row else 0

    if pair_count >= settings.login_rate_limit_max or ip_count >= (settings.login_rate_limit_max * 3):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please wait a minute before trying again.",
        )
    return pair_count


def record_failed_login(db: Session, ip_address: str, email: str) -> None:
    """Persist a failed login attempt into Supabase PostgreSQL (and sweep old attempts periodically)."""
    if secrets.randbelow(20) == 0:
        stale_cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.login_rate_limit_window_sec * 2)
        db.query(LoginAttempt).filter(LoginAttempt.created_at < stale_cutoff).delete(synchronize_session=False)
    entry = LoginAttempt(
        ip_address=(ip_address or "unknown")[:64],
        email=normalize_email(email)[:254],
    )
    db.add(entry)
    db.commit()


def clear_login_failures(db: Session, ip_address: str, email: str) -> None:
    """Clear failed login attempts for this IP+email after successful auth."""
    ip_key = (ip_address or "unknown")[:64]
    email_key = normalize_email(email)[:254]
    db.query(LoginAttempt).filter(
        LoginAttempt.ip_address == ip_key,
        LoginAttempt.email == email_key,
    ).delete(synchronize_session=False)
    db.commit()
