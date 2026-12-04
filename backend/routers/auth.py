"""Authentication routes: email-verified driver registration, 6-digit OTP verification, RBAC login, and session probe."""

from datetime import datetime, timedelta, timezone
import re
import secrets
from typing import Optional, Tuple

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from auth.dependencies import auth, is_guard_portal_authorized
from auth.email_service import (
    UNCONFIGURED_EMAIL_DETAIL,
    EmailDeliveryError,
    is_email_configured,
    send_password_reset_email,
    send_phone_fallback_email,
    send_verification_email,
)
from auth.logging_utils import extract_client_ip, extract_user_agent
from auth.security import (
    check_login_rate_limit,
    clear_auth_cookie,
    clear_login_failures,
    create_access_token,
    dummy_password_check,
    hash_password,
    normalize_phone_lookup,
    phone_lookup_variants,
    prune_expired_login_attempts_if_due,
    record_failed_login,
    record_login_attempt,
    set_auth_cookie,
    validate_email_format,
    validate_password_strength,
    validate_phone_number,
    validate_vehicle_number,
    verify_password,
)
from auth.sms_service import (
    UNCONFIGURED_SMS_DETAIL,
    SMSDeliveryError,
    is_sms_configured,
    send_phone_verification_sms,
    verify_twilio_otp_code,
)
from auth.supabase_oauth import verify_supabase_oauth_token
from config import settings
from database import SessionLocal, get_db
from db_models import User
from schemas import (
    AuthResponse,
    ForgotPasswordRequest,
    LoginRequest,
    PhoneSendOtpRequest,
    PhoneUpdateRequest,
    PhoneVerifyOtpRequest,
    ResendCodeRequest,
    ResetPasswordRequest,
    SignupRequest,
    SupabaseOAuthRequest,
    UserOut,
    UserVerify,
    VehicleUpdateRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _utc_aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _generate_otp() -> Tuple[str, datetime]:
    code = str(100000 + secrets.randbelow(900000))
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=settings.otp_expire_minutes)
    return code, expires_at


def _resend_wait_seconds(expires_at: Optional[datetime]) -> int:
    aware_exp = _utc_aware(expires_at)
    if not aware_exp:
        return 0
    ttl_seconds = settings.otp_expire_minutes * 60
    issued_at = aware_exp - timedelta(seconds=ttl_seconds)
    elapsed = (datetime.now(timezone.utc) - issued_at).total_seconds()
    remaining = int(settings.otp_resend_cooldown_sec - elapsed)
    return max(0, remaining)


def _build_auth_response(
    user: User,
    *,
    status_value: str,
    message: Optional[str] = None,
    token: Optional[str] = None,
) -> AuthResponse:
    guard_allowed = is_guard_portal_authorized(user)
    user_out = UserOut.from_orm(user)
    user_out.can_access_guard_portal = guard_allowed
    return AuthResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        avatar_url=getattr(user, "avatar_url", None),
        phone_number=user.phone_number,
        vehicle_number=user.vehicle_number,
        role=user.role,
        is_active=user.is_active,
        is_verified=bool(user.is_verified),
        is_phone_verified=bool(getattr(user, "is_phone_verified", False)),
        can_access_guard_portal=guard_allowed,
        created_at=user.created_at,
        status=status_value,
        message=message,
        user=user_out,
        token=token,
        verification_code_hint=None,
    )


def _send_otp_or_http_error(
    *,
    email: str,
    full_name: Optional[str],
    code: str,
    purpose: str = "verify",
) -> None:
    sender = send_password_reset_email if purpose == "reset" else send_verification_email
    try:
        sender(
            to_email=email,
            code=code,
            full_name=full_name,
            expires_minutes=settings.otp_expire_minutes,
        )
    except EmailDeliveryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


def _record_success_auth_bg(
    *,
    user_id: int,
    ip_address: str,
    email: str,
    identifier: Optional[str],
    auth_method: str,
    user_agent: Optional[str],
    rate_limit_key: str,
    clear_failures: bool,
) -> None:
    """Persist successful login attempt history and clear failure flags after response return."""
    bg_db = SessionLocal()
    try:
        if clear_failures:
            clear_login_failures(bg_db, ip_address, rate_limit_key, user_id=user_id, commit=False)
        user_row = bg_db.query(User).filter(User.id == user_id).first()
        record_login_attempt(
            bg_db,
            ip_address=ip_address,
            email=(user_row.email if user_row else email),
            status_value="success",
            auth_method=auth_method,
            user=user_row,
            identifier=identifier,
            failure_reason=None,
            user_agent=user_agent,
            rate_limit_key=rate_limit_key,
            rate_limit_active=False,
            commit=True,
        )
        prune_expired_login_attempts_if_due(bg_db)
    except Exception as exc:
        bg_db.rollback()
        print(f"Background login attempt logging warning: {type(exc).__name__}: {exc}")
    finally:
        bg_db.close()


