from functools import lru_cache
from typing import Literal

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

    @model_validator(mode="after")
    def reject_demo_password_in_production(self) -> "Settings":
        if (
            self.APP_ENV == "production"
            and self.POSTGRES_PASSWORD.get_secret_value() == "change_me"
        ):
            raise ValueError("POSTGRES_PASSWORD must not use the demonstration value in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()