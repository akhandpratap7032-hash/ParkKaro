"""Server-side verification of Supabase OAuth user tokens for Google Sign-In."""

from typing import Optional
from urllib.parse import urlparse

from fastapi import HTTPException, status
import httpx

from auth.security import validate_email_format
from config import settings

# Keep a pooled keep-alive client so repeated OAuth token checks reuse warm TLS sockets.
_supabase_http_client = httpx.Client(
    timeout=httpx.Timeout(6.0, connect=3.0),
    limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
)


def _sanitize_avatar_url(raw_url: object) -> Optional[str]:
    """Return a validated HTTP(S) avatar URL up to 1024 chars, or None."""
    if not isinstance(raw_url, str):
        return None
    cleaned = raw_url.strip()
    if not cleaned or len(cleaned) > 1024:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        return None
    return cleaned


def verify_supabase_oauth_token(access_token: str) -> dict:
    """Verify a Supabase Auth access token via /auth/v1/user and return verified identity."""
    token = (access_token or "").strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing OAuth access token.",
        )

    supabase_url = (settings.supabase_url or "").strip().rstrip("/")
    supabase_key = (settings.supabase_anon_key or "").strip()
    if not supabase_url or not supabase_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google Sign-In is not configured on this server.",
        )

    try:
        resp = _supabase_http_client.get(
            f"{supabase_url}/auth/v1/user",
            headers={
                "apikey": supabase_key,
                "Authorization": f"Bearer {token}",
            },
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Unable to verify Google login right now ({type(exc).__name__}).",
        ) from exc

    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Google session. Please try signing in again.",
        )

    data = resp.json()
    raw_email = data.get("email")
    if not raw_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google account did not share an email address.",
        )

    clean_email = validate_email_format(raw_email)
    user_meta = data.get("user_metadata") or {}
    email_confirmed = bool(
        data.get("email_confirmed_at")
        or data.get("confirmed_at")
        or user_meta.get("email_verified")
    )
    if not email_confirmed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your Google email address is not verified.",
        )

    raw_name = (user_meta.get("full_name") or user_meta.get("name") or "").strip()
    avatar_url = _sanitize_avatar_url(user_meta.get("avatar_url")) or _sanitize_avatar_url(
        user_meta.get("picture")
    )
    return {
        "email": clean_email,
        "full_name": raw_name[:120] if raw_name else None,
        "avatar_url": avatar_url,
        "provider_id": data.get("id"),
    }