def _apply_attempt_preview(
    auth_response: AuthResponse,
    *,
    ip_address: str,
    auth_method: str,
) -> AuthResponse:
    """Populate Pydantic user timestamp fields without synchronously writing to the database."""
    if auth_response.user is not None:
        now = datetime.now(timezone.utc)
        auth_response.user.last_attempt_at = now
        auth_response.user.last_attempt_status = "success"
        auth_response.user.last_login_at = now
        auth_response.user.last_login_method = auth_method[:32]
        auth_response.user.last_login_ip = (ip_address or "unknown")[:64]
        auth_response.user.login_attempt_count = int(auth_response.user.login_attempt_count or 0) + 1
    return auth_response


def _send_signup_otp_bg(*, email: str, full_name: Optional[str], code: str, expires_minutes: int) -> None:
    """Dispatch initial signup OTP email after returning the 201 response."""
    try:
        send_verification_email(
            to_email=email,
            code=code,
            full_name=full_name,
            expires_minutes=expires_minutes,
        )
    except Exception as exc:
        print(f"Background signup email warning: {type(exc).__name__}: {exc}")


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def signup(
    payload: SignupRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """
    Register a user account in Supabase as unverified and dispatch a 6-digit OTP email.
    No auth token or session cookie is issued until /api/auth/verify confirms the email OTP.
    """
    if not is_email_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=UNCONFIGURED_EMAIL_DETAIL,
        )

    clean_email = validate_email_format(payload.email)
    validate_password_strength(payload.password, min_length=8)

    clean_phone = validate_phone_number(payload.phone_number, required=False)
    clean_vehicle = payload.vehicle_number.strip().upper() if payload.vehicle_number else None
    if clean_vehicle == "":
        clean_vehicle = None
    clean_name = payload.full_name.strip() if payload.full_name else None
    if clean_name == "":
        clean_name = None

    existing = db.query(User).filter(User.email == clean_email).first()

    if existing:
        detail = (
            "An account with this email already exists."
            if existing.is_verified
            else "An unverified account with this email already exists. Open Verify Code to enter your OTP or resend it."
        )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)

    otp_code, expires_at = _generate_otp()
    pwd_hash = hash_password(payload.password)
    new_user = User(
        email=clean_email,
        full_name=clean_name,
        phone_number=clean_phone,
        vehicle_number=clean_vehicle,
        password_hash=pwd_hash,
        role="user",  # Never allow signup to escalate privileges
        is_active=True,
        is_verified=False,
        verification_code=otp_code,
        verification_expires_at=expires_at,
        verified_at=None,
        is_phone_verified=False,
    )

    try:
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database error during registration: {str(exc)}",
        )

    background_tasks.add_task(
        _send_signup_otp_bg,
        email=clean_email,
        full_name=clean_name,
        code=otp_code,
        expires_minutes=settings.otp_expire_minutes,
    )

    clear_auth_cookie(response, request=request)
    user_out = UserOut.from_orm(new_user)
    return AuthResponse(
        id=new_user.id,
        email=new_user.email,
        full_name=new_user.full_name,
        phone_number=new_user.phone_number,
        vehicle_number=new_user.vehicle_number,
        role=new_user.role,
        is_active=new_user.is_active,
        is_verified=False,
        created_at=new_user.created_at,
        status="verification_required",
        message=f"We sent a 6-digit verification code to {clean_email}. Check your inbox and enter it to activate your account.",
        user=user_out,
        token=None,
        verification_code_hint=None,
    )


