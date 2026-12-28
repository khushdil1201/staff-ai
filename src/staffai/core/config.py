from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "StaffAI API"
    APP_VERSION: str = "0.1.0"
    APP_ENV: Literal["development", "testing", "staging", "production"] = "development"
    APP_DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: str = "INFO"
    APP_PORT: int = 8000
    JWT_SECRET: SecretStr = Field(
        default="development-only-secret-change-before-production-32",
        min_length=32,
    )
    ACCESS_TOKEN_TTL_MINUTES: int = Field(default=15, gt=0, le=60)
    REFRESH_TOKEN_TTL_DAYS: int = Field(default=14, gt=0, le=90)
    EMAIL_VERIFICATION_TOKEN_TTL_HOURS: int = Field(default=24, gt=0, le=168)
    PASSWORD_RESET_TOKEN_TTL_HOURS: int = Field(default=1, gt=0, le=24)
    AUTH_COOKIE_SECURE: bool = True
    SMTP_HOST: str | None = None
    SMTP_PORT: int = Field(default=587, ge=1, le=65535)
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: SecretStr | None = None
    SMTP_USE_TLS: bool = False
    SMTP_START_TLS: bool = True
    SMTP_TIMEOUT: float = Field(default=10.0, gt=0)
    EMAIL_FROM: str = "no-reply@example.com"
    EMAIL_VERIFICATION_URL: str = "http://localhost:3000/verify-email"
    PASSWORD_RESET_URL: str = "http://localhost:3000/reset-password"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = Field(default=5432, ge=1, le=65535)
    POSTGRES_DB: str = Field(default="staff_ai", min_length=1)
    POSTGRES_USER: str = Field(default="staff_ai", min_length=1)
    POSTGRES_PASSWORD: SecretStr = Field(min_length=1)
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    HEALTH_CHECK_TIMEOUT: float = Field(default=3.0, gt=0)
    DB_POOL_SIZE: int = Field(default=5, gt=0)
    DB_MAX_OVERFLOW: int = Field(default=10, ge=0)
    DB_POOL_TIMEOUT: int = Field(default=30, gt=0)
    DB_POOL_RECYCLE: int = Field(default=1800, gt=0)
    DB_CONNECT_TIMEOUT: int = Field(default=10, gt=0)
    DB_ECHO: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("POSTGRES_DB", "POSTGRES_USER")
    @classmethod
    def reject_blank_database_identifier(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Database name and username must not be empty")
        return normalized

    @field_validator("POSTGRES_PASSWORD")
    @classmethod
    def reject_blank_database_password(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("POSTGRES_PASSWORD must not be empty")
        return value

    @field_validator("SMTP_HOST", "SMTP_USERNAME", mode="before")
    @classmethod
    def blank_optional_mail_settings_are_unset(cls, value: str | None) -> str | None:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("SMTP_PASSWORD", mode="before")
    @classmethod
    def blank_smtp_password_is_unset(cls, value: SecretStr | str | None) -> SecretStr | str | None:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("EMAIL_FROM")
    @classmethod
    def reject_blank_email_sender(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("EMAIL_FROM must not be blank")
        return normalized

    @model_validator(mode="after")
    def reject_demo_password_in_production(self) -> "Settings":
        if self.SMTP_USE_TLS and self.SMTP_START_TLS:
            raise ValueError("SMTP_USE_TLS and SMTP_START_TLS cannot both be enabled")
        if (
            self.APP_ENV == "production"
            and self.POSTGRES_PASSWORD.get_secret_value() == "change_me"
        ):
            raise ValueError("POSTGRES_PASSWORD must not use the demonstration value in production")
        if self.APP_ENV != "development" and not self.AUTH_COOKIE_SECURE:
            raise ValueError("AUTH_COOKIE_SECURE may be disabled only for local development")
        if self.APP_ENV in ("staging", "production"):
            if self.JWT_SECRET.get_secret_value().startswith(
                ("development-only-", "replace-with-")
            ):
                raise ValueError("JWT_SECRET must be replaced with a unique deployment secret")
            if not self.SMTP_HOST:
                raise ValueError("SMTP_HOST is required in staging and production")
            if not (self.SMTP_USE_TLS or self.SMTP_START_TLS):
                raise ValueError("SMTP TLS must be enabled in staging and production")
            if (
                urlsplit(self.EMAIL_VERIFICATION_URL).scheme != "https"
                or urlsplit(self.PASSWORD_RESET_URL).scheme != "https"
            ):
                raise ValueError("Email action URLs must use HTTPS in staging and production")
        if (self.SMTP_USERNAME is None) != (self.SMTP_PASSWORD is None):
            raise ValueError("SMTP_USERNAME and SMTP_PASSWORD must be configured together")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
