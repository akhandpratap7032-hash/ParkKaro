import os
from pathlib import Path
from pydantic_settings import BaseSettings
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


_DB_ENV_CANDIDATES = (
    "DATABASE_URL",
    "DATABASE_PRIVATE_URL",
    "DATABASE_PUBLIC_URL",
    "POSTGRES_URL",
    "POSTGRESQL_URL",
    "SUPABASE_DB_URL",
)


def _read_raw_database_url(configured_default: str = "") -> str:
    for env_name in _DB_ENV_CANDIDATES:
        raw = (os.getenv(env_name) or "").strip().strip('"').strip("'")
        if raw:
            return raw
    return (configured_default or "").strip().strip('"').strip("'")


class Settings(BaseSettings):
    database_url: str = _read_raw_database_url()
    api_port: int = int(os.getenv("PORT", os.getenv("API_PORT", 8000)))
    api_host: str = os.getenv("API_HOST", "0.0.0.0")
    cors_origins: str = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:8000,http://127.0.0.1:8000"
    )
    jwt_secret: str = os.getenv("JWT_SECRET", "").strip()
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = int(os.getenv("JWT_EXPIRE_MINUTES", 60))
    cookie_name: str = "pk_access_token"
    cookie_secure: bool = os.getenv("COOKIE_SECURE", "true").strip().lower() == "true"
    cookie_samesite: str = os.getenv("COOKIE_SAMESITE", "lax").strip().lower()
    login_rate_limit_max: int = int(os.getenv("LOGIN_RATE_LIMIT_MAX", 5))
    login_rate_limit_window_sec: int = int(os.getenv("LOGIN_RATE_LIMIT_WINDOW_SEC", 60))
    login_attempt_retention_days: int = int(os.getenv("LOGIN_ATTEMPT_RETENTION_DAYS", 2))
    resend_api_key: str = os.getenv("RESEND_API_KEY", "")
    brevo_api_key: str = os.getenv("BREVO_API_KEY", "")
    email_webhook_url: str = os.getenv("EMAIL_WEBHOOK_URL", "")
    email_webhook_secret: str = os.getenv("EMAIL_WEBHOOK_SECRET", "")
    smtp_host: str = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port: int = int(os.getenv("SMTP_PORT", 587))
    smtp_user: str = os.getenv("SMTP_USER", "")
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    mail_from: str = os.getenv("MAIL_FROM", os.getenv("SMTP_FROM_EMAIL", ""))
    mail_from_name: str = os.getenv("MAIL_FROM_NAME", "ParkKaro")
    otp_expire_minutes: int = int(os.getenv("OTP_EXPIRE_MINUTES", 10))
    otp_resend_cooldown_sec: int = int(os.getenv("OTP_RESEND_COOLDOWN_SEC", 30))
    sms_webhook_url: str = os.getenv("SMS_WEBHOOK_URL", "")
    sms_webhook_secret: str = os.getenv("SMS_WEBHOOK_SECRET", "")
    twilio_account_sid: str = os.getenv("TWILIO_ACCOUNT_SID", "")
    twilio_auth_token: str = os.getenv("TWILIO_AUTH_TOKEN", "")
    twilio_from_number: str = os.getenv("TWILIO_FROM_NUMBER", "")
    twilio_verify_service_sid: str = os.getenv("TWILIO_VERIFY_SERVICE_SID", "")
    fast2sms_api_key: str = os.getenv("FAST2SMS_API_KEY", "")
    supabase_url: str = os.getenv("SUPABASE_URL", "https://isatsybreksmsliwmipj.supabase.co").strip().rstrip("/")
    supabase_anon_key: str = os.getenv(
        "SUPABASE_ANON_KEY",
        "sb_publishable_J7MXUm_P1mqI2_qZ7yDYgw_HsQ3YvQ0",
    ).strip()
    guard_portal_allowed_emails: str = os.getenv("GUARD_PORTAL_ALLOWED_EMAILS", "parkkaro99@gmail.com")

    @property
    def guard_allowed_email_set(self):
        return {email.strip().lower() for email in (self.guard_portal_allowed_emails or "").split(",") if email.strip()}

    @property
    def cors_list(self):
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def has_database_url(self) -> bool:
        return bool(_read_raw_database_url(self.database_url))

    @property
    def sqlalchemy_database_url(self) -> str:
        url = _read_raw_database_url(self.database_url)
        if not url:
            raise RuntimeError("DATABASE_URL environment variable is required; configure it in backend/.env or platform variables.")
        if "pooler.supabase.com:5432/" in url:
            url = url.replace("pooler.supabase.com:5432/", "pooler.supabase.com:6543/")
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+psycopg2://", 1)
        elif url.startswith("postgresql://") and not url.startswith("postgresql+"):
            url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
        if url.startswith("postgresql") and "sslmode=" not in url:
            separator = "&" if "?" in url else "?"
            url = f"{url}{separator}sslmode=require"
        return url


settings = Settings()