@router.post("/verify", response_model=AuthResponse)
def verify_account(
    data: UserVerify,
    background_tasks: BackgroundTasks,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """
    Verify a user's email address with the 6-digit OTP code sent to their inbox.
    Issues the authenticated JWT cookie only after the OTP matches and has not expired.
    """
    clean_email = validate_email_format(data.email)
    code = (data.verification_code or "").strip()
    client_ip = extract_client_ip(request)
    user_agent = extract_user_agent(request)
    verify_rate_key = f"verify:{clean_email}"

    fail_count = check_login_rate_limit(
        db,
        client_ip,
        verify_rate_key,
        auth_method="email_otp",
        identifier=clean_email,
        user_agent=user_agent,
    )

    if len(code) != 6 or not code.isdigit():
        record_failed_login(
            db,
            client_ip,
            clean_email,
            auth_method="email_otp",
            failure_reason="Invalid 6-digit OTP format",
            user_agent=user_agent,
            rate_limit_key=verify_rate_key,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a valid 6-digit numeric verification code.",
        )

    user = db.query(User).filter(User.email == clean_email).first()
    if not user:
        record_failed_login(
            db,
            client_ip,
            clean_email,
            auth_method="email_otp",
            failure_reason="Unknown user email",
            user_agent=user_agent,
            rate_limit_key=verify_rate_key,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found with this email.",
        )

    if not user.is_active:
        record_failed_login(
            db,
            client_ip,
            user.email,
            user=user,
            auth_method="email_otp",
            failure_reason="Account is disabled",
            user_agent=user_agent,
            rate_limit_key=verify_rate_key,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled.",
        )

    if user.is_verified:
        background_tasks.add_task(
            _record_success_auth_bg,
            user_id=user.id,
            ip_address=client_ip,
            email=user.email,
            identifier=clean_email,
            auth_method="email_otp",
            user_agent=user_agent,
            rate_limit_key=verify_rate_key,
            clear_failures=fail_count > 0,
        )
        token = create_access_token(user_id=user.id, role=user.role)
        set_auth_cookie(response, token, request=request)
        return _apply_attempt_preview(
            _build_auth_response(
                user,
                status_value="already_verified",
                message="Your email is already verified! You can proceed to book parking slots.",
                token=token,
            ),
            ip_address=client_ip,
            auth_method="email_otp",
        )

    aware_exp = _utc_aware(getattr(user, "verification_expires_at", None))
    if aware_exp and datetime.now(timezone.utc) > aware_exp:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification code has expired. Click Resend Code to get a fresh code by email.",
        )

    stored_code = (user.verification_code or "").strip()
    if not stored_code or not secrets.compare_digest(stored_code, code):
        record_failed_login(
            db,
            client_ip,
            user.email,
            user=user,
            auth_method="email_otp",
            failure_reason="Incorrect email OTP code",
            user_agent=user_agent,
            rate_limit_key=verify_rate_key,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid verification code. Please check your email and enter the 6-digit code.",
        )

    if fail_count > 0:
        clear_login_failures(db, client_ip, verify_rate_key, user_id=user.id, commit=False)
    user.is_verified = True
    user.verification_code = None
    user.verification_expires_at = None
    user.verified_at = datetime.now(timezone.utc)
    record_login_attempt(
        db,
        ip_address=client_ip,
        email=user.email,
        status_value="success",
        auth_method="email_otp",
        user=user,
        identifier=clean_email,
        user_agent=user_agent,
        rate_limit_key=verify_rate_key,
        rate_limit_active=False,
        commit=False,
    )

    try:
        db.commit()
        db.refresh(user)
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to update verification status: {str(exc)}",
        )

    token = create_access_token(user_id=user.id, role=user.role)
    set_auth_cookie(response, token, request=request)
    request.state.auth_user_id = user.id
    request.state.auth_user_role = user.role

    return _build_auth_response(
        user,
        status_value="verified",
        message="Email verified successfully! Your ParkKaro driver account is now active.",
        token=token,
    )


