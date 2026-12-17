"""Application Configuration using Pydantic Settings v2."""

from functools import lru_cache
from typing import List
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Core Application
    APP_ENV: str = Field(default="development", description="Environment: development, staging, production")
    APP_NAME: str = Field(default="Salon360 Platform")
    APP_BASE_URL: str = Field(default="http://localhost:3000")
    API_BASE_URL: str = Field(default="http://localhost:8000")
    ALLOWED_ORIGINS: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001,http://localhost:3002,http://127.0.0.1:3002,http://localhost:3003,http://127.0.0.1:3003,http://localhost:3004,http://127.0.0.1:3004"
    )
    DEFAULT_TIMEZONE: str = Field(default="Asia/Kolkata")
    DEFAULT_CURRENCY: str = Field(default="INR")
    DEFAULT_LANGUAGE: str = Field(default="en")
    SECRET_KEY: str = Field(default="dev-insecure-secret-key-change-in-production-min32chars")
    REQUEST_ID_HEADER: str = Field(default="X-Request-ID")

    # Database
    DATABASE_URL: str = Field(
        default="postgresql+asyncpg://salon:salon@localhost:5432/salon_dev"
    )
    DATABASE_POOL_SIZE: int = Field(default=10)
    DATABASE_MAX_OVERFLOW: int = Field(default=10)
    DATABASE_SSL_MODE: str = Field(default="disable")

    # Authentication
    JWT_SECRET: str = Field(default="dev-insecure-jwt-secret-key-change-in-production")
    JWT_ALGORITHM: str = Field(default="HS256")
    ACCESS_TOKEN_TTL_MINUTES: int = Field(default=15)
    REFRESH_TOKEN_TTL_DAYS: int = Field(default=30)
    COOKIE_DOMAIN: str = Field(default="localhost")
    COOKIE_SECURE: bool = Field(default=False)
    OTP_TTL_SECONDS: int = Field(default=300)
    OTP_MAX_ATTEMPTS: int = Field(default=5)
    LOGIN_MAX_ATTEMPTS: int = Field(default=5, ge=1)
    LOGIN_LOCKOUT_MINUTES: int = Field(default=15, ge=1)

    # AI Configuration
    LLM_PROVIDER: str = Field(default="fake")
    LLM_API_KEY: str = Field(default="")
    LLM_MODEL_RECEPTIONIST: str = Field(default="gpt-4o-mini")
    LLM_MODEL_OWNER: str = Field(default="gpt-4o")
    LLM_BASE_URL: str = Field(default="")
    LLM_TIMEOUT_SECONDS: int = Field(default=20)
    LLM_MAX_TOOL_ITERATIONS: int = Field(default=6)

    # WhatsApp Cloud API
    WHATSAPP_PROVIDER: str = Field(default="fake")
    WHATSAPP_COMPANY_PHONE: str = Field(default="5556535489")
    WHATSAPP_API_VERSION: str = Field(default="v21.0")
    WHATSAPP_ACCESS_TOKEN: str = Field(default="")
    WHATSAPP_PHONE_NUMBER_ID: str = Field(default="")
    WHATSAPP_BUSINESS_ACCOUNT_ID: str = Field(default="")
    WHATSAPP_APP_SECRET: str = Field(default="")
    WHATSAPP_VERIFY_TOKEN: str = Field(default="dev-wa-webhook-verify-token")

    # Payments
    PAYMENT_PROVIDER: str = Field(default="fake")
    RAZORPAY_KEY_ID: str = Field(default="rzp_test_placeholder")
    RAZORPAY_KEY_SECRET: str = Field(default="")
    RAZORPAY_WEBHOOK_SECRET: str = Field(default="")

    # Redis & Workers
    REDIS_URL: str = Field(default="redis://localhost:6379/0")
    UPSTASH_REDIS_REST_URL: str = Field(default="")
    UPSTASH_REDIS_REST_TOKEN: str = Field(default="")
    KV_REST_API_URL: str = Field(default="")
    KV_REST_API_TOKEN: str = Field(default="")
    CACHE_ENABLED: bool = Field(default=True)
    CACHE_KEY_PREFIX: str = Field(default="salon360:v1")
    CELERY_BROKER_URL: str = Field(default="redis://localhost:6379/1")
    CELERY_RESULT_BACKEND: str = Field(default="redis://localhost:6379/2")

    # Transactional Email (Optional SMTP)
    EMAIL_PROVIDER: str = Field(default="smtp")
    SMTP_HOST: str = Field(default="")
    SMTP_PORT: int = Field(default=587)
    SMTP_USERNAME: str = Field(default="")
    SMTP_PASSWORD: str = Field(default="")
    SMTP_USE_TLS: bool = Field(default=True)
    COMPANY_EMAIL: str = Field(default="lucifer404mental@gmail.com")
    EMAIL_FROM: str = Field(default="Salon360 <lucifer404mental@gmail.com>")

    # Observability
    LOG_LEVEL: str = Field(default="INFO")
    LOG_FORMAT: str = Field(default="json")
    SENTRY_DSN: str = Field(default="")

    # Embedded Custom MCP Server
    MCP_API_KEY: str = Field(default="")

    @property
    def allowed_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.ALLOWED_ORIGINS.split(",") if origin.strip()]

    def validate_production_security(self) -> None:
        """Fail fast if insecure development defaults are left enabled in production."""
        if self.APP_ENV.lower() != "production":
            return
        if "dev-insecure" in self.SECRET_KEY or len(self.SECRET_KEY) < 32:
            raise ValueError("SECRET_KEY must be a secure 32+ character secret in production.")
        if "dev-insecure" in self.JWT_SECRET or len(self.JWT_SECRET) < 32:
            raise ValueError("JWT_SECRET must be a secure 32+ character secret in production.")
        if not self.COOKIE_SECURE:
            raise ValueError("COOKIE_SECURE must be True in production.")


@lru_cache()
def get_settings() -> Settings:
    """Cached settings singleton."""
    return Settings()