@router.post("/resend-code", response_model=AuthResponse)
def resend_verification_code(payload: ResendCodeRequest, request: Request, db: Session = Depends(get_db)):
    """Generate and email a fresh 6-digit verification code for an unverified user."""
    clean_email = validate_email_format(payload.email)
    client_ip = extract_client_ip(request)
    resend_rate_key = f"resend:{clean_email}"

    check_login_rate_limit(db, client_ip, resend_rate_key)

    user = db.query(User).filter(User.email == clean_email).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No account found with this email address.",
        )

    if user.is_verified:
        return AuthResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            phone_number=user.phone_number,
            vehicle_number=user.vehicle_number,
            role=user.role,
            is_active=user.is_active,
            is_verified=True,
            created_at=user.created_at,
            status="already_verified",
            message="This email is already verified. Please sign in with your password.",
            user=UserOut.from_orm(user),
            token=None,
            verification_code_hint=None,
        )

    wait_sec = _resend_wait_seconds(getattr(user, "verification_expires_at", None))
    if wait_sec > 0 and user.verification_code:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait {wait_sec}s before requesting another code.",
        )

    user_name = user.full_name
    user_id = user.id
    db.rollback()

    otp_code, expires_at = _generate_otp()
    _send_otp_or_http_error(email=clean_email, full_name=user_name, code=otp_code)

    user = db.query(User).filter(User.id == user_id).first()
    user.verification_code = otp_code
    user.verification_expires_at = expires_at
    db.commit()
    db.refresh(user)

    record_failed_login(
        db,
        client_ip,
        user.email,
        user=user,
        auth_method="resend_code",
        status_value="otp_sent",
        failure_reason=None,
        rate_limit_key=resend_rate_key,
    )

    return AuthResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        avatar_url=getattr(user, "avatar_url", None),
        phone_number=user.phone_number,
        vehicle_number=user.vehicle_number,
        role=user.role,
        is_active=user.is_active,
        is_verified=False,
        created_at=user.created_at,
        status="verification_required",
        message=f"A new 6-digit verification code has been sent to {clean_email}. Check your inbox.",
        user=UserOut.from_orm(user),
        token=None,
        verification_code_hint=None,
    )


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Verify credentials against Supabase, enforce rate limit & email verification, and issue HttpOnly JWT cookie."""
    raw_ident = payload.email_or_phone or payload.email or ""
    clean_ident = raw_ident.strip().lower()
    client_ip = extract_client_ip(request)
    user_agent = extract_user_agent(request)

    fail_count = check_login_rate_limit(
        db,
        client_ip,
        clean_ident,
        auth_method="password",
        identifier=raw_ident.strip(),
        user_agent=user_agent,
    )

    lookup_variants = phone_lookup_variants(raw_ident)
    user = db.query(User).filter(User.email == clean_ident).first()
    password_ok: Optional[bool] = None

    if not user and lookup_variants:
        phone_candidates = (
            db.query(User)
            .filter(User.phone_number.in_(lookup_variants))
            .order_by(User.is_phone_verified.desc(), User.is_verified.desc(), User.id.asc())
            .all()
        )
        if phone_candidates:
            matched_active = None
            matched_disabled = None
            for cand in phone_candidates:
                if verify_password(payload.password, cand.password_hash):
                    if cand.is_active:
                        matched_active = cand
                        break
                    if matched_disabled is None:
                        matched_disabled = cand
            if matched_active is not None:
                user = matched_active
                password_ok = True
            elif matched_disabled is not None:
                user = matched_disabled
                password_ok = True
            else:
                user = phone_candidates[0]
                password_ok = False

    if not user:
        dummy_password_check(payload.password)
        record_failed_login(
            db,
            client_ip,
            clean_ident,
            identifier=raw_ident.strip(),
            auth_method="password",
            failure_reason="Unknown email or phone number",
            user_agent=user_agent,
            rate_limit_key=clean_ident,
        )
        request.state.log_message = "Failed login attempt (unknown email)"
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )

    if password_ok is None:
        password_ok = verify_password(payload.password, user.password_hash)
    if not password_ok or not user.is_active:
        record_failed_login(
            db,
            client_ip,
            user.email,
            user=user,
            identifier=raw_ident.strip(),
            auth_method="password",
            failure_reason="Account disabled" if not user.is_active else "Invalid password",
            user_agent=user_agent,
            rate_limit_key=clean_ident,
        )
        request.state.auth_user_id = user.id
        request.state.auth_user_role = user.role
        request.state.log_message = "Failed login attempt (invalid password or disabled account)"
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )

    # Developer accounts seeded via CLI bypass OTP verification
    if user.role == "developer" and not user.is_verified:
        user.is_verified = True
        db.commit()

    if not user.is_verified:
        clear_auth_cookie(response, request=request)
        aware_exp = _utc_aware(getattr(user, "verification_expires_at", None))
        is_expired = not aware_exp or datetime.now(timezone.utc) > aware_exp
        cooldown_active = _resend_wait_seconds(aware_exp) > 0

        if not user.verification_code or is_expired or not cooldown_active:
            target_email = user.email
            target_name = user.full_name
            user_id = user.id
            db.rollback()

            otp_code, expires_at = _generate_otp()
            _send_otp_or_http_error(email=target_email, full_name=target_name, code=otp_code)

            user = db.query(User).filter(User.id == user_id).first()
            user.verification_code = otp_code
            user.verification_expires_at = expires_at
            record_login_attempt(
                db,
                ip_address=client_ip,
                email=user.email,
                status_value="unverified",
                auth_method="password",
                user=user,
                identifier=raw_ident.strip(),
                failure_reason="Email verification required",
                user_agent=user_agent,
                rate_limit_key=clean_ident,
                rate_limit_active=False,
                commit=True,
            )
            db.refresh(user)
            msg = f"Your email is not verified yet. We sent a 6-digit verification code to {user.email}."
        else:
            record_login_attempt(
                db,
                ip_address=client_ip,
                email=user.email,
                status_value="unverified",
                auth_method="password",
                user=user,
                identifier=raw_ident.strip(),
                failure_reason="Email verification required",
                user_agent=user_agent,
                rate_limit_key=clean_ident,
                rate_limit_active=False,
                commit=True,
            )
            msg = f"Your email is not verified yet. Enter the 6-digit code recently sent to {user.email}."

        return AuthResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            phone_number=user.phone_number,
            vehicle_number=user.vehicle_number,
            role=user.role,
            is_active=user.is_active,
            is_verified=False,
            created_at=user.created_at,
            status="unverified",
            message=msg,
            user=UserOut.from_orm(user),
            token=None,
            verification_code_hint=None,
        )

    background_tasks.add_task(
        _record_success_auth_bg,
        user_id=user.id,
        ip_address=client_ip,
        email=user.email,
        identifier=raw_ident.strip(),
        auth_method="password",
        user_agent=user_agent,
        rate_limit_key=clean_ident,
        clear_failures=fail_count > 0,
    )
    token = create_access_token(user_id=user.id, role=user.role)
    set_auth_cookie(response, token, request=request)
    request.state.auth_user_id = user.id
    request.state.auth_user_role = user.role

    return _apply_attempt_preview(
        _build_auth_response(
            user,
            status_value="authenticated",
            message="Welcome back to ParkKaro! Verified driver session active.",
            token=token,
        ),
        ip_address=client_ip,
        auth_method="password",
    )


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    """Email a 6-digit password reset code to a registered account."""
    clean_email = validate_email_format(payload.email)
    client_ip = extract_client_ip(request)
    forgot_rate_key = f"forgot:{clean_email}"

    check_login_rate_limit(db, client_ip, forgot_rate_key)
    if not is_email_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=UNCONFIGURED_EMAIL_DETAIL,
        )

    user = db.query(User).filter(User.email == clean_email).first()
    if not user:
        record_failed_login(
            db,
            client_ip,
            clean_email,
            auth_method="forgot_password",
            failure_reason="Account not found",
            rate_limit_key=forgot_rate_key,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No account found with {clean_email}. Check your email spelling or create an account first.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled.",
        )

    wait_sec = _resend_wait_seconds(getattr(user, "reset_expires_at", None))
    if wait_sec > 0 and user.reset_code:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait {wait_sec}s before requesting another password reset code.",
        )

    target_name = user.full_name
    user_id = user.id
    db.rollback()

    otp_code, expires_at = _generate_otp()
    _send_otp_or_http_error(email=clean_email, full_name=target_name, code=otp_code, purpose="reset")

    user = db.query(User).filter(User.id == user_id).first()
    user.reset_code = otp_code
    user.reset_expires_at = expires_at
    db.commit()
    record_failed_login(
        db,
        client_ip,
        user.email,
        user=user,
        auth_method="forgot_password",
        status_value="otp_sent",
        failure_reason=None,
        rate_limit_key=forgot_rate_key,
    )

    return {
        "status": "reset_requested",
        "message": f"We sent a 6-digit password reset code to {clean_email}. Check your inbox (and spam folder).",
    }


@router.post("/reset-password", response_model=AuthResponse)
def reset_password(payload: ResetPasswordRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    """Verify the emailed 6-digit password reset OTP and update the user's password."""
    clean_email = validate_email_format(payload.email)
    code = (payload.reset_code or "").strip()
    validate_password_strength(payload.new_password, min_length=8)

    client_ip = extract_client_ip(request)
    reset_rate_key = f"reset:{clean_email}"
    check_login_rate_limit(db, client_ip, reset_rate_key)

    if len(code) != 6 or not code.isdigit():
        record_failed_login(db, client_ip, reset_rate_key)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a valid 6-digit numeric reset code.",
        )

    user = db.query(User).filter(User.email == clean_email).first()
    if not user or not user.is_active:
        record_failed_login(db, client_ip, reset_rate_key)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset code.",
        )

    aware_exp = _utc_aware(getattr(user, "reset_expires_at", None))
    stored_code = (getattr(user, "reset_code", None) or "").strip()
    if not stored_code or not aware_exp or datetime.now(timezone.utc) > aware_exp:
        record_failed_login(db, client_ip, reset_rate_key)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password reset code has expired or is invalid. Request a new reset code.",
        )

    if not secrets.compare_digest(stored_code, code):
        record_failed_login(db, client_ip, reset_rate_key)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid password reset code. Please check your email and try again.",
        )

    user.password_hash = hash_password(payload.new_password)
    user.reset_code = None
    user.reset_expires_at = None
    if not user.is_verified:
        user.is_verified = True
        user.verification_code = None
        user.verification_expires_at = None
        user.verified_at = user.verified_at or datetime.now(timezone.utc)

    try:
        db.commit()
        db.refresh(user)
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to update password: {str(exc)}",
        )

    clear_login_failures(db, client_ip, reset_rate_key)
    clear_login_failures(db, client_ip, f"forgot:{clean_email}")
    clear_login_failures(db, client_ip, clean_email)
    clear_auth_cookie(response, request=request)

    return AuthResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        avatar_url=getattr(user, "avatar_url", None),
        phone_number=user.phone_number,
        vehicle_number=user.vehicle_number,
        role=user.role,
        is_active=user.is_active,
        is_verified=user.is_verified,
        created_at=user.created_at,
        status="password_reset",
        message="Password updated successfully! Sign in with your new password.",
        user=UserOut.from_orm(user),
        token=None,
        verification_code_hint=None,
    )


def _mask_email_for_display(raw_email: Optional[str]) -> str:
    email = (raw_email or "").strip()
    if "@" not in email:
        return email
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        masked_local = (local[:1] or "*") + "***"
    else:
        masked_local = local[:2] + ("*" * min(4, max(2, len(local) - 2)))
    return f"{masked_local}@{domain}"


@router.get("/phone/status")
def phone_verification_status(current_user: User = Depends(auth)):
    """Return user's current phone verification status, active OTP state, and gateway readiness."""
    aware_exp = _utc_aware(getattr(current_user, "phone_verification_expires_at", None))
    stored_code = (getattr(current_user, "phone_verification_code", None) or "").strip()
    verified = bool(getattr(current_user, "is_phone_verified", False))
    pending = bool(not verified and stored_code and aware_exp and datetime.now(timezone.utc) < aware_exp)
    wait_sec = _resend_wait_seconds(aware_exp) if pending else 0
    return {
        "phone_number": current_user.phone_number,
        "is_phone_verified": verified,
        "sms_configured": is_sms_configured() or is_email_configured(),
        "sms_gateway_configured": is_sms_configured(),
        "email_fallback_configured": is_email_configured(),
        "phone_otp_pending": pending,
        "phone_otp_resend_wait_sec": wait_sec,
    }


@router.put("/phone", response_model=AuthResponse)
def update_phone_number(payload: PhoneUpdateRequest, db: Session = Depends(get_db), current_user: User = Depends(auth)):
    """Validate and save a driver's Indian (+91) or E.164 phone number."""
    clean_phone = validate_phone_number(payload.phone_number, required=True)

    changed = normalize_phone_lookup(current_user.phone_number) != clean_phone
    current_user.phone_number = clean_phone
    if changed:
        current_user.is_phone_verified = False
        current_user.phone_verification_code = None
        current_user.phone_verification_expires_at = None
        current_user.phone_verified_at = None
    db.commit()
    db.refresh(current_user)
    return _build_auth_response(
        current_user,
        status_value="phone_updated",
        message=f"Validated mobile number saved as {clean_phone}.",
    )


@router.put("/vehicle", response_model=AuthResponse)
def update_vehicle_number(payload: VehicleUpdateRequest, db: Session = Depends(get_db), current_user: User = Depends(auth)):
    """Validate and save the authenticated driver's vehicle registration number."""
    clean_vehicle = validate_vehicle_number(payload.vehicle_number, required=True)
    current_user.vehicle_number = clean_vehicle
    db.commit()
    db.refresh(current_user)
    return _build_auth_response(
        current_user,
        status_value="vehicle_updated",
        message=f"Vehicle number saved as {clean_vehicle}.",
    )


@router.post("/phone/send-otp", response_model=AuthResponse)
def send_phone_otp(
    payload: PhoneSendOtpRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(auth),
):
    """Send a 6-digit SMS verification OTP to the authenticated user's validated phone number."""
    target_phone = validate_phone_number(payload.phone_number or current_user.phone_number, required=True)

    same_number = normalize_phone_lookup(current_user.phone_number) == target_phone
    if same_number and getattr(current_user, "is_phone_verified", False):
        if current_user.phone_number != target_phone:
            current_user.phone_number = target_phone
            db.commit()
            db.refresh(current_user)
        return _build_auth_response(
            current_user,
            status_value="phone_already_verified",
            message=f"Phone number {target_phone} is already verified.",
        )

    client_ip = extract_client_ip(request)
    sms_rate_key = f"sms:{current_user.id}"
    check_login_rate_limit(db, client_ip, sms_rate_key)

    if same_number:
        wait_sec = _resend_wait_seconds(getattr(current_user, "phone_verification_expires_at", None))
        if wait_sec > 0 and getattr(current_user, "phone_verification_code", None):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {wait_sec}s before requesting another SMS OTP.",
            )

    if not is_sms_configured() and not (is_email_configured() and current_user.email):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=UNCONFIGURED_SMS_DETAIL,
        )

    user_id = current_user.id
    user_email = current_user.email
    user_name = current_user.full_name
    user_agent = extract_user_agent(request)
    db.rollback()

    otp_code, expires_at = _generate_otp()
    delivery_provider = ""
    sms_error: Optional[SMSDeliveryError] = None

    if is_sms_configured():
        try:
            delivery_provider = send_phone_verification_sms(
                to_phone=target_phone,
                code=otp_code,
                expires_minutes=settings.otp_expire_minutes,
            )
        except SMSDeliveryError as exc:
            sms_error = exc

    if not delivery_provider:
        if is_email_configured() and user_email:
            try:
                send_phone_fallback_email(
                    to_email=user_email,
                    code=otp_code,
                    phone_number=target_phone,
                    full_name=user_name,
                    expires_minutes=settings.otp_expire_minutes,
                )
                delivery_provider = "email_fallback"
            except EmailDeliveryError as email_exc:
                if sms_error is not None:
                    raise HTTPException(status_code=sms_error.status_code, detail=sms_error.detail) from email_exc
                raise HTTPException(status_code=email_exc.status_code, detail=email_exc.detail) from email_exc
        elif sms_error is not None:
            raise HTTPException(status_code=sms_error.status_code, detail=sms_error.detail) from sms_error
        else:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=UNCONFIGURED_SMS_DETAIL,
            )

    user = db.query(User).filter(User.id == user_id).first()
    user.phone_number = target_phone
    user.is_phone_verified = False
    user.phone_verification_code = "TWVERIFY" if delivery_provider == "twilio_verify" else otp_code
    user.phone_verification_expires_at = expires_at
    user.phone_verified_at = None
    db.commit()
    db.refresh(user)
    record_login_attempt(
        db,
        ip_address=client_ip,
        email=user.email,
        user=user,
        identifier=target_phone,
        auth_method="phone_otp",
        status_value="otp_sent",
        failure_reason=None,
        user_agent=user_agent,
        rate_limit_key=sms_rate_key,
        rate_limit_active=False,
        commit=True,
    )

    if delivery_provider == "email_fallback":
        masked_email = _mask_email_for_display(user.email)
        return _build_auth_response(
            user,
            status_value="phone_otp_email_fallback",
            message=(
                f"SMS delivery to {target_phone} hit trial/carrier limits, so we sent your 6-digit phone verification code "
                f"to {masked_email}. Enter it below to verify {target_phone}."
            ),
        )

    return _build_auth_response(
        user,
        status_value="phone_otp_sent",
        message=f"We sent a 6-digit SMS verification code to {target_phone}.",
    )


@router.post("/phone/verify-otp", response_model=AuthResponse)
def verify_phone_otp(
    payload: PhoneVerifyOtpRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(auth),
):
    """Verify the 6-digit SMS OTP for the authenticated user's mobile number."""
    code = re.sub(r"[\s-]+", "", payload.otp_code or "").strip()
    client_ip = extract_client_ip(request)
    user_agent = extract_user_agent(request)
    verify_sms_key = f"verify_sms:{current_user.id}"
    check_login_rate_limit(
        db,
        client_ip,
        verify_sms_key,
        auth_method="phone_otp",
        user=current_user,
        identifier=current_user.phone_number,
        user_agent=user_agent,
    )

    if payload.phone_number:
        requested_phone = validate_phone_number(payload.phone_number, required=True)
        existing_norm = normalize_phone_lookup(current_user.phone_number) if current_user.phone_number else None
        if existing_norm and requested_phone != existing_norm:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Entered phone number does not match the number the OTP was sent to. Request a new code.",
            )

    if getattr(current_user, "is_phone_verified", False) and current_user.phone_number:
        clear_login_failures(db, client_ip, verify_sms_key, user_id=current_user.id)
        return _build_auth_response(
            current_user,
            status_value="phone_already_verified",
            message=f"Phone number {current_user.phone_number} is already verified.",
        )

    aware_exp = _utc_aware(getattr(current_user, "phone_verification_expires_at", None))
    stored_code = (getattr(current_user, "phone_verification_code", None) or "").strip()
    expected_digits_ok = code.isdigit() and ((4 <= len(code) <= 8) if stored_code == "TWVERIFY" else len(code) == 6)
    if not expected_digits_ok:
        record_failed_login(
            db,
            client_ip,
            current_user.email,
            user=current_user,
            identifier=current_user.phone_number,
            auth_method="phone_otp",
            failure_reason="Invalid numeric SMS OTP format",
            user_agent=user_agent,
            rate_limit_key=verify_sms_key,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a valid numeric SMS code.",
        )

    if not stored_code or not aware_exp or datetime.now(timezone.utc) > aware_exp:
        record_failed_login(
            db,
            client_ip,
            current_user.email,
            user=current_user,
            identifier=current_user.phone_number,
            auth_method="phone_otp",
            failure_reason="SMS verification code expired or missing",
            user_agent=user_agent,
            rate_limit_key=verify_sms_key,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="SMS verification code has expired or was not requested. Send a new code.",
        )

    if stored_code == "TWVERIFY":
        try:
            approved = verify_twilio_otp_code(to_phone=current_user.phone_number, code=code)
        except SMSDeliveryError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        if not approved:
            record_failed_login(
                db,
                client_ip,
                current_user.email,
                user=current_user,
                identifier=current_user.phone_number,
                auth_method="phone_otp",
                failure_reason="Incorrect or expired Twilio Verify OTP",
                user_agent=user_agent,
                rate_limit_key=verify_sms_key,
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired SMS verification code. Please check your messages and try again.",
            )
    elif not secrets.compare_digest(stored_code, code):
        record_failed_login(
            db,
            client_ip,
            current_user.email,
            user=current_user,
            identifier=current_user.phone_number,
            auth_method="phone_otp",
            failure_reason="Incorrect SMS OTP code",
            user_agent=user_agent,
            rate_limit_key=verify_sms_key,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid SMS verification code. Please check your messages and try again.",
        )

    clear_login_failures(db, client_ip, verify_sms_key, user_id=current_user.id, commit=False)
    clear_login_failures(db, client_ip, f"sms:{current_user.id}", user_id=current_user.id, commit=False)
    current_user.is_phone_verified = True
    current_user.phone_verification_code = None
    current_user.phone_verification_expires_at = None
    current_user.phone_verified_at = datetime.now(timezone.utc)
    record_login_attempt(
        db,
        ip_address=client_ip,
        email=current_user.email,
        status_value="success",
        auth_method="phone_otp",
        user=current_user,
        identifier=current_user.phone_number,
        failure_reason=None,
        user_agent=user_agent,
        rate_limit_key=verify_sms_key,
        rate_limit_active=False,
        commit=False,
    )
    db.commit()
    db.refresh(current_user)

    return _build_auth_response(
        current_user,
        status_value="phone_verified",
        message=f"Phone number {current_user.phone_number} verified successfully!",
    )


@router.post("/logout")
def logout(request: Request, response: Response):
    """Clear the HttpOnly session cookie."""
    clear_auth_cookie(response, request=request)
    return {"message": "Logged out successfully"}


@router.get("/me", response_model=AuthResponse)
def get_me(request: Request, current_user: User = Depends(auth)):
    """Return the authenticated user's profile and DB-authoritative role."""
    auth_header = request.headers.get("Authorization")
    has_bearer = bool(auth_header and auth_header.startswith("Bearer "))
    pin_token = None
    if not has_bearer:
        pin_token = request.cookies.get(settings.cookie_name) or create_access_token(
            user_id=current_user.id,
            role=current_user.role,
        )
    return _build_auth_response(current_user, status_value="authenticated", token=pin_token)


@router.post("/sync-cookie")
def sync_tab_cookie(request: Request, response: Response, current_user: User = Depends(auth)):
    """Align the HttpOnly session cookie with the active tab's verified Bearer token before page navigation."""
    token = create_access_token(user_id=current_user.id, role=current_user.role)
    set_auth_cookie(response, token, request=request)
    return {"status": "synced", "email": current_user.email}


@router.get("/oauth/config")
def get_oauth_config():
    """Return public Supabase OAuth client settings (never secrets) for Google Sign-In."""
    enabled = bool(settings.supabase_url and settings.supabase_anon_key)
    return {
        "enabled": enabled,
        "supabase_url": settings.supabase_url if enabled else "",
        "supabase_anon_key": settings.supabase_anon_key if enabled else "",
    }


@router.post("/oauth/supabase", response_model=AuthResponse)
def oauth_supabase_login(
    payload: SupabaseOAuthRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Verify a Supabase Auth OAuth token server-side and issue an RBAC HttpOnly session cookie."""
    client_ip = extract_client_ip(request)
    user_agent = extract_user_agent(request)
    oauth_rate_key = "oauth:supabase"
    fail_count = check_login_rate_limit(
        db,
        client_ip,
        oauth_rate_key,
        auth_method="google_oauth",
        user_agent=user_agent,
    )

    try:
        identity = verify_supabase_oauth_token(payload.access_token)
    except HTTPException as exc:
        if exc.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN):
            record_failed_login(
                db,
                client_ip,
                oauth_rate_key,
                auth_method="google_oauth",
                failure_reason=str(exc.detail),
                user_agent=user_agent,
                rate_limit_key=oauth_rate_key,
            )
        raise

    clean_email = identity["email"]
    user = db.query(User).filter(User.email == clean_email).first()

    needs_commit = False
    if user:
        if not user.is_active:
            record_failed_login(
                db,
                client_ip,
                user.email,
                user=user,
                identifier=clean_email,
                auth_method="google_oauth",
                failure_reason="Account disabled",
                user_agent=user_agent,
                rate_limit_key=oauth_rate_key,
            )
            request.state.auth_user_id = user.id
            request.state.auth_user_role = user.role
            request.state.log_message = "Blocked OAuth login attempt for disabled account"
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials",
            )

        changed = False
        if not user.is_verified:
            user.is_verified = True
            user.verification_code = None
            user.verification_expires_at = None
            user.verified_at = user.verified_at or datetime.now(timezone.utc)
            changed = True
        if not user.full_name and identity.get("full_name"):
            user.full_name = identity["full_name"]
            changed = True
        incoming_avatar = identity.get("avatar_url")
        if incoming_avatar and user.avatar_url != incoming_avatar:
            user.avatar_url = incoming_avatar
            changed = True
        if changed:
            db.flush()
            needs_commit = True
    else:
        # New OAuth users always start as standard "user" role; never allow client role escalation.
        user = User(
            email=clean_email,
            full_name=identity.get("full_name"),
            avatar_url=identity.get("avatar_url"),
            phone_number=None,
            vehicle_number=None,
            password_hash=hash_password(secrets.token_urlsafe(32)),
            role="user",
            is_active=True,
            is_verified=True,
            verified_at=datetime.now(timezone.utc),
            is_phone_verified=False,
        )
        db.add(user)
        db.flush()
        needs_commit = True

    if needs_commit:
        if fail_count > 0:
            clear_login_failures(db, client_ip, oauth_rate_key, user_id=user.id, commit=False)
        record_login_attempt(
            db,
            ip_address=client_ip,
            email=user.email,
            status_value="success",
            auth_method="google_oauth",
            user=user,
            identifier=clean_email,
            failure_reason=None,
            user_agent=user_agent,
            rate_limit_key=oauth_rate_key,
            rate_limit_active=False,
            commit=True,
        )
        auth_resp = _build_auth_response(
            user,
            status_value="authenticated",
            message="Signed in with Google! Your ParkKaro driver session is active.",
            token=None,
        )
    else:
        background_tasks.add_task(
            _record_success_auth_bg,
            user_id=user.id,
            ip_address=client_ip,
            email=user.email,
            identifier=clean_email,
            auth_method="google_oauth",
            user_agent=user_agent,
            rate_limit_key=oauth_rate_key,
            clear_failures=fail_count > 0,
        )
        auth_resp = _apply_attempt_preview(
            _build_auth_response(
                user,
                status_value="authenticated",
                message="Signed in with Google! Your ParkKaro driver session is active.",
                token=None,
            ),
            ip_address=client_ip,
            auth_method="google_oauth",
        )

    token = create_access_token(user_id=user.id, role=user.role)
    set_auth_cookie(response, token, request=request)
    request.state.auth_user_id = user.id
    request.state.auth_user_role = user.role
    auth_resp.token = token
    return auth_resp
